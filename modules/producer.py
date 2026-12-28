"""Pestaña Producer de ControlRoom: estructura álbum → carpeta → tema y ficha del proyecto.

El árbol y los diálogos se movieron tal cual desde lyricraft.py (tarea 2 del backlog de
ControlRoom). Lo que cambia: el tema seleccionado vive en ControlRoomState y, al tocar un tema,
se abre la pestaña LyriCraft. La ficha (estado, fecha objetivo, notas) es la tarea 4.
"""
import os
import re
from datetime import date, datetime
import flet as ft
from modules import data_store as ds
from modules import library_ops as lo
from modules import applog
from modules.player import get_player
from modules.ui_helpers import btn, confirm_dialog, field, fmt_date, form_dialog, snack

_log = applog.get_logger("producer")

DEFAULT_STATUS = "Activo"
_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def parse_target_date(text):
    """Valida la fecha objetivo. Devuelve (valor_a_guardar, error).

    "" (o solo espacios) borra la fecha. Solo se acepta exactamente AAAA-MM-DD y una fecha
    que exista; date.fromisoformat sola admitiría otros formatos (20270301, 2027-W09...).
    """
    text = (text or "").strip()
    if not text:
        return "", None
    if not _ISO_DATE.fullmatch(text):
        return None, "Usa el formato AAAA-MM-DD"
    try:
        date.fromisoformat(text)
    except ValueError:
        return None, "Esa fecha no existe"
    return text, None


def team_rows(proj, contacts):
    """Equipo del proyecto listo para mostrar: [(contact_id, nombre, rol)].

    Ignora los contactos que ya no existen en Roster y las entradas mal formadas. Un rol vacío
    toma el rol general del contacto en Roster.
    """
    team = proj.get("team")
    if not isinstance(team, list):
        return []
    by_id = {c.get("id"): c for c in contacts}
    rows, seen = [], set()
    for member in team:
        cid = member.get("contact_id") if isinstance(member, dict) else None
        contact = by_id.get(cid)
        if contact is None or cid in seen:
            continue
        seen.add(cid)
        rows.append((cid, contact.get("name", "Contacto"), (member.get("role") or "").strip() or contact.get("role", "")))
    return rows


def all_tracks(proj):
    """Temas de la raíz y de todas las carpetas del álbum."""
    return proj["tracks"] + [t for sub in proj["subfolders"] for t in sub["tracks"]]


def count_text(n, one, many):
    """«1 tema», «3 temas»."""
    return f"{n} {one if n == 1 else many}"


def lyrics_count(tracks):
    """Cuántos de esos temas tienen letra (se perderían al borrarlos)."""
    return sum(1 for t in tracks if (t.get("lyrics") or "").strip())


def remove_album(projects, current, p_idx):
    """Quita el álbum p_idx y deja `current` apuntando a algo válido (o a nada).

    La selección se queda donde estaba si era otro álbum (ajustando el índice) y pasa al
    álbum anterior si era este. Devuelve el álbum quitado.
    """
    proj = projects.pop(p_idx)
    sel = current["proj_idx"]
    if sel > p_idx:
        current["proj_idx"] = sel - 1
    elif sel == p_idx:
        current.update(proj_idx=max(0, p_idx - 1), sub_idx=None, trk_idx=0)
    return proj


def remove_track(projects, current, p_idx, s_idx, t_idx):
    """Quita el tema t_idx de la raíz (s_idx None) o de la carpeta s_idx del álbum p_idx.

    Si la selección estaba en esa misma lista, se ajusta: el tema borrado pasa al anterior y
    los posteriores bajan un índice. Devuelve el tema quitado.
    """
    proj = projects[p_idx]
    tracks = proj["tracks"] if s_idx is None else proj["subfolders"][s_idx]["tracks"]
    trk = tracks.pop(t_idx)
    if current["proj_idx"] == p_idx and current["sub_idx"] == s_idx and current["trk_idx"] >= t_idx:
        current["trk_idx"] = max(0, current["trk_idx"] - 1)
    return trk


