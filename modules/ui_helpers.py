"""Utilidades de UI y sistema compartidas por todos los módulos (Flet 0.25)."""
import datetime
import os
import sys
import subprocess
import threading
import flet as ft
from modules import applog
from modules import data_store as ds

_log = applog.get_logger("ui_helpers")


# ----------------------------------------------------------------- plataforma
def is_desktop(page: ft.Page):
    return page.platform in (ft.PagePlatform.WINDOWS, ft.PagePlatform.LINUX, ft.PagePlatform.MACOS)


def open_with_system(path):
    """Abre un archivo o carpeta con la app por defecto del SO (solo escritorio).

    En Windows, una carpeta se abre con el Explorador: `os.startfile` con una carpeta no abrió nada al
    pulsar «Abrir la carpeta» de Ajustes (2026-12-04), sin dar ningún error.
    """
    if sys.platform == "win32":
        if os.path.isdir(path):
            subprocess.Popen(["explorer", os.path.normpath(path)])  # noqa: S603, S607
        else:
            os.startfile(path)  # noqa: S606
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])


def register_cleanup(page: ft.Page, fn):
    """Registra una función que main.py ejecuta al salir de la vista actual."""
    page.data["cleanups"].append(fn)


# ----------------------------------------------------------------- tamaño
SIDEBAR_W = 208       # barra lateral de navegación (modules/shell.py)
WIDE_PX = 900         # desde aquí hay barra lateral; por debajo, barra inferior
PAGE_PAD = 20         # margen lateral de las pantallas
COMPACT_PX = 700      # contenido más estrecho que esto: tarjetas en vez de columnas


def is_wide(page: ft.Page):
    return (page.width or 1000) >= WIDE_PX


def content_width(page: ft.Page):
    """El ancho que le queda a un módulo, sin la barra lateral. None si aún no se sabe."""
    if not page.width:
        return page.width
    return page.width - SIDEBAR_W if is_wide(page) else page.width


def is_compact(page: ft.Page):
    return (content_width(page) or 1000) < COMPACT_PX


def on_compact_change(page: ft.Page, render):
    """Llama a `render()` cuando el contenido pasa de columnas a tarjetas o al revés."""
    last = {"v": is_compact(page)}

    def handler(e=None):
        now = is_compact(page)
        if now != last["v"]:
            last["v"] = now
            render()
    page.on_resized = handler


# ----------------------------------------------------------------- formato
MONTHS = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")


def parse_date(text):
    """La fecha de un «AAAA-MM-DD», o None si no lo es."""
    try:
        return datetime.date.fromisoformat(str(text or "").strip())
    except ValueError:
        return None


def fmt_date(text):
    """«2027-01-23» → «23 ene 2027». Lo que no es una fecha se enseña tal cual."""
    d = parse_date(text)
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}" if d else str(text or "")


def parse_amount(text):
    try:
        return float(str(text).strip().replace(",", "."))
    except ValueError:
        return None


def fmt_eur(value):
    s = f"{value:,.2f}"  # 1,500.00
    return s.replace(",", "X").replace(".", ",").replace("X", ".") + " €"


def fmt_time(seconds):
    """Duración en minutos y segundos: 3:07."""
    m, s = divmod(int(seconds or 0), 60)
    return f"{m}:{s:02d}"


# ----------------------------------------------------------------- widgets
_SNACK_KEY = "snack_bar"
_SNACK_MS = 4000                    # la duración por defecto de Flet
_snack_lock = threading.Lock()      # dos avisos a la vez no deben mezclar texto y duración


def install_snack(page: ft.Page):
    """Crea el único SnackBar de la sesión. Llamar una vez al iniciar, antes de que suene nada.

    Flet 0.25 envuelve el navegador de la app con cada SnackBar del overlay. Si aparece uno nuevo con
    música sonando, el árbol se recoloca y `flet_audio` cancela los avisos del `ft.Audio` sin volver a
    crearlos: la barra se congela y no pasa al siguiente tema (2026-12-05). Con uno solo, el árbol no cambia.
    """
    bar = page.data.get(_SNACK_KEY)
    if bar is None:
        bar = page.data[_SNACK_KEY] = ft.SnackBar(ft.Text(""))
        page.overlay.append(bar)
    return bar


