"""Pestaña LyriCraft de ControlRoom: selector de tema, barras de beat/DAW/metrónomo y de mezcla, y editor.

Trabaja sobre el tema seleccionado en ControlRoomState (modules/controlroom.py); el árbol y
los diálogos de álbum/carpeta/tema están en la pestaña Producer (modules/producer.py).
El selector es una lista lateral en pantallas anchas y un desplegable arriba en el móvil.
"""
import os
import time
import threading
import flet as ft
from modules import data_store as ds
from modules import applog
from modules import beat_use
from modules import i18n
from modules import metronome_sound
from modules import shell
from modules.player import get_player
from modules.ui_helpers import content_width, is_desktop, open_with_system, register_cleanup, snack, btn

_log = applog.get_logger("lyricraft")

ALIGN_MAP = {
    "Izquierda": ft.TextAlign.LEFT,
    "Centro": ft.TextAlign.CENTER,
    "Derecha": ft.TextAlign.RIGHT,
}
MOBILE_BREAKPOINT = 700  # por debajo: desplegable arriba en lugar de lista lateral y herramientas plegadas
METRO_SOUND_KEY = "metronome_sound"  # en ds.STATE: el metrónomo suena (por defecto) o solo se ve
TOOLS_STATE_KEY = "lyricraft_tools_open"  # en ds.STATE: el usuario abrió o plegó las herramientas


def track_choices(projects):
    """Todos los temas en el orden del árbol de Producer: [(clave, título, ruta)].

    clave = "álbum:carpeta:tema" con índices, y "-" como carpeta para la raíz del álbum.
    ruta = «Álbum» o «Álbum › Carpeta».
    """
    out = []
    for pi, proj in enumerate(projects):
        name = proj.get("name", "Álbum")
        for ti, trk in enumerate(proj.get("tracks", [])):
            out.append((f"{pi}:-:{ti}", trk.get("title", "Tema"), name))
        for si, sub in enumerate(proj.get("subfolders", [])):
            path = f"{name} › {sub.get('name', 'Carpeta')}"
            for ti, trk in enumerate(sub.get("tracks", [])):
                out.append((f"{pi}:{si}:{ti}", trk.get("title", "Tema"), path))
    return out


def choice_key(proj_idx, sub_idx, trk_idx):
    return f"{proj_idx}:{'-' if sub_idx is None else sub_idx}:{trk_idx}"


def parse_choice(key):
    """Inverso de choice_key: (álbum, carpeta o None, tema)."""
    pi, si, ti = key.split(":")
    return int(pi), None if si == "-" else int(si), int(ti)


class MetronomeController:
    """Metrónomo: el sonido lo lleva el audio (metronome_sound) y un hilo con reloj perf_counter mueve el LED."""

    def __init__(self, led_icon, bpm_input, sound, sound_on=True):
        self.led = led_icon
        self.bpm_input = bpm_input
        self.sound = sound
        self.sound_on = sound_on
        self.running = False
        self._stop = None  # threading.Event del hilo en marcha: cada arranque tiene el suyo
        self._lock = threading.RLock()  # el sonido se cambia desde el hilo y desde los botones

    def _typed_bpm(self):
        """El tempo escrito, o None si no es válido (o está a medio escribir: «1» de «140»)."""
        try:
            bpm = float(str(self.bpm_input.value).replace(",", "."))
        except (ValueError, TypeError):
            return None
        return bpm if 20.0 <= bpm <= 300.0 else None

    def start(self):
        with self._lock:
            if self.running:
                return
            self.running = True
            self._stop = threading.Event()
            threading.Thread(target=self._run, args=(self._stop,), daemon=True).start()

    def stop(self):
        with self._lock:
            self.running = False
            if self._stop is not None:
                self._stop.set()
            self.sound.stop()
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

    def set_sound(self, on):
        """Con sonido o solo la luz. En marcha, empieza de nuevo para que la luz y el sonido vayan a la vez."""
        with self._lock:
            self.sound_on = on
            if self.running:
                self.stop()
                self.start()

    def _play(self, bpm, stop):
        with self._lock:
            if self.sound_on and not stop.is_set():
                self.sound.start(bpm)

    def _run(self, stop):
        on = False
        bpm = self._typed_bpm() or 120.0
        self._play(bpm, stop)
        next_t = time.perf_counter()
        while not stop.is_set():
            typed = self._typed_bpm()
            if typed and typed != bpm:
                bpm = typed
                self._play(bpm, stop)
                next_t = time.perf_counter()
            on = not on
            self.led.color = ft.Colors.RED_ACCENT if on else ft.Colors.AMBER_ACCENT
            try:
                self.led.update()
            except Exception:
                _log.debug("El led del metrónomo ya no está en pantalla", exc_info=True)
                with self._lock:
                    if self._stop is stop:  # el control ya no está en pantalla
                        self.stop()
                break
            next_t += 60.0 / bpm
            delay = next_t - time.perf_counter()
            if delay > 0:
                stop.wait(delay)
            else:
                next_t = time.perf_counter()


