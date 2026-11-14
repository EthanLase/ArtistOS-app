"""Pestaña Producer de ControlRoom: estructura álbum → carpeta → tema.

El árbol y los diálogos se movieron tal cual desde lyricraft.py (tarea 2 del backlog de
ControlRoom). Lo que cambia: el tema seleccionado vive en ControlRoomState y, al tocar un tema,
se abre la pestaña LyriCraft.
"""
import os
import flet as ft
from modules import data_store as ds
from modules import library_ops as lo
from modules import applog
from modules.player import get_player
from modules.ui_helpers import snack, btn, field, form_dialog, confirm_dialog

_log = applog.get_logger("producer")


def build_producer_tab(page: ft.Page, theme, state):
    """Devuelve el contenido de la pestaña. `state` es el ControlRoomState compartido."""
    data = state.data
    vintage = theme["mode"] == "Vintage"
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

    tree_view = ft.ListView(expand=True, spacing=4, padding=4)

    def select_track(pi, si, ti):
        state.select(pi, si, ti)
        state.open_editor()

    def render_tree():
        tree_view.controls.clear()
        sel_bg = "#e5d5b5" if vintage else ft.Colors.with_opacity(0.15, theme["dark_accent"])

        def track_tile(trk, pi, si, ti, icon, size):
            sel = (pi == current["proj_idx"] and si == current["sub_idx"] and ti == current["trk_idx"])
            return ft.Container(
                content=ft.ListTile(
                    dense=True,
                    leading=ft.Icon(icon, size=16, color=theme["accent"] if sel else theme["text_secondary"]),
                    title=ft.Text(trk.get("title", "Tema"), size=size, color=theme["text_primary"],
                                  weight=ft.FontWeight.BOLD if sel else ft.FontWeight.NORMAL),
                    selected=sel,
                    on_click=lambda e: select_track(pi, si, ti),
                ),
                bgcolor=sel_bg if sel else None,
                border_radius=4,
            )

        if not data["projects"]:
            tree_view.controls.append(ft.Text("Crea un álbum con «+ Álbum»", size=12, italic=True,
                                              color=theme["text_secondary"]))

        for p_i, proj in enumerate(data["projects"]):
            tiles = [track_tile(t, p_i, None, t_i, ft.Icons.MUSIC_NOTE, 13) for t_i, t in enumerate(proj["tracks"])]
            for s_i, sub in enumerate(proj["subfolders"]):
                sub_tiles = [track_tile(t, p_i, s_i, st_i, ft.Icons.AUDIOTRACK, 12)
                             for st_i, t in enumerate(sub["tracks"])]
                tiles.append(ft.ExpansionTile(
                    leading=ft.Icon(ft.Icons.FOLDER, size=18, color=theme["accent"]),
                    title=ft.Text(sub.get("name", "Carpeta"), size=13, weight=ft.FontWeight.BOLD,
                                  color=theme["text_primary"]),
                    controls=sub_tiles, initially_expanded=True,
                    icon_color=theme["accent"], collapsed_icon_color=theme["text_secondary"],
                ))
            tree_view.controls.append(ft.ExpansionTile(
                leading=ft.Icon(ft.Icons.ALBUM, color=theme["accent"]),
                title=ft.Text(proj.get("name", "Álbum"), size=14, weight=ft.FontWeight.BOLD,
                              color=theme["text_primary"]),
                controls=tiles, initially_expanded=(p_i == current["proj_idx"]),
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

    def add_folder(e=None):
        proj = get_current_project()
        if not proj:
            snack(page, "Crea un álbum primero.")
            return
        name_in = field(theme, "Nombre de la carpeta (Singles, Demos...)", autofocus=True)

        def ok():
            name = (name_in.value or "").strip()
            if not name:
                name_in.error_text = "Obligatorio"
                name_in.update()
                return False
            proj["subfolders"].append({"name": name, "tracks": []})
            ds.save_data()
            render_tree()

        form_dialog(page, theme, f"Nueva carpeta en «{proj.get('name')}»", [name_in], "Crear Carpeta", ok)

    def add_track(e=None):
        proj = get_current_project()
        if not proj:
            snack(page, "Crea un álbum primero.")
            return
        title_in = field(theme, "Título del Tema...", autofocus=True)
        options = [ft.dropdown.Option(key="root", text="Raíz del álbum")]
        options += [ft.dropdown.Option(key=str(i), text=f"Carpeta: {s.get('name')}")
                    for i, s in enumerate(proj["subfolders"])]
        dest_dd = ft.Dropdown(
            options=options, value="root" if current["sub_idx"] is None else str(current["sub_idx"]),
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
            }
            if dest_dd.value == "root":
                proj["tracks"].append(new_t)
                current.update(sub_idx=None, trk_idx=len(proj["tracks"]) - 1)
            else:
                s = int(dest_dd.value)
                proj["subfolders"][s]["tracks"].append(new_t)
                current.update(sub_idx=s, trk_idx=len(proj["subfolders"][s]["tracks"]) - 1)
            ds.save_data()
            get_current_paths()  # crea la carpeta del tema
            render_tree()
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

    def delete_track(e=None):
        trk = get_current_track()
        if not trk:
            snack(page, "No hay ningún tema seleccionado.")
            return

        def do_delete():
            tracks = get_track_list()
            tracks.remove(trk)
            current["trk_idx"] = max(0, current["trk_idx"] - 1)
            ds.save_data()
            render_tree()
            update_editor_fields()

        confirm_dialog(page, theme, "Eliminar tema",
                       f"¿Eliminar «{trk.get('title')}» del proyecto? Los archivos del disco no se borran.",
                       do_delete)

    # ------------------------------------------------------------ layout
    small = dict(height=36)
    hier_buttons = ft.Row([
        btn(theme, "+ Álbum", ft.Icons.CREATE_NEW_FOLDER, add_album, **small),
        btn(theme, "+ Carpeta", ft.Icons.FOLDER, add_folder, **small),
        btn(theme, "+ Tema", ft.Icons.NOTE_ADD, add_track, **small),
        btn(theme, "Renombrar", ft.Icons.EDIT, rename_item, bgcolor=theme["neutral_btn"], **small),
        btn(theme, "Mover", ft.Icons.DRIVE_FILE_MOVE, move_item, bgcolor=theme["neutral_btn"], **small),
        btn(theme, "Eliminar tema", ft.Icons.DELETE, delete_track, bgcolor=theme["danger"], **small),
    ], wrap=True, spacing=6, run_spacing=6)

    panel = ft.Container(
        content=ft.Column([hier_buttons, ft.Divider(height=8, color=theme["border_color"]), tree_view],
                          expand=True),
        expand=True, bgcolor=theme["surface_bg"], padding=10, border_radius=8,
        border=ft.border.all(1.5, theme["border_color"]),
    )

    render_tree()
    ready["v"] = True
    return panel
