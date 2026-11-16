"""Pantalla «Sincronizar» (ADR 0010, tarea 7): une sync_session con la interfaz. Ruta /sync, desde el Hub.

Tres pasos, siempre con el mismo hilo conductor: elegir papel, ver lo que va a pasar y aplicarlo.

- **Esperar al otro dispositivo:** abre `HostSession` y enseña el código y las direcciones.
- **Buscar el otro dispositivo:** `discover()` lo encuentra (o se escribe su dirección), se escribe el código,
  se ve el resumen de cambios, se resuelven los conflictos uno a uno y se aplica.

Todo lo lento (buscar, conectar, aplicar) va en un hilo y la pantalla se refresca al terminar. La lógica y el
protocolo están en sync_merge, sync_net y sync_session; aquí solo hay interfaz.
"""
import threading

import flet as ft

from modules import applog
from modules import data_store as ds
from modules import sync_net
from modules import sync_session as ss
from modules.sync_net import SyncError
from modules.theme_manager import get_theme_colors
from modules.ui_helpers import btn, build_appbar, field, is_desktop, register_cleanup

_log = applog.get_logger("sync_ui")

KIND = {"project": "álbum", "folder": "carpeta", "track": "tema", "event": "bolo", "finance": "expediente",
        "expense": "gasto", "contact": "contacto"}
_REASON = {"edit_edit": "Se ha cambiado en los dos dispositivos.",
           "local_edit_remote_delete": "Lo has cambiado aquí y en el otro dispositivo se ha borrado.",
           "local_delete_remote_edit": "Lo has borrado aquí y en el otro dispositivo se ha cambiado."}
MAX_SHOWN = 200          # cambios que se listan; el resto se resume


def _spawn(fn):
    """Lanza `fn` en un hilo. Las pruebas lo sustituyen por una llamada directa."""
    threading.Thread(target=fn, daemon=True).start()


# ----------------------------------------------------------------- texto (sin interfaz, para poder probarlo)
def change_line(change):
    """«El otro dispositivo: nuevo tema «Intro»» a partir de un sync_merge.Change."""
    who = "Este dispositivo" if change.action.endswith("_local") else "El otro dispositivo"
    verb = {"add": "recibe", "update": "actualiza", "delete": "borra"}[change.action.split("_")[0]]
    return f"{who} {verb} {KIND.get(change.kind, change.kind)} «{change.title}»"


def summarize(result):
    """Cuántos nuevos, cambiados y borrados recibe cada dispositivo: {«local»|«remote»: {add, update, delete}}."""
    out = {"local": {"add": 0, "update": 0, "delete": 0}, "remote": {"add": 0, "update": 0, "delete": 0}}
    for change in result.changes:
        verb, side = change.action.split("_")
        out[side][verb] += 1
    return out


def _short(value, limit=70):
    text = "—" if value is None else str(value).replace("\n", " ⏎ ")
    return text if len(text) <= limit else text[:limit - 1] + "…"


def conflict_lines(conflict):
    """Qué difiere entre las dos versiones, para que el usuario elija con conocimiento."""
    local, remote = conflict.local, conflict.remote
    if local is None:
        return ["Aquí está borrado."]
    if remote is None:
        return ["En el otro dispositivo está borrado."]
    lines = []
    for key in sorted(set(local) | set(remote)):
        if key in ("id", "updated_at") or local.get(key) == remote.get(key):
            continue
        lines.append(f"{key}: aquí «{_short(local.get(key))}» · otro «{_short(remote.get(key))}»")
    return lines[:6] + (["…"] if len(lines) > 6 else [])


def conflict_options(conflict):
    """[(valor, texto)] de lo que se puede hacer con un conflicto, según su tipo."""
    if conflict.reason == "local_edit_remote_delete":
        return [("local", "Conservarlo, con mis cambios"), ("remote", "Borrarlo también aquí")]
    if conflict.reason == "local_delete_remote_edit":
        return [("local", "Dejarlo borrado (también en el otro)"), ("remote", "Recuperarlo con los cambios del otro")]
    options = [("local", "Quedarme con la versión de este dispositivo"), ("remote", "Quedarme con la del otro")]
    if "both" in conflict.options:
        options.append(("both", "Guardar las dos (la otra como tema nuevo)"))
    return options