def snack(page: ft.Page, message, duration=None):
    """Muestra un aviso reutilizando el SnackBar de `install_snack` (`duration` en ms; sin ella, la de Flet)."""
    data = getattr(page, "data", None)
    bar = data.get(_SNACK_KEY) if isinstance(data, dict) else None
    if bar is None:
        if isinstance(data, dict):
            _log.warning("Aviso sin install_snack: se crea un SnackBar nuevo y el reproductor puede dejar de avanzar")
        bar = ft.SnackBar(ft.Text(""))
        if isinstance(data, dict):
            data[_SNACK_KEY] = bar
    with _snack_lock:
        bar.content = ft.Text(message)
        bar.duration = duration or _SNACK_MS  # siempre un número: quitarla deja "" y Flet no sabe leerla
        bar.open = False                # el cliente lo da por cerrado tras mostrarlo: así «open» vuelve a enviarse
        page.open(bar)                  # ya está en el overlay: no añade nada, solo lo abre


def radius(theme, default):
    """Esquinas del tema. Los modos que no fijan ninguna (`radius` es None) conservan la de cada pantalla."""
    value = theme.get("radius")
    return default if value is None else value


def wordmark(theme, size=26):
    """«ArtistOS» como en el branding: «Artist» en el color del texto y «OS» en el de la marca.
    Oscuro va en mayúsculas; Vintage lleva «OS» dentro de una píldora con contorno."""
    mode, head = theme["mode"], theme.get("font_head")
    base = dict(size=size, weight=ft.FontWeight.BOLD, font_family=head)
    artist = ft.Text("ARTIST" if mode == "Oscuro" else "Artist", color=theme["text_primary"], **base)
    if mode == "Vintage":
        os_part = ft.Container(
            ft.Text("OS", color=theme["brand"], size=round(size * 0.6), weight=ft.FontWeight.BOLD, font_family=head),
            border=ft.border.all(2, theme["brand"]), border_radius=size,
            padding=ft.padding.symmetric(horizontal=8, vertical=1))
        return ft.Row([artist, os_part], spacing=8, tight=True, vertical_alignment=ft.CrossAxisAlignment.CENTER)
    return ft.Row([artist, ft.Text("OS", color=theme["brand"], **base)], spacing=0, tight=True)


def btn(theme, text, icon=None, on_click=None, bgcolor=None, **kw):
    """Botón. Sin `bgcolor` es el principal de la pantalla; con `theme["neutral_btn"]`, uno secundario."""
    neutral = bgcolor is not None and bgcolor == theme.get("neutral_btn")
    if theme.get("radius") is not None and "style" not in kw:
        kw["style"] = ft.ButtonStyle(
            shape=ft.RoundedRectangleBorder(radius=theme["radius"]),
            side=ft.BorderSide(1, theme["border_color"]) if neutral else None,
            padding=ft.padding.symmetric(horizontal=14), elevation=0,
            text_style=ft.TextStyle(size=14, weight=ft.FontWeight.W_600, font_family=theme.get("font_body")))
    color = theme["text_primary"] if neutral else theme.get("on_button", ft.Colors.WHITE)
    kw.setdefault("height", 40)
    return ft.ElevatedButton(text, icon=icon, on_click=on_click, bgcolor=bgcolor or theme["button_bg"],
                             color=color, icon_color=color, **kw)


def field(theme, hint, **kw):
    if theme.get("radius") is not None:
        kw.setdefault("border_radius", theme["radius"])
    # Flet 0.25 solo enseña `hint_text` con el cursor dentro: sin etiqueta, el campo vacío no decía qué era.
    kw.setdefault("label", hint)
    kw.setdefault("label_style", ft.TextStyle(color=theme["text_secondary"], size=14))
    return ft.TextField(
        hint_text=hint,
        color=theme["text_primary"],
        border_color=theme["border_color"],
        focused_border_color=theme["accent"],
        hint_style=ft.TextStyle(color=theme["text_secondary"]),
        **kw,
    )


def open_settings(page: ft.Page):
    """Abre Ajustes recordando desde qué pantalla, para volver a ella (y no siempre al Hub)."""
    ds.STATE["settings_return"] = page.route if isinstance(page.route, str) else "/"
    page.go("/settings")


def settings_return_route():
    """La ruta a la que vuelven los Ajustes: la pantalla desde la que se abrieron, o el Hub."""
    route = ds.STATE.get("settings_return")
    ok = isinstance(route, str) and route.startswith("/") and not route.startswith("//") and route != "/settings"
    return route if ok else "/"