def build_lyricraft_tab(page: ft.Page, file_picker: ft.FilePicker, theme, state):
    """Devuelve el contenido de la pestaña. `state` es el ControlRoomState compartido."""
    desktop = is_desktop(page)
    vintage = theme["light"]
    ready = {"v": False}
    dirty = {"v": False}

    def refresh():
        if ready["v"]:
            page.update()

    if vintage:  # fondo claro: tonos más profundos para que se lean
        color_map = {"Blanco": "#1a1a1a", "Negro": "#000000", "Morado": "#6b21a8", "Amarillo/Naranja": "#c2410c",
                     "Verde": "#15803d", "Verde neón oscuro": "#047857", "Azul claro": "#0284c7", "Azul": "#1d4ed8"}
    else:
        color_map = {"Blanco": ft.Colors.WHITE, "Negro": "#94a3b8", "Morado": "#c084fc",
                     "Amarillo/Naranja": ft.Colors.AMBER_ACCENT,
                     "Verde": "#4ade80", "Verde neón oscuro": "#00c853", "Azul claro": "#7dd3fc", "Azul": "#3b82f6"}
    # Valores antiguos guardados en el JSON que ya no coinciden con ninguna opción
    LEGACY_COLORS = {"Naranja": "Amarillo/Naranja"}

    def norm_color(name):
        name = LEGACY_COLORS.get(name, name)
        return name if name in color_map else "Blanco"

    # ------------------------------------------------------------ controles
    track_title_field = ft.TextField(
        label="Título", label_style=ft.TextStyle(color=theme["text_secondary"], size=14), text_size=14, text_style=ft.TextStyle(weight=ft.FontWeight.BOLD),
        width=200, height=44, border_radius=4, border_color=theme["border_color"], focused_border_color=theme["accent"],
        color=theme["text_primary"], content_padding=8,
    )
    lyrics_field = ft.TextField(
        multiline=True, min_lines=8, hint_text="Escribe tus barras y estructura del tema aquí...",
        hint_style=ft.TextStyle(color=theme["text_secondary"]), border_color=theme["border_color"], border_radius=4,
        focused_border_color=theme["accent"], text_size=16, color=theme["text_primary"],
        text_align=ft.TextAlign.LEFT, expand=True,
    )

    led_icon = ft.Icon(ft.Icons.CIRCLE, size=12, color=theme["ok"])
    led_label = ft.Text("Guardado", size=13, color=theme["text_secondary"])
    save_status = ft.Row([led_icon, led_label], spacing=6, expand=True)

    font_slider = ft.Slider(min=12, max=48, divisions=36, value=16, label="{value}px", width=120,
                            active_color=theme["accent"])
    color_dropdown = ft.Dropdown(
        options=[ft.dropdown.Option(k) for k in color_map], value="Blanco", width=170, height=44, text_size=14, content_padding=8,
        label="Color", label_style=ft.TextStyle(color=theme["text_secondary"], size=14), border_radius=4,
        bgcolor=theme["dropdown_bg"], color=theme["text_primary"], border_color=theme["border_color"])
    align_dropdown = ft.Dropdown(
        options=[ft.dropdown.Option(k) for k in ALIGN_MAP], value="Izquierda", width=130, height=44, text_size=14, content_padding=8,
        label="Alineación", label_style=ft.TextStyle(color=theme["text_secondary"], size=14), border_radius=4,
        bgcolor=theme["dropdown_bg"], color=theme["text_primary"], border_color=theme["border_color"])

    beat_name_text = ft.Text("Sin beat cargado", size=14, color=theme["text_primary"],
                             max_lines=1, overflow=ft.TextOverflow.ELLIPSIS)
    mix_name_text = ft.Text(i18n.t("lyricraft.mix_none"), size=14, color=theme["text_primary"],
                            max_lines=1, overflow=ft.TextOverflow.ELLIPSIS)

    # ------------------------------------------------------------ estado guardado
    def set_unsaved():
        dirty["v"] = True
        led_icon.color = theme["warn"]
        led_label.value = "Sin guardar"
        save_status.update() if ready["v"] else None

    def set_saved():
        dirty["v"] = False
        led_icon.color = theme["ok"]
        led_label.value = "Guardado"
        save_status.update() if ready["v"] else None

    # ------------------------------------------------------------ acceso a datos (compartido)
    get_current_track = state.track
    get_current_paths = state.paths

    # ------------------------------------------------------------ audio (reproductor GLOBAL)
    player = get_player(page)
    play_btn = btn(theme, "Play Beat", ft.Icons.PLAY_ARROW, bgcolor=theme["neutral_btn"], height=36)
    mix_play_btn = btn(theme, i18n.t("lyricraft.mix_play"), ft.Icons.PLAY_ARROW, bgcolor=theme["neutral_btn"], height=36)

    def current_beat():
        trk = get_current_track()
        path = ds.resolve_path(trk.get("beat_path", "")) if trk else ""
        return trk, path

    def current_mix():
        """(tema, ruta de su mezcla). Sin buscar por nombre: otro tema puede tener también un «mezcla.wav»."""
        trk = get_current_track()
        path = ds.resolve_path(trk.get("mix_path", ""), by_name=False) if trk else ""
        return trk, path

    def refresh_play_btn():
        for button, path, idle in ((play_btn, current_beat()[1], "Play Beat"),
                                   (mix_play_btn, current_mix()[1], i18n.t("lyricraft.mix_play"))):
            mine = bool(path) and player.current_path == path
            button.text = ("Pausar" if player.playing else "Reanudar") if mine else idle
            button.icon = ft.Icons.PAUSE if mine and player.playing else ft.Icons.PLAY_ARROW
            try:
                button.update()
            except Exception:
                _log.debug("No se pudo refrescar el botón de play", exc_info=True)

    def toggle_play(e):
        trk, path = current_beat()
        if not path:
            snack(page, "Primero carga un archivo de beat válido.")
            return
        if not player.play({"path": path, "title": f"{trk.get('title', 'Tema')} · beat", "artist": ""},
                           source="LyriCraft"):
            snack(page, "No se pudo reproducir el beat.")

    def mix_problem(trk):
        """Qué decir cuando no hay mezcla que reproducir: no se ha cargado, o su archivo no está aquí."""
        return i18n.t("lyricraft.mix_missing") if trk and trk.get("mix_path") else i18n.t("lyricraft.mix_first")

    def toggle_play_mix(e):
        trk, path = current_mix()
        if not path:
            snack(page, mix_problem(trk))
            return
        title = i18n.t("lyricraft.mix_player_title", title=trk.get("title", "Tema"))
        if not player.play({"path": path, "title": title, "artist": ""}, source="LyriCraft"):
            snack(page, i18n.t("lyricraft.mix_play_failed"))

    play_btn.on_click = toggle_play
    mix_play_btn.on_click = toggle_play_mix
    remove_player_listener = player.add_listener(refresh_play_btn)

    # ------------------------------------------------------------ metrónomo
    metro_led = ft.Icon(ft.Icons.CIRCLE, size=14, color=ft.Colors.GREY_500)
    metro_bpm_input = ft.TextField(value="120", width=64, height=36, text_size=14, border_radius=4, keyboard_type=ft.KeyboardType.NUMBER,
                                   content_padding=5, color=theme["text_primary"], border_color=theme["border_color"])
    metronome = MetronomeController(metro_led, metro_bpm_input, metronome_sound.MetronomeSound(page),
                                    ds.STATE.get(METRO_SOUND_KEY, True))

    def toggle_metronome(e):
        running = metronome.toggle()
        metro_btn.icon = ft.Icons.STOP if running else ft.Icons.AV_TIMER
        metro_btn.text = "Stop" if running else "Tempo"
        metro_btn.bgcolor = ft.Colors.with_opacity(0.25, theme["danger"]) if running else theme["neutral_btn"]
        page.update()

    metro_btn = btn(theme, "Tempo", ft.Icons.AV_TIMER, toggle_metronome, bgcolor=theme["neutral_btn"], height=36)
    metro_sound_btn = ft.IconButton(icon_color=theme["accent"])

    def paint_metro_sound():
        on = metronome.sound_on
        metro_sound_btn.icon = ft.Icons.VOLUME_UP if on else ft.Icons.VOLUME_OFF
        metro_sound_btn.tooltip = i18n.t("lyricraft.metro_mute") if on else i18n.t("lyricraft.metro_unmute")

    def toggle_metro_sound(e):
        ds.STATE[METRO_SOUND_KEY] = not metronome.sound_on  # se recuerda en la sesión (memoria, no JSON)
        metronome.set_sound(ds.STATE[METRO_SOUND_KEY])
        paint_metro_sound()
        page.update()

    metro_sound_btn.on_click = toggle_metro_sound
    paint_metro_sound()
    metronome_widget = ft.Row([
        metro_led,
        ft.Text("BPM", size=14, color=theme["text_secondary"]),
        metro_bpm_input, metro_btn, metro_sound_btn,
    ], spacing=8, tight=True)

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
            state.tree_changed()
            refresh()

    def flush_pending():
        if dirty["v"]:
            save_current_track(silent=True)
            set_saved()

    state.flush_pending = flush_pending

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
            mp = track.get("mix_path", "")
            mix_name_text.value = os.path.basename(mp.replace("\\", "/")) if mp else i18n.t("lyricraft.mix_none")
        else:
            track_title_field.value = ""
            lyrics_field.value = ""
            beat_name_text.value = "Sin beat cargado"
            mix_name_text.value = i18n.t("lyricraft.mix_none")
        set_saved()
        refresh_play_btn()
        refresh()

    state.on_selection(update_editor_fields)

    def on_title_change(e):
        trk = get_current_track()
        if trk:
            trk["title"] = track_title_field.value
            set_unsaved()
            state.tree_changed()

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

    # ------------------------------------------------------------ beat / mezcla / DAW
    pick = {"mode": "beat"}

    def on_file_picked(e: ft.FilePickerResultEvent):
        if not e.files:
            return
        src = e.files[0].path
        trk = get_current_track()
        if not src or not trk:
            snack(page, "No se pudo obtener la ruta del archivo en esta plataforma.")
            return
        flush_pending()  # update_editor_fields recarga la letra guardada: sin esto se perdía lo escrito sin guardar
        try:
            if pick["mode"] == "daw":
                trk["daw_path"] = src.replace("\\", "/")
                msg = f"Proyecto DAW vinculado: {os.path.basename(src)}"
            elif pick["mode"] == "mix":
                _proj_folder, track_folder = get_current_paths()
                # Exportada desde el DAW a la carpeta del tema: se usa tal cual. Si no, se copia sin pisar nada:
                # la mezcla puede llamarse igual que el beat o que la mezcla anterior (ADR 0026)
                trk["mix_path"] = ds.to_stored_path(
                    src if ds.is_inside(src, track_folder) else beat_use.copy_into(src, track_folder))
                msg = i18n.t("lyricraft.mix_loaded", name=os.path.basename(src))
            else:
                _proj_folder, track_folder = get_current_paths()
                # Se copia a la carpeta del tema: en Android el selector devuelve una copia temporal
                trk["beat_path"] = ds.import_file(src, track_folder)
                trk["beat_origin"] = ""  # cargado a mano: ya no sale de una ficha de la biblioteca (ADR 0016)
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

    def load_mix_click(e):
        if not get_current_track():
            snack(page, "Selecciona o crea un tema primero.")
            return
        pick["mode"] = "mix"
        file_picker.pick_files(dialog_title=i18n.t("lyricraft.mix_pick_title"), file_type=ft.FilePickerFileType.AUDIO)

    def link_daw_click(e):
        if not get_current_track():
            snack(page, "Selecciona o crea un tema primero.")
            return
        pick["mode"] = "daw"
        file_picker.pick_files(dialog_title="Seleccionar proyecto de DAW", file_type=ft.FilePickerFileType.ANY)

    def open_external(path, problem):
        if not path:
            snack(page, problem)
            return
        try:
            open_with_system(path)
        except OSError as ex:
            snack(page, f"Error abriendo el reproductor del sistema: {ex}")

    def open_beat_external(e):
        open_external(current_beat()[1], "Primero carga un archivo de beat válido.")

    def open_mix_external(e):
        trk, path = current_mix()
        open_external(path, mix_problem(trk))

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

    # ------------------------------------------------------------ selector de tema
    # Dos vistas del mismo dato: lista lateral (ancho) y desplegable (móvil). No se mueven
    # controles entre contenedores: solo se cambia cuál es visible.
    sel_bg = ft.Colors.with_opacity(0.15, theme["accent"])
    side_list = ft.ListView(expand=True, spacing=2, padding=4)
    track_dd = ft.Dropdown(
        hint_text="Elige un tema", content_padding=10, height=48, text_size=14, border_radius=4, bgcolor=theme["dropdown_bg"],
        color=theme["text_primary"], border_color=theme["border_color"], visible=False)

    def selected_key():
        if get_current_track() is None:
            return None
        cur = state.current
        return choice_key(cur["proj_idx"], cur["sub_idx"], cur["trk_idx"])

    def choose(key):
        if key and key != selected_key():
            state.select(*parse_choice(key))

    def side_tile(key, title, path, sel):
        return ft.Container(
            content=ft.ListTile(
                dense=True, selected_tile_color=sel_bg,
                title=ft.Text(title, size=14, color=theme["text_primary"], max_lines=1,
                              overflow=ft.TextOverflow.ELLIPSIS,
                              weight=ft.FontWeight.BOLD if sel else ft.FontWeight.NORMAL),
                subtitle=ft.Text(path, size=12, color=theme["text_secondary"], max_lines=1,
                                 overflow=ft.TextOverflow.ELLIPSIS),
                selected=sel,
                on_click=lambda e: choose(key),
            ),
            border_radius=4,
        )

    def render_choices():
        choices = track_choices(state.data["projects"])
        current_key = selected_key()
        side_list.controls = [side_tile(k, t, p, k == current_key) for k, t, p in choices]
        if not choices:
            side_list.controls = [ft.Text("Sin temas: créalos en la pestaña Producer.", size=14,
                                          color=theme["text_secondary"])]
        track_dd.options = [ft.dropdown.Option(key=k, text=f"{p} › {t}") for k, t, p in choices]
        track_dd.value = current_key
        track_dd.disabled = not choices
        track_dd.hint_text = "Elige un tema" if choices else "Sin temas: créalos en Producer"
        if ready["v"]:
            for c in (side_list, track_dd):
                try:
                    c.update()
                except Exception:
                    _log.debug("No se pudo refrescar el selector de temas", exc_info=True)

    track_dd.on_change = lambda e: choose(e.control.value)
    state.on_tree(render_choices)
    state.on_selection(render_choices)

    side_panel = ft.Container(
        content=ft.Column([
            ft.Text("Temas", size=14, weight=ft.FontWeight.BOLD, color=theme["text_primary"]),
            ft.Divider(height=8, color=theme["border_color"]),
            side_list,
        ], expand=True),
        width=230, bgcolor=theme["card_bg"], padding=10, border_radius=4,
        border=ft.border.all(1, theme["border_color"]),
    )

    # ------------------------------------------------------------ layout
    def audio_card(icon, title, name, load_tip, on_load, play, on_open):
        """Una tarjeta con el audio del tema (beat o mezcla): cuál es, reproducirlo y cambiarlo."""
        return ft.Container(ft.Row([
            ft.Icon(icon, size=20, color=theme["accent"]),
            ft.Column([ft.Text(title, size=12, color=theme["text_secondary"]), name], spacing=0, expand=True),
            play,
            ft.IconButton(ft.Icons.FOLDER_OPEN, icon_size=20, width=36, height=36, icon_color=theme["text_secondary"],
                          tooltip=load_tip, on_click=on_load),
            ft.IconButton(ft.Icons.OPEN_IN_NEW, icon_size=20, width=36, height=36, icon_color=theme["text_secondary"],
                          tooltip="Abrir con reproductor del sistema", on_click=on_open, visible=desktop),
        ], spacing=8), padding=ft.padding.symmetric(horizontal=10, vertical=6), bgcolor=theme["card_bg"], border_radius=4,
            border=ft.border.all(1, theme["border_color"]), col={"xs": 12, "lg": 6})

    audio_cards = ft.ResponsiveRow([
        audio_card(ft.Icons.MUSIC_NOTE, "Beat", beat_name_text, "Cargar beat", load_beat_click, play_btn,
                   open_beat_external),
        audio_card(ft.Icons.MIC, i18n.t("lyricraft.mix_label"), mix_name_text, i18n.t("lyricraft.mix_load"),
                   load_mix_click, mix_play_btn, open_mix_external),
    ], spacing=8, run_spacing=8)

    tempo_toolbar = ft.Row([
        metronome_widget,
        btn(theme, "Abrir en DAW", ft.Icons.LAUNCH, open_in_daw_click, bgcolor=theme["neutral_btn"], height=36,
            visible=desktop),
        ft.IconButton(ft.Icons.LINK, icon_color=theme["text_secondary"], tooltip="Vincular proyecto de DAW",
                      on_click=link_daw_click, visible=desktop),
    ], spacing=16, wrap=True, run_spacing=6)

    format_toolbar = ft.Row([
        track_title_field, color_dropdown, align_dropdown,
        ft.Row([ft.Text("Tamaño", size=14, color=theme["text_secondary"]), font_slider], spacing=0, tight=True),
    ], spacing=10, wrap=True, run_spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER)

    # Las barras van en un panel plegable: en el móvil, abiertas, dejaban sin sitio a la letra
    # (sobre todo con el reproductor o el teclado en pantalla). Se oculta con `visible`, sin mover controles.
    tools_box = ft.Column([audio_cards, tempo_toolbar, format_toolbar], spacing=8)

    focus = {"on": False}  # modo «Solo letra»: solo el campo de letra, para escribir con el teclado abierto

    def set_tools(open_):
        tools_box.visible = open_ and not focus["on"]
        tools_btn.icon = ft.Icons.EXPAND_MORE if open_ else ft.Icons.CHEVRON_RIGHT
        tools_btn.tooltip = "Ocultar herramientas" if open_ else "Mostrar beat, mezcla, metrónomo y formato"

    def toggle_tools(e=None):
        ds.STATE[TOOLS_STATE_KEY] = not tools_box.visible  # se recuerda en la sesión (memoria, no JSON)
        set_tools(ds.STATE[TOOLS_STATE_KEY])
        refresh()

    tools_btn = ft.TextButton("Herramientas", icon=ft.Icons.CHEVRON_RIGHT, icon_color=theme["accent"],
                              on_click=toggle_tools, style=ft.ButtonStyle(color=theme["text_secondary"]))

    # «Solo letra»: oculta todo menos el campo (selector, herramientas, fila de guardar y reproductor).
    # En ese modo queda una fila fina con guardar y salir. Todo con `visible`, sin mover controles.
    solo_save = ft.IconButton(ft.Icons.SAVE, icon_color=theme["accent"], tooltip="Guardar tema",
                              on_click=save_current_track, visible=False)
    solo_btn = ft.TextButton("Solo letra", icon=ft.Icons.FULLSCREEN, icon_color=theme["accent"],
                             tooltip="Ocultar todo menos la letra (útil con el teclado abierto)",
                             style=ft.ButtonStyle(color=theme["text_secondary"]))
    tools_row = ft.Row([tools_btn, ft.Row([solo_save, solo_btn], spacing=0)],
                       alignment=ft.MainAxisAlignment.SPACE_BETWEEN)
    editor_divider = ft.Divider(height=5, color=theme["border_color"])
    bottom_row = ft.Row([
        save_status,
        ft.Row([
            btn(theme, "Exportar", ft.Icons.DOWNLOAD, export_txt, bgcolor=theme["neutral_btn"]),
            btn(theme, "Guardar", ft.Icons.SAVE, save_current_track),
        ], spacing=8, tight=True),
    ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN)

    editor_area = ft.Container(
        content=ft.Column([
            track_dd,
            tools_row,
            tools_box,
            editor_divider,
            lyrics_field,
            bottom_row,
        ], expand=True),
        expand=True,
    )

    body = ft.Row([side_panel, editor_area], expand=True, vertical_alignment=ft.CrossAxisAlignment.STRETCH)
    layout = {"mobile": None}

    def is_mobile():
        return (content_width(page) or 1000) < MOBILE_BREAKPOINT

    def apply_layout():
        mobile = is_mobile()
        layout["mobile"] = mobile
        side_panel.visible = not mobile and not focus["on"]
        track_dd.visible = mobile and not focus["on"]
        # En el móvil, abiertas, no caben enteras: se desplazan dentro de su mitad y dejan sitio a la letra
        tools_box.expand = tools_box.expand_loose = mobile
        tools_box.scroll = ft.ScrollMode.AUTO if mobile else None
        # Si el usuario no ha elegido en esta sesión: plegado en el móvil, abierto en PC
        set_tools(ds.STATE.get(TOOLS_STATE_KEY, not mobile))

    def set_focus(on):
        """Entra o sale de «Solo letra». También oculta o muestra la navegación y el reproductor (el audio sigue)."""
        focus["on"] = on
        apply_layout()
        tools_btn.visible = editor_divider.visible = bottom_row.visible = not on
        solo_save.visible = on
        solo_btn.text = "Salir" if on else "Solo letra"
        solo_btn.icon = ft.Icons.FULLSCREEN_EXIT if on else ft.Icons.FULLSCREEN
        player.set_bar_visible(not on)
        shell.set_nav_visible(page, not on)
        refresh()

    solo_btn.on_click = lambda e=None: set_focus(not focus["on"])
    state.exit_focus = lambda: set_focus(False) if focus["on"] else None  # al cambiar de pestaña

    def on_resized(e):
        if is_mobile() != layout["mobile"]:
            apply_layout()
            page.update()

    # main.run_cleanups lo anula al cambiar de ruta, y Player.decorate_view se encadena después
    page.on_resized = on_resized

    # ------------------------------------------------------------ limpieza al salir de la vista
    def cleanup():
        metronome.stop()
        remove_player_listener()
        try:
            flush_pending()
        except Exception:
            _log.warning("No se pudo guardar la letra pendiente al salir de la vista", exc_info=True)

    register_cleanup(page, cleanup)

    # ------------------------------------------------------------ arranque
    apply_layout()
    render_choices()
    update_editor_fields()
    ready["v"] = True
    return body