# ----------------------------------------------------------------- la pantalla
def build_sync_view(page: ft.Page):
    theme = get_theme_colors("HUB")
    st = {"alive": True, "host": None, "session": None, "choices": {}, "found": None, "picked": None, "error": ""}
    body = ft.Column(spacing=12)

    # -- utilidades
    def upd(control):
        if not st["alive"]:
            return
        try:
            control.update()
        except Exception:
            _log.debug("No se pudo refrescar la pantalla de sincronización", exc_info=True)

    def text(value, size=13, color=None, bold=False, **kw):
        return ft.Text(value, size=size, color=color or theme["text_secondary"],
                       weight=ft.FontWeight.BOLD if bold else None, **kw)

    def heading(value):
        return text(value, 16, theme["text_primary"], True)

    def show(controls):
        body.controls = controls
        upd(body)

    def fix_selection():
        # Tras aplicar datos nuevos, el proyecto seleccionado puede ya no existir
        ids = {p.get("id") for p in ds.get_data().get("projects", []) if isinstance(p, dict)}
        if ds.STATE.get("project_id") not in ids:
            ds.STATE["project_id"] = None

    def stop_host():
        host, st["host"] = st["host"], None
        if host:
            try:
                host.stop()
            except Exception:
                _log.warning("No se pudo parar la sincronización", exc_info=True)

    def cleanup():
        st["alive"] = False
        stop_host()

    register_cleanup(page, cleanup)

    def explain(ex, address=""):
        if isinstance(ex, SyncError):
            return ex.message
        if isinstance(ex, (ValueError, RuntimeError)):
            return str(ex)
        return (f"No se pudo conectar con {address}. Comprueba que el otro dispositivo está esperando y que "
                "los dos están en la misma wifi.")

    # -- pantalla 1: elegir papel
    def menu(error=""):
        stop_host()
        st["session"], st["choices"] = None, {}
        controls = [
            text("Pon los dos dispositivos en la misma wifi. Uno espera y enseña un código; el otro lo busca, "
                 "lo escribe y se juntan los datos de los dos."),
            ft.Container(
                content=ft.Column([
                    heading("Este dispositivo espera"),
                    text("Enseña un código de 6 cifras y se queda esperando al otro."),
                    btn(theme, "Esperar al otro dispositivo", ft.Icons.WIFI_TETHERING, lambda e: start_host()),
                ], spacing=8), padding=14, bgcolor=theme["surface_bg"], border_radius=8,
                border=ft.border.all(1, theme["border_color"])),
            ft.Container(
                content=ft.Column([
                    heading("Este dispositivo busca"),
                    text("Encuentra al que está esperando y se empareja con su código."),
                    btn(theme, "Buscar el otro dispositivo", ft.Icons.SEARCH, lambda e: search()),
                ], spacing=8), padding=14, bgcolor=theme["surface_bg"], border_radius=8,
                border=ft.border.all(1, theme["border_color"])),
            text("Los datos viajan sin cifrar por tu wifi: úsalo en casa, no en redes públicas. Antes de aplicar "
                 "cambios se guarda una copia de seguridad.", 12),
        ]
        if error:
            controls.insert(0, text(error, 13, theme["danger"]))
        show(controls)

    # -- pantalla 2a: esperar
    def start_host():
        store = ss.DataStoreAdapter()
        try:
            host = ss.HostSession(store, label="PC" if is_desktop(page) else "Móvil", on_event=on_host_event).start()
        except OSError as ex:
            _log.warning("No se pudo abrir la sincronización", exc_info=True)
            menu(f"No se pudo abrir la sincronización ({ex}). ¿Ya está abierta en otra ventana?")
            return
        st["host"] = host
        host_status.value = "Esperando al otro dispositivo…"
        host_status.color = theme["text_secondary"]
        show_host()

    host_status = text("", 14)

    def on_host_event(name, info):
        messages = {"paired": ("Otro dispositivo emparejado. Esperando a que termine…", None),
                    "synced": ("Sincronizado. Ya puedes salir.", theme["ok"]),
                    "locked": ("Demasiados intentos con un código incorrecto: sesión bloqueada. Para y vuelve "
                               "a abrirla para tener otro código.", theme["danger"])}
        if name in messages:
            host_status.value, color = messages[name]
            host_status.color = color or theme["text_secondary"]
            upd(host_status)
        if name == "synced":
            fix_selection()

    def show_host():
        host = st["host"]
        code = f"{host.code[:3]} {host.code[3:]}"
        ips = sync_net.local_ips()
        where = (" · ".join(f"{ip}" for ip in ips) + f"   (puerto {host.port})") if ips else \
            "No se detecta la wifi: conecta este dispositivo a la red."
        controls = [
            text("Escribe este código en el otro dispositivo:"),
            ft.Text(code, size=44, weight=ft.FontWeight.BOLD, color=theme["accent"], selectable=True),
            text(f"Dirección de este dispositivo: {where}", 13, theme["text_primary"], selectable=True),
        ]
        if not host.discovery:
            controls.append(text("El aviso automático no está disponible: en el otro dispositivo escribe la "
                                 "dirección de arriba.", 12, theme["danger"]))
        if is_desktop(page):
            # Visto en la primera prueba real: con la wifi como red «Pública» el cortafuegos de Windows no deja
            # entrar ni al aviso ni a la conexión, y no hay ningún mensaje que lo diga.
            controls.append(text("Si el otro dispositivo no te encuentra: en Windows la wifi debe estar como red "
                                 "Privada (Configuración → Red e Internet → Wi-Fi) y conviene desconectar la VPN.",
                                 12))
        controls += [host_status, btn(theme, "Parar", ft.Icons.STOP, lambda e: menu())]
        show(controls)

    # -- pantalla 2b: buscar
    addr_field = field(theme, "Dirección del otro dispositivo", width=260)
    code_field = field(theme, "Código de 6 cifras", width=180, max_length=6, keyboard_type=ft.KeyboardType.NUMBER)

    def search():
        st["found"], st["picked"], st["error"] = None, None, ""
        show_search()
        _spawn(search_worker)

    def search_worker():
        try:
            found = sync_net.discover(timeout=2.5)
        except OSError:
            _log.warning("Falló la búsqueda de dispositivos", exc_info=True)
            found = []
        st["found"] = found
        if st["alive"]:
            show_search()

    def pick(device):
        addr_field.value = device["ip"]
        st["picked"] = device
        upd(addr_field)

    def show_search():
        controls = [heading("Buscar el otro dispositivo")]
        if st["found"] is None:
            controls.append(ft.Row([ft.ProgressRing(width=18, height=18), text("Buscando en tu wifi…", expand=True)],
                                   spacing=10))
        elif st["found"]:
            controls.append(text("Encontrado. Toca para elegirlo:"))
            controls += [ft.OutlinedButton(f"{d['label'] or 'Dispositivo'} · {d['ip']}", icon=ft.Icons.DEVICES,
                                           on_click=lambda e, d=d: pick(d),
                                           style=ft.ButtonStyle(color=theme["accent"])) for d in st["found"]]
        else:
            controls.append(text("No se encontró ninguno. Comprueba que el otro está esperando y que los dos están "
                                 "en la misma wifi, o escribe su dirección.", 12))
        controls += [
            btn(theme, "Volver a buscar", ft.Icons.REFRESH, lambda e: search()),
            addr_field, code_field,
        ]
        if st["error"]:
            controls.append(text(st["error"], 13, theme["danger"]))
        controls += [btn(theme, "Conectar", ft.Icons.LINK, lambda e: connect()),
                     ft.TextButton("Cancelar", on_click=lambda e: menu(), style=ft.ButtonStyle(color=theme["text_secondary"]))]
        show(controls)

    def working(message):
        show([ft.Row([ft.ProgressRing(width=18, height=18), text(message, 14, theme["text_primary"], expand=True)],
                     spacing=10)])

    def connect():
        address, code = (addr_field.value or "").strip(), (code_field.value or "").strip()
        if not address or len(code) != 6 or not code.isdigit():
            st["error"] = "Escribe la dirección del otro dispositivo y su código de 6 cifras."
            show_search()
            return
        picked = st["picked"]
        port = picked["port"] if picked and picked["ip"] == address else sync_net.HTTP_PORT
        working("Conectando…")
        _spawn(lambda: connect_worker(address, port, code))

    def connect_worker(address, port, code):
        try:
            session = ss.ClientSession(ss.DataStoreAdapter(), address, port, code)
            session.connect()
        except (SyncError, OSError, ValueError) as ex:
            _log.warning("No se pudo conectar para sincronizar", exc_info=True)
            st["error"] = explain(ex, address)
            if st["alive"]:
                show_search()
            return
        st["session"], st["choices"] = session, {}
        if st["alive"]:
            show_preview()

    # -- pantalla 3: lo que va a pasar
    sync_btn = btn(theme, "Sincronizar", ft.Icons.SYNC, lambda e: commit())

    def choose(cid, value):
        st["choices"][cid] = value
        sync_btn.disabled = len(st["choices"]) < len(st["session"].result.conflicts)
        upd(sync_btn)

    def conflict_card(c):
        group = ft.RadioGroup(
            content=ft.Column([ft.Radio(value=v, label=t, fill_color=theme["accent"],
                                        label_style=ft.TextStyle(color=theme["text_primary"], size=13))
                               for v, t in conflict_options(c)]))
        group.on_change = lambda e, g=group, cid=c.id: choose(cid, g.value)
        newer = {"local": "Lo más reciente es lo de este dispositivo.", "remote": "Lo más reciente es lo del otro."}
        lines = [text(f"{KIND.get(c.kind, c.kind).capitalize()} «{c.title}»", 14, theme["text_primary"], True),
                 text(_REASON[c.reason], 12)]
        lines += [text(line, 12, theme["text_primary"], selectable=True) for line in conflict_lines(c)]
        if c.newer:
            lines.append(text(newer[c.newer], 12))
        lines.append(group)
        return ft.Container(content=ft.Column(lines, spacing=4), padding=12, bgcolor=theme["surface_bg"],
                            border_radius=8, border=ft.border.all(1, theme["danger"]))

    def show_preview():
        session = st["session"]
        result = session.result
        label = session.remote_label or "el otro dispositivo"
        controls = [heading(f"Conectado con {label}")]
        total = summarize(result)
        if not result.changes and not result.conflicts:
            controls.append(text("Los dos dispositivos ya tienen los mismos datos. Pulsa «Sincronizar» para dejarlo "
                                 "anotado.", 13, theme["ok"]))
        for side, who in (("local", "Este dispositivo"), ("remote", "El otro dispositivo")):
            n = total[side]
            if any(n.values()):
                controls.append(text(f"{who}: {n['add']} nuevos, {n['update']} cambiados, {n['delete']} borrados.",
                                     13, theme["text_primary"]))
        if result.changes:
            lines = [text(change_line(c), 12) for c in result.changes[:MAX_SHOWN]]
            if len(result.changes) > MAX_SHOWN:
                lines.append(text(f"… y {len(result.changes) - MAX_SHOWN} más.", 12))
            controls.append(ft.ExpansionTile(title=text(f"Ver los {len(result.changes)} cambios", 13,
                                                        theme["text_primary"]),
                                             controls=lines, tile_padding=ft.padding.symmetric(horizontal=0)))
        controls += [text(n, 12, theme["accent"]) for n in result.notes]
        if result.conflicts:
            controls.append(text(f"Hay {len(result.conflicts)} conflictos: elige qué hacer con cada uno. "
                                 "No se cambia nada hasta que pulses «Sincronizar».", 13, theme["danger"]))
            controls += [conflict_card(c) for c in result.conflicts]
        sync_btn.disabled = bool(result.conflicts)
        controls += [sync_btn, ft.TextButton("Cancelar", on_click=lambda e: menu(),
                                             style=ft.ButtonStyle(color=theme["text_secondary"]))]
        show(controls)

    def commit():
        session = st["session"]
        working("Sincronizando…")
        choices = dict(st["choices"])
        _spawn(lambda: commit_worker(session, choices))

    def commit_worker(session, choices):
        try:
            if session.result.conflicts:
                session.resolve(choices)
            outcome = session.commit()
        except (SyncError, OSError, ValueError, RuntimeError) as ex:
            _log.warning("Falló la sincronización", exc_info=True)
            st["error"] = explain(ex, session.address)
            if st["alive"]:
                show_search()
            return
        fix_selection()
        if st["alive"]:
            show_done(outcome)

    # -- pantalla 4: terminado
    def show_done(outcome):
        controls = [heading("Sincronizado"),
                    text("Los dos dispositivos tienen ahora los mismos datos." if outcome.identical else
                         "Se ha aplicado, pero los dos dispositivos no han quedado idénticos: vuelve a sincronizar.",
                         13, theme["ok"] if outcome.identical else theme["danger"])]
        if outcome.applied_local:
            controls.append(text("Se han actualizado los datos de este dispositivo; la copia anterior está guardada.", 12))
        if outcome.applied_remote:
            controls.append(text("Se han actualizado los datos del otro dispositivo.", 12))
        if not outcome.confirmed:
            controls.append(text("El otro dispositivo no llegó a confirmar. No pasa nada: la próxima vez se "
                                 "comparará de nuevo.", 12, theme["danger"]))
        controls.append(btn(theme, "Volver al Hub", ft.Icons.HOME, lambda e: page.go("/")))
        show(controls)

    menu()

    return ft.View(
        route="/sync",
        bgcolor=theme["bg_main"],
        padding=0,
        appbar=build_appbar(page, theme, "Sincronizar con otro dispositivo", show_settings=False),
        controls=[ft.Container(content=ft.Column([body], scroll=ft.ScrollMode.AUTO, expand=True), padding=20,
                               expand=True)],
    )