def return_from_settings(page: ft.Page):
    """Sale de los Ajustes y vuelve a la pantalla de la que venías, para que deje lo que estabas viendo."""
    route = settings_return_route()
    if route != "/":
        ds.STATE["restore_view"] = route    # el módulo lo lee al construirse y main.py lo borra después
    page.go(route)


def icon_box(theme, icon, tooltip=None, on_click=None, disabled=False):
    """Botón de icono con recuadro: borde fino que se marca con el color del módulo al pasar el ratón,
    y un velo al pulsar."""
    style = ft.ButtonStyle(
        shape=ft.RoundedRectangleBorder(radius=radius(theme, 8)),
        side={ft.ControlState.HOVERED: ft.BorderSide(2, theme["accent"]),
              ft.ControlState.DEFAULT: ft.BorderSide(1, theme["border_color"])},
        overlay_color=ft.Colors.with_opacity(0.14, theme["accent"]),
    )
    return ft.IconButton(icon=icon, icon_color=theme["accent"], tooltip=tooltip, on_click=on_click,
                         disabled=disabled, style=style)


def page_title(theme, title, subtitle=None, size=24):
    """Título de una pantalla, con su descripción debajo."""
    lines = [ft.Text(title, size=size, weight=ft.FontWeight.W_600, color=theme["text_primary"],
                     font_family=theme.get("font_head"), max_lines=1, overflow=ft.TextOverflow.ELLIPSIS)]
    if subtitle:
        lines.append(ft.Text(subtitle, size=13, color=theme["text_secondary"], max_lines=1,
                             overflow=ft.TextOverflow.ELLIPSIS))
    return ft.Column(lines, spacing=0, expand=True)


