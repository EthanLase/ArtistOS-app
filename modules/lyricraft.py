import os
import time
import threading
import flet as ft
from modules import data_store as ds
from modules import library_ops as lo
from modules import applog
from modules.player import get_player
from modules.theme_manager import get_theme_colors
from modules.ui_helpers import (
    is_desktop, open_with_system, register_cleanup, snack,
    btn, field, build_appbar, form_dialog, confirm_dialog,
)

_log = applog.get_logger("lyricraft")

ALIGN_MAP = {
    "Izquierda": ft.TextAlign.LEFT,
    "Centro": ft.TextAlign.CENTER,
    "Derecha": ft.TextAlign.RIGHT,
}
MOBILE_BREAKPOINT = 700


class MetronomeController:
    """Metrónomo visual: reloj perf_counter (sin deriva) y solo actualiza el LED."""

    def __init__(self, led_icon, bpm_input):
        self.led = led_icon
        self.bpm_input = bpm_input
        self.running = False
        self.thread = None

    def _bpm(self):
        try:
            bpm = float(str(self.bpm_input.value).replace(",", "."))
        except (ValueError, TypeError):
            bpm = 120.0
        return min(max(bpm, 20.0), 300.0)

    def start(self):
        if self.running:
            return
        self.running = True
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def stop(self):
        self.running = False
        self.led.color = ft.Colors.GREY_500
        try:
            self.led.update()
        except Exception:
            _log.debug("No se pudo refrescar el led del metrónomo", exc_info=True)

    def toggle(self):
        if self.running:
            self.stop()
            return False
        self.start()
        return True

    def _run(self):
        on = False
        next_t = time.perf_counter()
        while self.running:
            on = not on
            self.led.color = ft.Colors.RED_ACCENT if on else ft.Colors.AMBER_ACCENT
            try:
                self.led.update()
            except Exception:
                _log.debug("El led del metrónomo ya no está en pantalla", exc_info=True)
                self.running = False  # el control ya no está en pantalla
                break
            next_t += 60.0 / self._bpm()
            delay = next_t - time.perf_counter()
            if delay > 0:
                time.sleep(delay)
            else:
                next_t = time.perf_counter()