def remove_folder(proj, current, s_idx, selected_here):
    """Quita la carpeta s_idx del álbum y pasa sus temas al final de la raíz.

    `selected_here` indica si la selección está en este álbum. Si estaba dentro de la carpeta,
    sigue en el mismo tema, ahora en la raíz. Devuelve cuántos temas se movieron.
    """
    sub = proj["subfolders"].pop(s_idx)
    base = len(proj["tracks"])
    proj["tracks"].extend(sub["tracks"])
    if selected_here and current["sub_idx"] is not None:
        if current["sub_idx"] == s_idx:
            current.update(sub_idx=None, trk_idx=base + current["trk_idx"] if sub["tracks"] else 0)
        elif current["sub_idx"] > s_idx:
            current["sub_idx"] -= 1
    return len(sub["tracks"])


def track_destinations(projects):
    """Sitios donde puede ir un tema nuevo: [(clave, texto)], con clave «álbum:carpeta» y «-» para la raíz."""
    dests = []
    for p_i, p in enumerate(projects):
        name = p.get("name", "Álbum")
        dests.append((f"{p_i}:-", f"{name}  ›  Raíz del álbum"))
        dests += [(f"{p_i}:{s_i}", f"{name}  ›  {s.get('name', 'Carpeta')}") for s_i, s in enumerate(p["subfolders"])]
    return dests


def parse_destination(key):
    """«2:-» → (2, None); «2:1» → (2, 1)."""
    p_s, s_s = key.split(":")
    return int(p_s), None if s_s == "-" else int(s_s)


def project_summary(proj):
    """Línea corta para el árbol: «Estado · 1 mar 2027»."""
    return " · ".join(x for x in (proj.get("status") or "", fmt_date(proj.get("target_date"))) if x)