def build_appbar(page: ft.Page, theme, title, show_settings=True, on_back=None, subtitle=None, actions=None):
    """Barra superior del móvil. `on_back()` sustituye al «volver al Hub» (los Ajustes vuelven a donde estabas).

    `actions()` devuelve los botones de la pantalla. Es una función porque en PC la barra lateral trae su propia
    cabecera (modules/shell.py) y Flet no admite el mismo control en dos sitios.
    """
    buttons = list(actions()) if actions else []
    if show_settings:
        buttons.append(ft.IconButton(ft.Icons.SETTINGS_OUTLINED, icon_color=theme["text_secondary"],
                                     tooltip="Ajustes y Estilos", on_click=lambda _: open_settings(page)))
    return ft.AppBar(
        leading=ft.IconButton(ft.Icons.ARROW_BACK, icon_color=theme["text_secondary"],
                              tooltip="Volver" if on_back else "Volver al Hub",
                              on_click=(lambda _: on_back()) if on_back else (lambda _: page.go("/"))),
        title=ft.Text(title, size=19, weight=ft.FontWeight.W_600, color=theme["text_primary"],
                      font_family=theme.get("font_head"), max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
        bgcolor=theme["bg_main"], elevation=0, elevation_on_scroll=0, title_spacing=0,
        actions=buttons, data={"title": title, "subtitle": subtitle, "actions": actions},
    )


# ----------------------------------------------------------------- piezas comunes de las pantallas
def badge(theme, text, color):
    """Etiqueta de estado o rol. No es un `ft.Chip`: sin `on_click` sale apagado y en los modos claros no se lee."""
    return ft.Container(ft.Text(text, size=12, weight=ft.FontWeight.W_600, color=color, no_wrap=True),
                        padding=ft.padding.symmetric(horizontal=8, vertical=3), border_radius=radius(theme, 4),
                        bgcolor=ft.Colors.with_opacity(0.12, color),
                        border=ft.border.all(1, ft.Colors.with_opacity(0.4, color)))


def status_color(theme, status):
    """El color del estado de un bolo."""
    return {ds.CONFIRMED: theme["ok"], ds.PENDING: theme["warn"], ds.CANCELLED: theme["danger"]}.get(
        status, theme["text_secondary"])


def date_block(theme, text):
    """Día y mes de una fecha en un recuadro, para las listas de bolos."""
    d = parse_date(text)
    return ft.Container(
        ft.Column([ft.Text(f"{d.day:02d}" if d else "?", size=18, weight=ft.FontWeight.BOLD,
                           color=theme["text_primary"]),
                   ft.Text(MONTHS[d.month - 1].upper() if d else "", size=12, color=theme["text_secondary"])],
                  spacing=0, alignment=ft.MainAxisAlignment.CENTER,
                  horizontal_alignment=ft.CrossAxisAlignment.CENTER),
        width=52, height=52, bgcolor=theme["surface_bg"], border_radius=radius(theme, 4))


def panel(theme, content, padding=16, **kw):
    """Tarjeta: superficie con borde fino."""
    return ft.Container(content, padding=padding, bgcolor=theme["card_bg"], border_radius=radius(theme, 4),
                        border=ft.border.all(1, theme["border_color"]), **kw)


def rows_panel(theme, rows):
    """Lista en una sola tarjeta, con una línea entre filas."""
    line = ft.BorderSide(1, theme["border_color"])
    boxes = [ft.Container(row, padding=ft.padding.symmetric(horizontal=14, vertical=8),
                          border=ft.border.only(bottom=line) if i < len(rows) - 1 else None)
             for i, row in enumerate(rows)]
    return panel(theme, ft.Column(boxes, spacing=0), padding=0)


def two_lines(theme, title, subtitle, size=14, **kw):
    """Título y, debajo, una línea secundaria; ocupa lo que sobre en la fila."""
    kw.setdefault("expand", True)
    return ft.Column([
        ft.Text(title, size=size, weight=ft.FontWeight.W_600, color=theme["text_primary"], max_lines=1,
                overflow=ft.TextOverflow.ELLIPSIS),
        ft.Text(subtitle, size=13, color=theme["text_secondary"], max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
    ], spacing=1, **kw)


def empty_state(theme, icon, text):
    """Pantalla o lista sin nada todavía: un icono y qué hacer."""
    return panel(theme, ft.Column([ft.Icon(icon, size=32, color=theme["text_secondary"]),
                                   ft.Text(text, size=14, color=theme["text_secondary"],
                                           text_align=ft.TextAlign.CENTER)],
                                  horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=10),
                 padding=28, alignment=ft.alignment.center)


def segmented(theme, options, selected, on_select):
    """Selector de vista: [(clave, texto)] en una fila, con la elegida marcada."""
    def option(key, text):
        on = key == selected
        return ft.Container(
            ft.Text(text, size=14, weight=ft.FontWeight.W_600,
                    color=theme["text_primary"] if on else theme["text_secondary"]),
            padding=ft.padding.symmetric(horizontal=14, vertical=9), border_radius=radius(theme, 4), ink=True,
            bgcolor=ft.Colors.with_opacity(0.2, theme["accent"]) if on else None,
            on_click=lambda e: on_select(key))
    return ft.Row([ft.Container(ft.Row([option(k, t) for k, t in options], spacing=0, tight=True),
                                border=ft.border.all(1, theme["border_color"]), border_radius=radius(theme, 4))])


def form_dialog(page: ft.Page, theme, title, controls, ok_text, on_ok, width=380):
    """Diálogo modal genérico. on_ok() devuelve False para mantenerlo abierto."""
    def ok(e):
        if on_ok() is not False:
            page.close(dlg)

    w = min(width, int((page.width or width) - 60))
    dlg = ft.AlertDialog(
        modal=True,
        title=ft.Text(title, color=theme["text_primary"], size=17),
        content=ft.Column([ft.Container(height=4), *controls], tight=True, width=w, scroll=ft.ScrollMode.AUTO, spacing=10),
        bgcolor=theme["surface_bg"], shape=ft.RoundedRectangleBorder(radius=radius(theme, 12)),
        actions=[
            ft.TextButton("Cancelar", on_click=lambda _: page.close(dlg),
                          style=ft.ButtonStyle(color=theme["text_secondary"])),
            btn(theme, ok_text, on_click=ok),
        ],
    )
    page.open(dlg)
    return dlg


def confirm_dialog(page: ft.Page, theme, title, text, on_confirm, ok_text="Eliminar"):
    def yes(e):
        page.close(dlg)
        on_confirm()

    dlg = ft.AlertDialog(
        modal=True,
        title=ft.Text(title, color=theme["text_primary"], size=17),
        content=ft.Text(text, color=theme["text_secondary"]),
        bgcolor=theme["surface_bg"], shape=ft.RoundedRectangleBorder(radius=radius(theme, 12)),
        actions=[
            ft.TextButton("Cancelar", on_click=lambda _: page.close(dlg),
                          style=ft.ButtonStyle(color=theme["text_secondary"])),
            btn(theme, ok_text, on_click=yes, bgcolor=theme["danger"]),
        ],
    )
    page.open(dlg)
    return dlg