def build_lyricraft_view(page: ft.Page, file_picker: ft.FilePicker):
    theme = get_theme_colors("LyriCraft")
    data = ds.get_data()
    desktop = is_desktop(page)
    vintage = theme["mode"] == "Vintage"
    ready = {"v": False}
    dirty = {"v": False}

    ds.ensure_folder(ds.MUSIC_DIR)

    def refresh():
        if ready["v"]:
            page.update()

    if vintage:  # fondo claro: tonos más profundos para que se lean
        color_map = {"Blanco": "#1a1a1a", "Negro": "#000000", "Morado": "#6b21a8", "Amarillo/Naranja": "#c2410c",
                     "Verde": "#15803d", "Verde neón oscuro": "#047857", "Azul claro": "#0284c7", "Azul": "#1d4ed8"}
    elif theme["mode"] == "Clasico":
        color_map = {"Blanco": "#f4ecd8", "Negro": "#000000", "Morado": "#c084fc", "Amarillo/Naranja": "#f59e0b",
                     "Verde": "#4ade80", "Verde neón oscuro": "#00c853", "Azul claro": "#7dd3fc", "Azul": "#3b82f6"}
    else:
        color_map = {"Blanco": ft.Colors.WHITE, "Negro": "#94a3b8", "Morado": "#c084fc",
                     "Amarillo/Naranja": ft.Colors.AMBER_ACCENT,
                     "Verde": "#4ade80", "Verde neón oscuro": "#00c853", "Azul claro": "#7dd3fc", "Azul": "#3b82f6"}
    # Valores antiguos guardados en el JSON que ya no coinciden con ninguna opción
    LEGACY_COLORS = {"Naranja": "Amarillo/Naranja"}

    def norm_color(name):
        name = LEGACY_COLORS.get(name, name)
        return name if name in color_map else "Blanco"

    # Proyecto seleccionado desde el Hub (si existe)
    pid = ds.STATE.get("project_id")
    start_idx = next((i for i, p in enumerate(data["projects"]) if p.get("id") == pid), 0)
    current = {"proj_idx": start_idx, "sub_idx": None, "trk_idx": 0}

    # ------------------------------------------------------------ controles
    tree_view = ft.ListView(expand=True, spacing=4, padding=4)

    track_title_field = ft.TextField(
        hint_text="Título del tema...", text_size=14, text_style=ft.TextStyle(weight=ft.FontWeight.BOLD),
        width=190, border_color=theme["border_color"], focused_border_color=theme["accent"],
        color=theme["text_primary"], content_padding=8,
    )
    lyrics_field = ft.TextField(
        multiline=True, min_lines=8, hint_text="Escribe tus barras y estructura del tema aquí...",
        hint_style=ft.TextStyle(color=theme["text_secondary"]), border_color=theme["border_color"],
        focused_border_color=theme["accent"], text_size=16, color=theme["text_primary"],
        text_align=ft.TextAlign.LEFT, expand=True,
    )

    led_icon = ft.Icon(ft.Icons.CIRCLE, size=12, color=theme["ok"])
    led_label = ft.Text("Guardado", size=12, color=theme["text_secondary"])
    save_status = ft.Row([led_icon, led_label], spacing=5)

    font_slider = ft.Slider(min=12, max=48, divisions=36, value=16, label="{value}px", width=120,
                            active_color=theme["accent"])
    color_dropdown = ft.Dropdown(
        options=[ft.dropdown.Option(k) for k in color_map], value="Blanco", width=185, content_padding=5,
        bgcolor=theme["dropdown_bg"], color=theme["text_primary"], border_color=theme["border_color"])
    align_dropdown = ft.Dropdown(
        options=[ft.dropdown.Option(k) for k in ALIGN_MAP], value="Izquierda", width=120, content_padding=5,
        bgcolor=theme["dropdown_bg"], color=theme["text_primary"], border_color=theme["border_color"])

    beat_name_text = ft.Text("Sin beat cargado", size=12, color=theme["text_secondary"], italic=True,
                             max_lines=1, overflow=ft.TextOverflow.ELLIPSIS)

    # ------------------------------------------------------------ estado guardado
    def set_unsaved():
        dirty["v"] = True
        led_icon.color = theme["warn"]
        led_label.value = "Cambios pendientes..."
        save_status.update() if ready["v"] else None

    def set_saved():
        dirty["v"] = False
        led_icon.color = theme["ok"]
        led_label.value = "Guardado"
        save_status.update() if ready["v"] else None

    # ------------------------------------------------------------ acceso a datos
    def get_current_project():
        projects = data["projects"]
        return projects[current["proj_idx"]] if 0 <= current["proj_idx"] < len(projects) else None

    def get_track_list():
        proj = get_current_project()
        if not proj:
            return None
        s = current["sub_idx"]
        if s is None:
            return proj["tracks"]
        subs = proj["subfolders"]
        return subs[s]["tracks"] if 0 <= s < len(subs) else None

    def get_current_track():
        tracks = get_track_list()
        if tracks is not None and 0 <= current["trk_idx"] < len(tracks):
            return tracks[current["trk_idx"]]
        return None

    def get_current_paths():
        proj = get_current_project()
        proj_folder = os.path.join(ds.MUSIC_DIR, proj.get("folder") or ds.safe_name(proj.get("name"))) \
            if proj else ds.MUSIC_DIR
        ds.ensure_folder(proj_folder)
        trk = get_current_track()
        if trk:
            trk.setdefault("folder", ds.safe_name(trk.get("title")))  # estable aunque se renombre el tema
            track_folder = os.path.join(proj_folder, trk["folder"])
            ds.ensure_folder(track_folder)
        else:
            track_folder = proj_folder
        return proj_folder, track_folder

    # ------------------------------------------------------------ audio (reproductor GLOBAL)
    player = get_player(page)
    play_btn = btn(theme, "Play Beat", ft.Icons.PLAY_ARROW)

    def current_beat():
        trk = get_current_track()
        path = ds.resolve_path(trk.get("beat_path", "")) if trk else ""
        return trk, path

    def refresh_play_btn():
        _trk, path = current_beat()
        mine = bool(path) and player.current_path == path
        play_btn.text = ("Pausar" if player.playing else "Reanudar") if mine else "Play Beat"
        play_btn.icon = (ft.Icons.PAUSE if player.playing else ft.Icons.PLAY_ARROW)
        try:
            play_btn.update()
        except Exception:
            _log.debug("No se pudo refrescar el botón de play", exc_info=True)

    def stop_audio():
        # El reproductor es global: cambiar de tema NO corta la música; solo se refresca el botón
        refresh_play_btn()

    def toggle_play(e):
        trk, path = current_beat()
        if not path:
            snack(page, "Primero carga un archivo de beat válido.")
            return
        if not player.play({"path": path, "title": f"{trk.get('title', 'Tema')} · beat", "artist": "Desconocido"},
                           source="LyriCraft"):
            snack(page, "No se pudo reproducir el beat.")

    play_btn.on_click = toggle_play
    remove_player_listener = player.add_listener(refresh_play_btn)

    # ------------------------------------------------------------ metrónomo
    metro_led = ft.Icon(ft.Icons.CIRCLE, size=14, color=ft.Colors.GREY_500)
    metro_bpm_input = ft.TextField(value="120", width=64, text_size=12, keyboard_type=ft.KeyboardType.NUMBER,
                                   content_padding=5, color=theme["text_primary"], border_color=theme["border_color"])
    metronome = MetronomeController(metro_led, metro_bpm_input)

    def toggle_metronome(e):
        running = metronome.toggle()
        metro_btn.icon = ft.Icons.STOP if running else ft.Icons.AV_TIMER
        metro_btn.text = "Stop" if running else "Tempo"
        metro_btn.bgcolor = ft.Colors.RED_800 if running else theme["button_bg"]
        page.update()

    metro_btn = btn(theme, "Tempo", ft.Icons.AV_TIMER, toggle_metronome)
    metronome_widget = ft.Row([
        metro_led,
        ft.Text("BPM:", size=12, color=theme["text_secondary"], weight=ft.FontWeight.BOLD),
        metro_bpm_input, metro_btn,
    ], spacing=6)

    # ------------------------------------------------------------ guardado
    def save_current_track(e=None, silent=False):
        track = get_current_track()
        if not track:
            return
        track["title"] = track_title_field.value.strip() or "Tema Sin Título"
        track["lyrics"] = lyrics_field.value or ""
        track["font_size"] = int(font_slider.value)
        track["text_color"] = color_dropdown.value
        track["alignment"] = align_dropdown.value
        ds.save_data()
        dirty["v"] = False
        if not silent:
            set_saved()
            render_tree()
            refresh()

    def flush_pending():
        if dirty["v"]:
            save_current_track(silent=True)

    # ------------------------------------------------------------ editor
    def update_editor_fields():
        track = get_current_track()
        has = track is not None
        track_title_field.disabled = not has
        lyrics_field.disabled = not has
        if has:
            track_title_field.value = track.get("title", "")
            lyrics_field.value = track.get("lyrics", "")
            size = track.get("font_size", 16)
            lyrics_field.text_size = size
            tc = norm_color(track.get("text_color", "Blanco"))
            lyrics_field.color = color_map[tc]
            lyrics_field.text_align = ALIGN_MAP.get(track.get("alignment", "Izquierda"), ft.TextAlign.LEFT)
            font_slider.value = size
            color_dropdown.value = tc
            align_dropdown.value = track.get("alignment", "Izquierda")
            bp = track.get("beat_path", "")
            beat_name_text.value = os.path.basename(bp.replace("\\", "/")) if bp else "Sin beat cargado"
        else:
            track_title_field.value = ""
            lyrics_field.value = ""
            beat_name_text.value = "Sin beat cargado"
        set_saved()
        refresh_play_btn()
        refresh()

    def select_track(pi, si, ti):
        flush_pending()
        stop_audio()
        current.update(proj_idx=pi, sub_idx=si, trk_idx=ti)
        if sheet["ctl"] is not None:
            page.close(sheet["ctl"])
            sheet["ctl"] = None
        render_tree()
        update_editor_fields()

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

    def on_title_change(e):
        trk = get_current_track()
        if trk:
            trk["title"] = track_title_field.value
            set_unsaved()
            render_tree()

    def on_size_change(e):
        lyrics_field.text_size = font_slider.value
        lyrics_field.update()
        set_unsaved()

    def on_color_change(e):
        lyrics_field.color = color_map.get(color_dropdown.value, theme["text_primary"])
        lyrics_field.update()
        set_unsaved()

    def on_align_change(e):
        lyrics_field.text_align = ALIGN_MAP.get(align_dropdown.value, ft.TextAlign.LEFT)
        lyrics_field.update()
        set_unsaved()

    track_title_field.on_change = on_title_change
    lyrics_field.on_change = lambda e: set_unsaved()
    font_slider.on_change = on_size_change
    color_dropdown.on_change = on_color_change
    align_dropdown.on_change = on_align_change

    # ------------------------------------------------------------ beat / DAW
    pick = {"mode": "beat"}

    def on_file_picked(e: ft.FilePickerResultEvent):
        if not e.files:
            return
        src = e.files[0].path
        trk = get_current_track()
        if not src or not trk:
            snack(page, "No se pudo obtener la ruta del archivo en esta plataforma.")
            return
        try:
            if pick["mode"] == "daw":
                trk["daw_path"] = src.replace("\\", "/")
                msg = f"Proyecto DAW vinculado: {os.path.basename(src)}"
            else:
                _proj_folder, track_folder = get_current_paths()
                # Se copia a la carpeta del tema: en Android el selector devuelve una copia temporal
                trk["beat_path"] = ds.import_file(src, track_folder)
                msg = f"Beat vinculado: {os.path.basename(src)}"
            ds.save_data()
        except OSError as ex:
            snack(page, f"Error copiando el archivo: {ex}")
            return
        update_editor_fields()
        snack(page, msg)

    file_picker.on_result = on_file_picked

    def load_beat_click(e):
        if not get_current_track():
            snack(page, "Selecciona o crea un tema primero.")
            return
        pick["mode"] = "beat"
        file_picker.pick_files(dialog_title="Seleccionar Beat de Audio", file_type=ft.FilePickerFileType.AUDIO)

    def link_daw_click(e):
        if not get_current_track():
            snack(page, "Selecciona o crea un tema primero.")
            return
        pick["mode"] = "daw"
        file_picker.pick_files(dialog_title="Seleccionar proyecto de DAW", file_type=ft.FilePickerFileType.ANY)

    def open_beat_external(e):
        trk = get_current_track()
        path = ds.resolve_path(trk.get("beat_path", "")) if trk else ""
        if not path:
            snack(page, "Primero carga un archivo de beat válido.")
            return
        try:
            open_with_system(path)
        except OSError as ex:
            snack(page, f"Error abriendo el reproductor del sistema: {ex}")

    def open_in_daw_click(e):
        trk = get_current_track()
        daw = trk.get("daw_path", "") if trk else ""
        try:
            if daw and os.path.isfile(daw):
                open_with_system(daw)
            else:
                _pf, track_folder = get_current_paths()
                open_with_system(track_folder)
                if trk:
                    snack(page, "Sin proyecto de DAW vinculado: se abrió la carpeta del tema.")
        except OSError as ex:
            snack(page, f"Error abriendo el DAW/carpeta: {ex}")

    def export_txt(e):
        trk = get_current_track()
        if not trk:
            snack(page, "No hay ningún tema seleccionado.")
            return
        flush_pending()
        _pf, folder = get_current_paths()
        path = os.path.join(folder, ds.safe_name(trk.get("title")) + ".txt")
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(f"{trk.get('title', '')}\n\n{trk.get('lyrics', '')}\n")
        except OSError as ex:
            snack(page, f"Error exportando: {ex}")
            return
        if desktop:
            snack(page, f"Exportado en: {path}")
        else:
            page.set_clipboard(trk.get("lyrics", ""))
            snack(page, "Exportado a la carpeta del tema y letra copiada al portapapeles.")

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
            stop_audio()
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
                stop_audio()
                render_tree()
                update_editor_fields()
                snack(page, f"No se pudo mover: {ex}")
                return False
            ds.save_data()
            stop_audio()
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
            stop_audio()
            render_tree()
            update_editor_fields()

        confirm_dialog(page, theme, "Eliminar tema",
                       f"¿Eliminar «{trk.get('title')}» del proyecto? Los archivos del disco no se borran.",
                       do_delete)

    # ------------------------------------------------------------ layout
    sheet = {"ctl": None}
    layout = {"mobile": False}

    def is_mobile():
        return (page.width or 1000) < MOBILE_BREAKPOINT

    small = dict(height=36)
    hier_buttons = ft.Row([
        btn(theme, "+ Álbum", ft.Icons.CREATE_NEW_FOLDER, add_album, **small),
        btn(theme, "+ Carpeta", ft.Icons.FOLDER, add_folder, **small),
        btn(theme, "+ Tema", ft.Icons.NOTE_ADD, add_track, **small),
        btn(theme, "Renombrar", ft.Icons.EDIT, rename_item, bgcolor=theme["neutral_btn"], **small),
        btn(theme, "Mover", ft.Icons.DRIVE_FILE_MOVE, move_item, bgcolor=theme["neutral_btn"], **small),
        btn(theme, "Eliminar tema", ft.Icons.DELETE, delete_track, bgcolor=theme["danger"], **small),
    ], wrap=True, spacing=6, run_spacing=6)

    sidebar = ft.Container(
        content=ft.Column([hier_buttons, ft.Divider(height=8, color=theme["border_color"]), tree_view],
                          expand=True),
        width=260, bgcolor=theme["surface_bg"], padding=10, border_radius=8,
        border=ft.border.all(1.5, theme["border_color"]),
    )

    def open_tree_sheet(e=None):
        sidebar.height = int((page.height or 700) * 0.7)
        bs = ft.BottomSheet(
            content=ft.Container(sidebar, padding=10, bgcolor=theme["bg_main"]),
            bgcolor=theme["bg_main"], on_dismiss=lambda _: sheet.update(ctl=None),
        )
        sheet["ctl"] = bs
        page.open(bs)

    mobile_nav = ft.Row([
        btn(theme, "Álbumes y temas", ft.Icons.LIBRARY_MUSIC, open_tree_sheet, **small),
    ], visible=False)

    top_toolbar = ft.Row([
        ft.Row([
            btn(theme, "Cargar Beat", ft.Icons.FOLDER_OPEN, load_beat_click),
            ft.Container(beat_name_text, width=150),
            play_btn,
            ft.IconButton(ft.Icons.OPEN_IN_NEW, icon_color=theme["accent"], tooltip="Abrir con reproductor del sistema",
                          on_click=open_beat_external, visible=desktop),
            btn(theme, "Abrir en DAW", ft.Icons.LAUNCH, open_in_daw_click,
                bgcolor="#6b21a8" if vintage else ft.Colors.PURPLE_800, visible=desktop),
            ft.IconButton(ft.Icons.LINK, icon_color=theme["accent"], tooltip="Vincular proyecto de DAW",
                          on_click=link_daw_click, visible=desktop),
        ], spacing=8, wrap=True, run_spacing=6),
        metronome_widget,
    ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN, wrap=True)

    format_toolbar = ft.Row([
        ft.Text("Tema:", size=12, color=theme["text_secondary"], weight=ft.FontWeight.BOLD),
        track_title_field,
        ft.Text("Tamaño:", size=12, color=theme["text_secondary"]), font_slider,
        ft.Text("Color:", size=12, color=theme["text_secondary"]), color_dropdown,
        ft.Text("Alineación:", size=12, color=theme["text_secondary"]), align_dropdown,
    ], spacing=8, wrap=True, run_spacing=6)

    editor_area = ft.Container(
        content=ft.Column([
            mobile_nav,
            top_toolbar,
            format_toolbar,
            ft.Divider(height=5, color=theme["border_color"]),
            lyrics_field,
            ft.Row([
                save_status,
                ft.Row([
                    btn(theme, "Exportar TXT", ft.Icons.DOWNLOAD, export_txt, bgcolor=theme["neutral_btn"]),
                    btn(theme, "Guardar Tema", ft.Icons.SAVE, save_current_track),
                ], spacing=10, wrap=True),
            ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN, wrap=True),
        ], expand=True),
        expand=True, padding=10, bgcolor=theme["surface_bg"], border_radius=8,
        border=ft.border.all(1.5, theme["border_color"]),
    )

    body = ft.Container(expand=True, padding=10, bgcolor=ft.Colors.with_opacity(0.04, theme["tint"]))

    def apply_layout():
        mobile = is_mobile()
        layout["mobile"] = mobile
        mobile_nav.visible = mobile
        if mobile:
            sidebar.width = None
            body.content = editor_area
        else:
            sidebar.width = 260
            sidebar.height = None
            if sheet["ctl"] is not None:
                page.close(sheet["ctl"])
                sheet["ctl"] = None
            body.content = ft.Row([sidebar, editor_area], expand=True, vertical_alignment=ft.CrossAxisAlignment.STRETCH)

    def on_resized(e):
        if is_mobile() != layout["mobile"]:
            apply_layout()
            page.update()

    page.on_resized = on_resized

    # ------------------------------------------------------------ limpieza al salir de la vista
    def cleanup():
        metronome.running = False
        remove_player_listener()
        try:
            flush_pending()
        except Exception:
            _log.warning("No se pudo guardar la letra pendiente al salir de la vista", exc_info=True)

    register_cleanup(page, cleanup)

    # ------------------------------------------------------------ arranque
    apply_layout()
    render_tree()
    update_editor_fields()
    ready["v"] = True

    return ft.View(
        route="/lyricraft",
        bgcolor=theme["bg_main"],
        padding=0,
        appbar=build_appbar(page, theme, "ArtistOS - LyriCraft"),
        controls=[body],
    )