def build_producer_tab(page: ft.Page, theme, state):
    """Devuelve el contenido de la pestaña. `state` es el ControlRoomState compartido."""
    data = state.data
    ready = {"v": False}
    current = state.current
    player = get_player(page)

    # Mismos nombres que en lyricraft.py, para que el código movido no cambie
    get_current_project = state.project
    get_track_list = state.track_list
    get_current_track = state.track
    get_current_paths = state.paths
    update_editor_fields = state.selection_changed

    def flush_pending():
        state.flush_pending()

    tree_view = ft.ListView(expand=True, spacing=8, padding=0)

    def select_track(pi, si, ti):
        state.select(pi, si, ti)
        state.open_editor()

    def render_tree():
        tree_view.controls.clear()
        sel_bg = ft.Colors.with_opacity(0.15, theme["accent"])
        flat = ft.RoundedRectangleBorder(radius=0)      # sin las líneas negras de Flet al desplegar

        def row_menu(target):
            """Menú «⋮» de la fila: actúa sobre ese elemento, sin tener que seleccionarlo antes."""
            kind, p_i = target[0], target[1]
            items = []
            if kind == "proj":
                items += [ft.PopupMenuItem(text="Nuevo tema aquí", icon=ft.Icons.NOTE_ADD,
                                           on_click=lambda e: add_track(dest=f"{p_i}:-")),
                          ft.PopupMenuItem(text="Nueva carpeta", icon=ft.Icons.CREATE_NEW_FOLDER,
                                           on_click=lambda e: add_folder(p_idx=p_i))]
            elif kind == "sub":
                items.append(ft.PopupMenuItem(text="Nuevo tema aquí", icon=ft.Icons.NOTE_ADD,
                                              on_click=lambda e: add_track(dest=f"{p_i}:{target[2]}")))
            items.append(ft.PopupMenuItem(text="Eliminar", icon=ft.Icons.DELETE,
                                          on_click=lambda e: delete_target(target)))
            return ft.PopupMenuButton(icon=ft.Icons.MORE_VERT, icon_color=theme["text_secondary"],
                                      tooltip="Opciones", items=items)

        def titled(text, size, target):
            """Título de álbum o carpeta con su menú; la flecha de abrir/cerrar sigue en su sitio."""
            return ft.Row([
                ft.Text(text, size=size, weight=ft.FontWeight.BOLD, color=theme["text_primary"], expand=True,
                        max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                row_menu(target),
            ], spacing=0, vertical_alignment=ft.CrossAxisAlignment.CENTER)

        def track_tile(trk, pi, si, ti, icon, size):
            sel = (pi == current["proj_idx"] and si == current["sub_idx"] and ti == current["trk_idx"])
            return ft.Container(
                content=ft.ListTile(
                    dense=True, selected_tile_color=sel_bg,
                    leading=ft.Icon(icon, size=18, color=theme["accent"] if sel else theme["text_secondary"]),
                    title=ft.Text(trk.get("title", "Tema"), size=size, color=theme["text_primary"],
                                  weight=ft.FontWeight.BOLD if sel else ft.FontWeight.NORMAL),
                    selected=sel,
                    trailing=row_menu(("trk", pi, si, ti)),
                    on_click=lambda e: select_track(pi, si, ti),
                ),
                border_radius=4,
            )

        if not data["projects"]:
            tree_view.controls.append(ft.Text("Crea un álbum con «+ Álbum»", size=14, color=theme["text_secondary"]))

        for p_i, proj in enumerate(data["projects"]):
            tiles = [track_tile(t, p_i, None, t_i, ft.Icons.MUSIC_NOTE, 14) for t_i, t in enumerate(proj["tracks"])]
            for s_i, sub in enumerate(proj["subfolders"]):
                sub_tiles = [track_tile(t, p_i, s_i, st_i, ft.Icons.AUDIOTRACK, 14)
                             for st_i, t in enumerate(sub["tracks"])]
                tiles.append(ft.ExpansionTile(
                    leading=ft.Icon(ft.Icons.FOLDER, size=18, color=theme["accent"]),
                    title=titled(sub.get("name", "Carpeta"), 14, ("sub", p_i, s_i)),
                    controls=sub_tiles, initially_expanded=True, shape=flat, collapsed_shape=flat,
                    controls_padding=ft.padding.only(left=16),
                    icon_color=theme["accent"], collapsed_icon_color=theme["text_secondary"],
                ))
            summary = project_summary(proj)
            tree_view.controls.append(ft.ExpansionTile(
                leading=ft.Icon(ft.Icons.ALBUM, color=theme["accent"]),
                title=titled(proj.get("name", "Álbum"), 16, ("proj", p_i)),
                subtitle=ft.Text(summary, size=13, color=theme["text_secondary"]) if summary else None,
                controls=tiles, initially_expanded=(p_i == current["proj_idx"]), shape=flat, collapsed_shape=flat,
                controls_padding=ft.padding.only(left=12), bgcolor=theme["card_bg"], collapsed_bgcolor=theme["card_bg"],
                icon_color=theme["accent"], collapsed_icon_color=theme["text_secondary"],
            ))
        if ready["v"]:
            tree_view.update()

    state.on_tree(render_tree)

    # ------------------------------------------------------------ diálogos de jerarquía
    def add_album(e=None):
        name_in = field(theme, "Nombre del Álbum / Proyecto...", autofocus=True)

        def ok():
            name = (name_in.value or "").strip()
            if not name:
                name_in.error_text = "Obligatorio"
                name_in.update()
                return False
            flush_pending()
            folder = ds.safe_name(name)
            data["projects"].append({
                "id": ds.new_id("proj"), "name": name, "folder": folder, "module": "LyriCraft",
                "status": "Activo", "subfolders": [], "tracks": [],
            })
            ds.save_data()
            ds.ensure_folder(os.path.join(ds.MUSIC_DIR, folder))
            current.update(proj_idx=len(data["projects"]) - 1, sub_idx=None, trk_idx=0)
            render_tree()
            update_editor_fields()

        form_dialog(page, theme, "Crear Nuevo Álbum", [name_in], "Crear Álbum", ok)

    def add_folder(e=None, p_idx=None):
        """Nueva carpeta en cualquier álbum. p_idx: álbum elegido de antemano (menú «⋮» del álbum)."""
        projects = data["projects"]
        if not projects:
            snack(page, "Crea un álbum primero.")
            return
        if p_idx is None:
            p_idx = current["proj_idx"] if 0 <= current["proj_idx"] < len(projects) else 0
        name_in = field(theme, "Nombre de la carpeta (Singles, Demos...)", autofocus=True)
        proj_dd = ft.Dropdown(
            label="Álbum", value=str(p_idx),
            options=[ft.dropdown.Option(key=str(i), text=p.get("name", "Álbum")) for i, p in enumerate(projects)],
            bgcolor=theme["dropdown_bg"], color=theme["text_primary"], border_color=theme["border_color"])

        def ok():
            name = (name_in.value or "").strip()
            if not name:
                name_in.error_text = "Obligatorio"
                name_in.update()
                return False
            projects[int(proj_dd.value)]["subfolders"].append({"name": name, "tracks": []})
            ds.save_data()
            state.tree_changed()

        form_dialog(page, theme, "Nueva carpeta", [name_in, proj_dd], "Crear Carpeta", ok)

    def add_track(e=None, dest=None):
        """Nuevo tema en cualquier álbum o carpeta. dest: «álbum:carpeta» elegido de antemano (menú «⋮»)."""
        projects = data["projects"]
        if not projects:
            snack(page, "Crea un álbum primero.")
            return
        dests = track_destinations(projects)
        if dest is None:
            p, s = current["proj_idx"], current["sub_idx"]
            dest = f"{p}:{'-' if s is None else s}"
        if dest not in dict(dests):
            dest = dests[0][0]  # selección vacía o fuera de rango: el primer álbum
        title_in = field(theme, "Título del Tema...", autofocus=True)
        dest_dd = ft.Dropdown(
            label="Dónde", value=dest, options=[ft.dropdown.Option(key=k, text=t) for k, t in dests],
            bgcolor=theme["dropdown_bg"], color=theme["text_primary"], border_color=theme["border_color"])

        def ok():
            title = (title_in.value or "").strip()
            if not title:
                title_in.error_text = "Obligatorio"
                title_in.update()
                return False
            flush_pending()
            new_t = {
                "id": ds.new_id("track"), "title": title, "folder": ds.safe_name(title), "lyrics": "",
                "font_size": 16, "text_color": "Blanco", "alignment": "Izquierda", "beat_path": "", "daw_path": "",
                "beat_origin": "", "mix_path": "",
            }
            p, s = parse_destination(dest_dd.value)
            tracks = projects[p]["tracks"] if s is None else projects[p]["subfolders"][s]["tracks"]
            tracks.append(new_t)
            current.update(proj_idx=p, sub_idx=s, trk_idx=len(tracks) - 1)
            ds.save_data()
            get_current_paths()  # crea la carpeta del tema, dentro de la de su álbum
            state.tree_changed()
            update_editor_fields()

        form_dialog(page, theme, "Añadir Nuevo Tema", [title_in, dest_dd], "Guardar Tema", ok)

    def rename_item(e=None):
        proj = get_current_project()
        if not proj:
            return
        flush_pending()
        targets = {}
        trk = get_current_track()
        if trk:
            targets["trk"] = ("Tema", trk, "title")
        s = current["sub_idx"]
        if s is not None and 0 <= s < len(proj["subfolders"]):
            targets["sub"] = ("Carpeta", proj["subfolders"][s], "name")
        targets["proj"] = ("Álbum", proj, "name")
        first = next(iter(targets))

        name_in = field(theme, "Nuevo nombre...", value=targets[first][1].get(targets[first][2], ""), autofocus=True)
        dd = ft.Dropdown(
            options=[ft.dropdown.Option(key=k, text=v[0]) for k, v in targets.items()], value=first,
            bgcolor=theme["dropdown_bg"], color=theme["text_primary"], border_color=theme["border_color"])

        def on_dd(ev):
            _label, obj, key = targets[dd.value]
            name_in.value = obj.get(key, "")
            name_in.update()

        dd.on_change = on_dd

        def ok():
            new_name = (name_in.value or "").strip()
            if not new_name:
                name_in.error_text = "Obligatorio"
                name_in.update()
                return False
            _label, obj, key = targets[dd.value]
            obj[key] = new_name  # la carpeta en disco ('folder') se mantiene estable
            ds.save_data()
            render_tree()
            update_editor_fields()

        form_dialog(page, theme, "Renombrar elemento", [dd, name_in], "Actualizar", ok)

    def move_item(e=None):
        """Mueve el tema seleccionado (o su carpeta) a otro álbum / carpeta."""
        proj = get_current_project()
        if not proj:
            snack(page, "No hay ningún álbum.")
            return
        flush_pending()
        trk = get_current_track()
        s_idx = current["sub_idx"]
        sub = proj["subfolders"][s_idx] if s_idx is not None and 0 <= s_idx < len(proj["subfolders"]) else None
        what = {}
        if trk:
            what["trk"] = f"Tema: {trk.get('title')}"
        if sub:
            what["sub"] = f"Carpeta completa: {sub.get('name')}"
        if not what:
            snack(page, "Selecciona un tema para moverlo.")
            return
        projects = data["projects"]

        what_dd = ft.Dropdown(options=[ft.dropdown.Option(key=k, text=v) for k, v in what.items()],
                              value=next(iter(what)), bgcolor=theme["dropdown_bg"], color=theme["text_primary"],
                              border_color=theme["border_color"])
        dest_dd = ft.Dropdown(options=[], bgcolor=theme["dropdown_bg"], color=theme["text_primary"],
                              border_color=theme["border_color"], hint_text="Destino")
        hint = ft.Text("", size=12, color=theme["text_secondary"])

        def build_destinations(update=True):
            opts = []
            if what_dd.value == "trk":
                for p_i, p in enumerate(projects):
                    if not (p is proj and sub is None):
                        opts.append(ft.dropdown.Option(key=f"{p_i}:-", text=f"{p['name']}  ›  Raíz del álbum"))
                    for c_i, c in enumerate(p["subfolders"]):
                        if not (p is proj and c is sub):
                            opts.append(ft.dropdown.Option(key=f"{p_i}:{c_i}", text=f"{p['name']}  ›  {c['name']}"))
                hint.value = ("Si el destino es otro álbum, también se mueven sus archivos (beat) a la carpeta "
                              "de ese álbum.")
            else:
                for p_i, p in enumerate(projects):
                    if p is not proj:
                        opts.append(ft.dropdown.Option(key=str(p_i), text=p["name"]))
                hint.value = ("Las carpetas no se anidan: la carpeta se mueve entera (con sus temas) a otro "
                              "álbum. Si ya existe una con ese nombre se llamará «nombre (2)».")
            dest_dd.options = opts
            dest_dd.value = opts[0].key if opts else None
            if update:
                _update_controls(dest_dd, hint)

        def _update_controls(*ctrls):
            for c in ctrls:
                try:
                    c.update()
                except Exception:
                    _log.debug("No se pudo refrescar un control", exc_info=True)

        what_dd.on_change = lambda ev: build_destinations()
        build_destinations(update=False)

        def ok():
            if not dest_dd.value:
                snack(page, "No hay otro destino disponible: crea otro álbum o carpeta.")
                return False
            if player.current_path and ds.is_inside(player.current_path, ds.MUSIC_DIR):
                player.stop()  # el archivo sonando podría estar bloqueado y no dejar moverlo
            try:
                if what_dd.value == "trk":
                    p_s, c_s = dest_dd.value.split(":")
                    dst_proj = projects[int(p_s)]
                    dst_list = dst_proj["tracks"] if c_s == "-" else dst_proj["subfolders"][int(c_s)]["tracks"]
                    lo.move_track(proj, get_track_list(), trk, dst_proj, dst_list)
                    current.update(proj_idx=int(p_s), sub_idx=None if c_s == "-" else int(c_s),
                                   trk_idx=len(dst_list) - 1)
                    msg = f"«{trk.get('title')}» movido a {dst_proj['name']}"
                else:
                    dst_proj = projects[int(dest_dd.value)]
                    new_name = lo.move_subfolder(proj, sub, dst_proj)
                    current.update(proj_idx=int(dest_dd.value), sub_idx=len(dst_proj["subfolders"]) - 1, trk_idx=0)
                    msg = f"Carpeta «{new_name}» movida a {dst_proj['name']}"
            except (OSError, ValueError) as ex:
                current["trk_idx"] = 0
                ds.save_data()  # el reparto parcial (si lo hay) queda consistente
                render_tree()
                update_editor_fields()
                snack(page, f"No se pudo mover: {ex}")
                return False
            ds.save_data()
            render_tree()
            update_editor_fields()
            snack(page, msg)

        form_dialog(page, theme, "Mover", [what_dd, dest_dd, hint], "Mover", ok)

    def delete_target(target):
        """Elimina el elemento de una fila del árbol (tarea 6), tras confirmar.

        target: ("trk", álbum, carpeta|None, tema), ("sub", álbum, carpeta) o ("proj", álbum).
        Las letras solo viven en el JSON: borrar un tema o un álbum las pierde. Los archivos del
        disco no se tocan nunca. Una carpeta no borra temas: los pasa a la raíz del álbum.
        """
        flush_pending()
        projects = data["projects"]
        kind, p_idx = target[0], target[1]
        proj = projects[p_idx]
        if kind == "trk":
            _k, _p, s_idx, t_idx = target
            trk = (proj["tracks"] if s_idx is None else proj["subfolders"][s_idx]["tracks"])[t_idx]
            lost = " Su letra se perderá." if lyrics_count([trk]) else ""
            text = f"¿Eliminar el tema «{trk.get('title', 'Tema')}»?{lost}"
        elif kind == "sub":
            s_idx = target[2]
            sub = proj["subfolders"][s_idx]
            n = count_text(len(sub["tracks"]), "tema", "temas")
            moved = f" Sus temas ({n}) pasan a la raíz de «{proj.get('name', 'Álbum')}», con sus letras." \
                if sub["tracks"] else " Está vacía."
            text = f"¿Eliminar la carpeta «{sub.get('name', 'Carpeta')}»?{moved}"
        else:
            tracks = all_tracks(proj)
            with_lyrics = lyrics_count(tracks)
            lost = f" Se perderán {count_text(with_lyrics, 'letra', 'letras')}." if with_lyrics else ""
            text = f"¿Eliminar el álbum «{proj.get('name', 'Álbum')}» ({count_text(len(tracks), 'tema', 'temas')})?{lost}"

        def do_delete():
            if kind == "trk":
                gone = remove_track(projects, current, p_idx, s_idx, t_idx)
                msg = f"Tema «{gone.get('title', 'Tema')}» eliminado."
            elif kind == "sub":
                moved = remove_folder(proj, current, s_idx, selected_here=current["proj_idx"] == p_idx)
                msg = f"Carpeta «{sub.get('name', 'Carpeta')}» eliminada."
                if moved:
                    msg += f" {count_text(moved, 'tema pasa', 'temas pasan')} a la raíz."
            else:
                gone = remove_album(projects, current, p_idx)
                if ds.STATE.get("project_id") == gone.get("id"):
                    ds.STATE["project_id"] = None  # el Hub ya no puede volver a abrirlo
                msg = f"Álbum «{gone.get('name', 'Álbum')}» eliminado."
            ds.save_data()
            state.tree_changed()
            update_editor_fields()
            snack(page, msg)

        confirm_dialog(page, theme, "Eliminar", text + " Los archivos del disco no se borran.", do_delete)

    # ------------------------------------------------------------ layout
    # ------------------------------------------------------------ ficha del proyecto (tarea 4)
    first_day, last_day = datetime(1900, 1, 1), datetime(2100, 12, 31)  # rango del calendario

    def open_project_card(e=None):
        projects = data["projects"]
        if not projects:
            snack(page, "Crea un álbum primero.")
            return
        flush_pending()
        shown = {"idx": current["proj_idx"] if 0 <= current["proj_idx"] < len(projects) else 0}
        drafts = {}  # índice de proyecto -> valores ya validados en este diálogo, sin guardar aún

        proj_dd = ft.Dropdown(
            label="Proyecto", value=str(shown["idx"]),
            options=[ft.dropdown.Option(key=str(i), text=p.get("name", "Álbum")) for i, p in enumerate(projects)],
            bgcolor=theme["dropdown_bg"], color=theme["text_primary"], border_color=theme["border_color"])
        status_in = field(theme, "Activo, Mezcla, Publicado...", label="Estado")
        date_in = field(theme, "AAAA-MM-DD (vacío = sin fecha)", label="Fecha objetivo", expand=True)
        notes_in = field(theme, "Notas para el manager...", label="Notas", multiline=True, min_lines=3, max_lines=6)

        def values_of(idx):
            if idx in drafts:
                return drafts[idx]
            p = projects[idx]
            return {"status": p.get("status", DEFAULT_STATUS), "target_date": p.get("target_date", ""),
                    "notes": p.get("notes", "")}

        def load(idx):
            v = values_of(idx)
            status_in.value, date_in.value, notes_in.value = v["status"], v["target_date"], v["notes"]
            date_in.error_text = None

        def keep_draft():
            """Pasa al borrador lo escrito para el proyecto mostrado. False si la fecha no vale."""
            value, error = parse_target_date(date_in.value)
            date_in.error_text = error
            if error:
                return False
            drafts[shown["idx"]] = {"status": (status_in.value or "").strip() or DEFAULT_STATUS,
                                    "target_date": value, "notes": notes_in.value or ""}
            return True

        def refresh_inputs():
            for c in (proj_dd, status_in, date_in, notes_in):
                try:
                    c.update()
                except Exception:
                    _log.debug("No se pudo refrescar la ficha", exc_info=True)

        def on_project(ev):
            new = int(proj_dd.value)
            if new != shown["idx"]:
                if keep_draft():
                    shown["idx"] = new
                    load(new)
                else:
                    proj_dd.value = str(shown["idx"])  # no se cambia de proyecto con una fecha no válida
            refresh_inputs()

        proj_dd.on_change = on_project

        def on_pick(ev):
            if picker.value:
                date_in.value = picker.value.date().isoformat()
                date_in.error_text = None
                refresh_inputs()

        picker = ft.DatePicker(first_date=first_day, last_date=last_day, help_text="Fecha objetivo",
                               cancel_text="Cancelar", confirm_text="Aceptar", on_change=on_pick)

        def open_calendar(ev):
            value, _error = parse_target_date(date_in.value)
            initial = datetime.fromisoformat(value) if value else None
            # Una fecha inicial fuera de [first_date, last_date] hace fallar el calendario
            picker.value = initial if initial and first_day <= initial <= last_day else None
            page.open(picker)

        def ok():
            if not keep_draft():
                refresh_inputs()
                return False
            for idx, values in drafts.items():
                projects[idx].update(values)
            ds.save_data()
            render_tree()
            snack(page, "Ficha guardada.")

        load(shown["idx"])
        calendar_btn = ft.IconButton(ft.Icons.CALENDAR_MONTH, icon_color=theme["accent"],
                                     tooltip="Elegir en el calendario", on_click=open_calendar)
        form_dialog(page, theme, "Ficha del proyecto",
                    [proj_dd, status_in, ft.Row([date_in, calendar_btn], spacing=4), notes_in], "Guardar", ok)

    # ------------------------------------------------------------ equipo del proyecto (tarea 5)
    def open_team_dialog(e=None):
        projects = data["projects"]
        if not projects:
            snack(page, "Crea un álbum primero.")
            return
        flush_pending()
        contacts = data["contacts"]
        by_id = {c.get("id"): c for c in contacts}
        shown = {"idx": current["proj_idx"] if 0 <= current["proj_idx"] < len(projects) else 0}
        drafts = {}  # índice de proyecto -> [{"contact_id", "role"}] editado en este diálogo

        def default_role(cid):
            return by_id.get(cid, {}).get("role") or "Colaborador"

        def members(idx):
            if idx not in drafts:
                drafts[idx] = [{"contact_id": cid, "role": role}
                               for cid, _name, role in team_rows(projects[idx], contacts)]
            return drafts[idx]

        proj_dd = ft.Dropdown(
            label="Proyecto", value=str(shown["idx"]),
            options=[ft.dropdown.Option(key=str(i), text=p.get("name", "Álbum")) for i, p in enumerate(projects)],
            bgcolor=theme["dropdown_bg"], color=theme["text_primary"], border_color=theme["border_color"])
        members_col = ft.Column(spacing=4)
        add_dd = ft.Dropdown(label="Contacto de Roster", bgcolor=theme["dropdown_bg"], color=theme["text_primary"],
                             border_color=theme["border_color"])
        role_in = field(theme, "Mezcla, Portada, Productor...", label="Rol en este proyecto")
        hint = ft.Text("", size=12, color=theme["text_secondary"])

        def refresh_inputs():
            for c in (proj_dd, members_col, add_dd, role_in, add_btn, hint):
                try:
                    c.update()
                except Exception:
                    _log.debug("No se pudo refrescar el diálogo de equipo", exc_info=True)

        def set_role(member, value):
            member["role"] = value or ""

        def remove(cid):
            drafts[shown["idx"]][:] = [m for m in members(shown["idx"]) if m["contact_id"] != cid]
            render()
            refresh_inputs()

        def render():
            team = members(shown["idx"])
            members_col.controls = [
                ft.Row([
                    ft.Text(by_id[m["contact_id"]].get("name", "Contacto"), width=120, max_lines=1,
                            overflow=ft.TextOverflow.ELLIPSIS, color=theme["text_primary"]),
                    field(theme, default_role(m["contact_id"]), value=m["role"], expand=True, dense=True,
                          on_change=lambda ev, m=m: set_role(m, ev.control.value)),
                    ft.IconButton(ft.Icons.PERSON_REMOVE, icon_color=theme["danger"], tooltip="Quitar del equipo",
                                  on_click=lambda ev, cid=m["contact_id"]: remove(cid)),
                ], spacing=4)
                for m in team
            ] or [ft.Text("Nadie en el equipo todavía.", size=12, italic=True, color=theme["text_secondary"])]
            in_team = {m["contact_id"] for m in team}
            free = [c for c in contacts if c.get("id") not in in_team]
            add_dd.options = [ft.dropdown.Option(key=c["id"], text=f"{c.get('name', 'Contacto')} ({c.get('role', '')})")
                              for c in free]
            add_dd.value = None
            role_in.value = ""
            add_dd.disabled = role_in.disabled = add_btn.disabled = not free
            if not contacts:
                hint.value = "No hay contactos: añádelos en Roster."
            elif not free:
                hint.value = "Todos los contactos de Roster ya están en este equipo."
            else:
                hint.value = ""

        def on_project(ev):
            shown["idx"] = int(proj_dd.value)
            render()
            refresh_inputs()

        def on_contact(ev):
            if add_dd.value:
                role_in.value = default_role(add_dd.value)  # se puede cambiar por el de este proyecto
                refresh_inputs()

        def on_add(ev):
            cid = add_dd.value
            if not cid or cid not in by_id:
                hint.value = "Elige un contacto."
                refresh_inputs()
                return
            if any(m["contact_id"] == cid for m in members(shown["idx"])):
                hint.value = "Ya está en el equipo."
                refresh_inputs()
                return
            members(shown["idx"]).append({"contact_id": cid, "role": (role_in.value or "").strip()})
            render()
            refresh_inputs()

        proj_dd.on_change = on_project
        add_dd.on_change = on_contact
        add_btn = btn(theme, "Añadir al equipo", ft.Icons.PERSON_ADD, on_add)

        def ok():
            for idx, team in drafts.items():
                projects[idx]["team"] = [{"contact_id": m["contact_id"],
                                          "role": (m["role"] or "").strip() or default_role(m["contact_id"])}
                                         for m in team]
            ds.save_data()
            snack(page, "Equipo guardado.")

        render()
        form_dialog(page, theme, "Equipo del proyecto",
                    [proj_dd, members_col, ft.Divider(height=8, color=theme["border_color"]),
                     add_dd, role_in, add_btn, hint], "Guardar", ok, width=440)

    small = dict(height=36)
    # Un solo botón principal: lo que más se crea es un tema
    hier_buttons = ft.Row([
        btn(theme, "+ Tema", None, add_track, **small),
        btn(theme, "+ Álbum", None, add_album, bgcolor=theme["neutral_btn"], **small),
        btn(theme, "+ Carpeta", None, add_folder, bgcolor=theme["neutral_btn"], **small),
        btn(theme, "Ficha", ft.Icons.INFO_OUTLINE, open_project_card, bgcolor=theme["neutral_btn"], **small),
        btn(theme, "Equipo", ft.Icons.GROUPS, open_team_dialog, bgcolor=theme["neutral_btn"], **small),
        btn(theme, "Renombrar", ft.Icons.EDIT, rename_item, bgcolor=theme["neutral_btn"], **small),
        btn(theme, "Mover", ft.Icons.DRIVE_FILE_MOVE, move_item, bgcolor=theme["neutral_btn"], **small),
    ], wrap=True, spacing=6, run_spacing=6)

    panel = ft.Container(
        content=ft.Column([hier_buttons, ft.Container(height=2), tree_view],
                          expand=True),
        expand=True,
    )

    render_tree()
    ready["v"] = True
    return panel
