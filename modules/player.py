"""
Reproductor global de ArtistOS.

Una única instancia por sesión (page.data["player"]). El audio (ft.Audio) vive en page.overlay, que
NO se recrea al cambiar de módulo, así que la música sigue sonando al navegar. Cada vista que construye
main.py recibe una barra de reproducción (decorate_view) enlazada a este mismo estado.

Uso desde un módulo:
    player = get_player(page)
    player.play({"path": ..., "title": ..., "artist": ...}, queue=[...], source="Biblioteca", index=3)
    remove = player.add_listener(callback)      # avisos de cambio; llamar a remove() al salir de la vista
"""
import os
import threading
import time
import flet as ft
from modules import data_store as ds
from modules import applog

_log = applog.get_logger("player")

REPEAT_MODES = ("off", "queue", "one")
NARROW_PX = 600  # por debajo de este ancho el volumen/repetición pasan a una segunda fila
_REPEAT_INFO = {
    "off": ("REPEAT", "Repetición: desactivada (clic: repetir cola)"),
    "queue": ("REPEAT_ON", "Repetición: toda la cola (clic: repetir un tema)"),
    "one": ("REPEAT_ONE_ON", "Repetición: un tema (clic: desactivar)"),
}


def _fmt(ms):
    s = int((ms or 0) / 1000)
    return f"{s // 60}:{s % 60:02d}"


def _upd(*controls):
    for c in controls:
        try:
            c.update()
        except Exception:
            _log.debug("No se pudo refrescar un control", exc_info=True)


def _clamp01(v, default=1.0):
    try:
        return min(1.0, max(0.0, float(v)))
    except (TypeError, ValueError):
        return default


def get_player(page):
    player = page.data.get("player")
    if player is None:
        player = Player(page)
        page.data["player"] = player
    return player


class Player:
    # Tiempo mínimo entre crear un ft.Audio y quitarlo. Al pasar temas muy deprisa, flet.exe se cerró dos veces
    # en audioplayers_windows_plugin.dll (0xc0000005, 2026-12-04); se sospecha de quitar un audio que aún
    # arrancaba. Dentro de ese margen solo se apunta el tema y, al acabar, suena el último pedido.
    MIN_GAP = 0.5

    def __init__(self, page):
        self.page = page
        self.ctl = None            # ft.Audio activo (en page.overlay)
        self.track = None          # dict del tema actual: path, title, artist
        self.queue = []
        self.index = -1
        self.source = ""
        self.playing = False
        self.duration_ms = 0
        self.position_ms = 0
        self.dragging = False
        self.listeners = []
        self.ui = None             # controles de la barra de la vista actual
        self.bar_hidden = False    # la vista actual pidió ocultar la barra (set_bar_visible)
        prefs = self._prefs()      # volumen y repetición persistentes (clave "player" del JSON)
        self.volume = _clamp01(prefs.get("volume"), 1.0)
        self.last_volume = _clamp01(prefs.get("last_volume"), 1.0) or 1.0
        if self.volume > 0:
            self.last_volume = self.volume
        self.repeat = prefs.get("repeat") if prefs.get("repeat") in REPEAT_MODES else "off"
        self._t0 = 0.0             # instante en que arrancó el audio actual
        self._quick = 0            # fines de tema seguidos sin sonar (protección anti-bucle)
        self._created = 0.0        # instante en que se creó el ft.Audio actual
        self._pending = None       # tema que espera a que pase MIN_GAP para sonar
        self._pending_lock = threading.Lock()

    # ------------------------------------------------------------ estado público
    @property
    def current_path(self):
        return self.track.get("path") if self.track else None

    def add_listener(self, fn):
        self.listeners.append(fn)

        def remove():
            if fn in self.listeners:
                self.listeners.remove(fn)
        return remove

    def _notify(self):
        for fn in list(self.listeners):
            try:
                fn()
            except Exception:
                _log.warning("Falló un listener del reproductor", exc_info=True)

    # ------------------------------------------------------------ preferencias (volumen / repetición)
    @staticmethod
    def _prefs():
        try:
            data = ds.get_data()
            prefs = data.get("player")
            if not isinstance(prefs, dict):
                prefs = data["player"] = {}
            return prefs
        except Exception:
            _log.warning("No se pudieron leer las preferencias del reproductor", exc_info=True)
            return {}

    def _save_prefs(self):
        try:
            self._prefs().update(volume=round(self.volume, 3), last_volume=round(self.last_volume, 3),
                                 repeat=self.repeat)
            ds.save_data()
        except Exception:
            # un fallo de disco no debe tumbar el reproductor
            _log.warning("No se pudieron guardar las preferencias del reproductor", exc_info=True)

    @property
    def muted(self):
        return self.volume <= 0

    def set_volume(self, value, save=True, source=None):
        """Volumen 0..1. Se aplica al audio que suena y a los siguientes (_start lo pasa al ft.Audio)."""
        self.volume = _clamp01(value, self.volume)
        if self.volume > 0:
            self.last_volume = self.volume
        self._apply_volume()
        self._apply_prefs_ui(skip=source)
        if save:
            self._save_prefs()

    def toggle_mute(self, e=None):
        """Silencia; al reactivar restaura el último volumen distinto de cero."""
        self.set_volume(0.0 if self.volume > 0 else (self.last_volume or 1.0))

    def cycle_repeat(self, e=None):
        """Alterna sin repetición -> repetir cola -> repetir un tema -> sin repetición."""
        self.repeat = REPEAT_MODES[(REPEAT_MODES.index(self.repeat) + 1) % len(REPEAT_MODES)]
        self._apply_prefs_ui()
        self._save_prefs()

    def _apply_volume(self):
        ctl = self.ctl
        if ctl is None:
            return
        try:
            ctl.volume = self.volume
            ctl.update()
        except Exception:
            _log.warning("No se pudo aplicar el volumen al audio", exc_info=True)

    # ------------------------------------------------------------ control
    def play(self, track, queue=None, source="", index=None, restart=False):
        """Reproduce 'track'. Si ya es el tema cargado (y no se pide restart) alterna pausa/reanudar.
        Con 'queue' define la cola (siguiente/anterior y avance automático). Devuelve False si falla."""
        if not restart and self.ctl is not None and self.current_path == track.get("path"):
            self.toggle_pause()
            return True
        self._quick = 0
        if queue is not None:
            self.queue = list(queue)
            self.source = source
            if index is None:
                index = next((i for i, x in enumerate(self.queue) if x.get("path") == track.get("path")), 0)
            self.index = index
        else:
            self.queue, self.source, self.index = [track], source, 0
        return self._start(track)

    def _start(self, track):
        path = track.get("path")
        if not path or not os.path.isfile(path):
            return False
        wait = self.MIN_GAP - (time.monotonic() - self._created)
        if self.ctl is not None and wait > 0:
            with self._pending_lock:
                first, self._pending = self._pending is None, track
            self.track, self._t0 = track, time.monotonic()
            self.playing, self.duration_ms, self.position_ms = True, 0, 0
            if first:
                timer = threading.Timer(wait, self._start_pending)
                timer.daemon = True
                timer.start()
            self._apply_ui()
            self._notify()
            try:
                self.page.update()
            except Exception:
                _log.debug("No se pudo refrescar la página al pedir otro tema", exc_info=True)
            return True
        self._create_audio(track, autoplay=True)
        return True

    def _start_pending(self):
        """Pasado MIN_GAP, suena el último tema pedido (si entre medias no se paró)."""
        with self._pending_lock:
            track, self._pending = self._pending, None
        if track is None or track is not self.track:
            return
        self._create_audio(track, autoplay=self.playing)
        try:
            self.page.update()
        except Exception:
            _log.debug("No se pudo refrescar la página al empezar a reproducir", exc_info=True)

    def _create_audio(self, track, autoplay):
        self._release_audio()
        ctl = ft.Audio(src=track.get("path"), autoplay=autoplay, volume=self.volume,
                       on_duration_changed=self._on_duration, on_position_changed=self._on_position,
                       on_state_changed=self._on_state)
        self.ctl, self.track = ctl, track
        self._created = self._t0 = time.monotonic()
        self.playing, self.duration_ms, self.position_ms = autoplay, 0, 0
        self.page.overlay.append(ctl)
        self._apply_ui()
        self._notify()
        try:
            self.page.update()
        except Exception:
            _log.debug("No se pudo refrescar la página al empezar a reproducir", exc_info=True)
        return True

    def _release_audio(self):
        ctl, self.ctl = self.ctl, None
        if ctl is not None:
            try:
                ctl.pause()
            except Exception:
                _log.debug("No se pudo pausar el audio que se sustituye", exc_info=True)
            try:
                self.page.overlay.remove(ctl)
            except ValueError:
                pass

    def toggle_pause(self, e=None):
        if self.ctl is None:
            return
        if self._pending is not None:   # aún no ha empezado: sonará (o no) al crearse
            self.playing = not self.playing
            self._apply_ui()
            self._notify()
            return
        try:
            if self.playing:
                self.ctl.pause()
            else:
                self.ctl.resume()
            self.playing = not self.playing
        except Exception:
            _log.warning("No se pudo pausar o reanudar el audio", exc_info=True)
        self._apply_ui()
        self._notify()

    def stop(self, e=None):
        """Detiene, vacía la cola y oculta la barra."""
        with self._pending_lock:
            self._pending = None
        self._release_audio()
        self.track, self.queue, self.index, self.source = None, [], -1, ""
        self.playing, self.duration_ms, self.position_ms = False, 0, 0
        self._apply_ui()
        self._notify()
        try:
            self.page.update()
        except Exception:
            _log.debug("No se pudo refrescar la página al parar", exc_info=True)

    def _advance(self, delta):
        i = self.index + delta
        while 0 <= i < len(self.queue):
            if self._start(self.queue[i]):
                self.index = i
                self._apply_ui()
                return True
            i += delta  # salta temas cuyo archivo falta
        return False

    def _wrap(self):
        """Vuelve al principio de la cola (una sola pasada: sin bucle si todo falta)."""
        for i in range(len(self.queue)):
            if self._start(self.queue[i]):
                self.index = i
                self._apply_ui()
                return True
        return False

    def _on_completed(self):
        """Fin natural de un tema: aplica el modo de repetición."""
        repeat = self.repeat
        # Si los temas "terminan" al instante (archivo roto) no repetir sin fin
        self._quick = self._quick + 1 if (time.monotonic() - self._t0) < 1.0 else 0
        if repeat != "off" and self._quick > max(len(self.queue), 1):
            self.stop()
            return
        if repeat == "one" and self.track is not None and self._start(self.track):
            return  # mismo tema desde el principio
        if self._advance(1):
            return
        if repeat != "off" and self._wrap():
            return  # repetir cola: del último al primero
        self.stop()  # fin de la cola

    def next(self, e=None, auto=False):
        if auto:
            self._on_completed()  # avance automático (respeta la repetición)
            return
        if self.queue:
            self._advance(1)  # manual: igual en todos los modos

    def prev(self, e=None):
        if self.queue and self.index > 0 and self.position_ms < 3000 and self._advance(-1):
            return
        self.seek(0)

    def seek(self, ms):
        if self.ctl is not None and self._pending is None:
            try:
                self.ctl.seek(int(ms))
            except Exception:
                _log.warning("No se pudo mover la posición del audio", exc_info=True)

    # ------------------------------------------------------------ eventos del audio
    def _on_duration(self, e):
        if e.control is not self.ctl or self._pending is not None:
            return
        try:
            ms = int(float(e.data))
        except (TypeError, ValueError):
            return
        if ms > 0:
            self.duration_ms = ms
            self._apply_position()

    def _on_position(self, e):
        if e.control is not self.ctl or self._pending is not None or self.dragging:
            return
        try:
            self.position_ms = int(float(e.data))
        except (TypeError, ValueError):
            return
        self._apply_position()

    def _on_state(self, e):
        if e.control is not self.ctl or self._pending is not None:
            return  # evento de un audio ya sustituido (o que lo será al pasar MIN_GAP)
        st = str(e.data).lower()
        if st == "playing":
            self.playing = True
        elif st == "paused":
            self.playing = False
        elif st == "completed":
            self.playing = False
            self.next(auto=True)  # avance automático por la cola
            return
        else:
            return
        self._apply_ui()
        self._notify()

    # ------------------------------------------------------------ barra de la interfaz
    def decorate_view(self, view, theme):
        """Añade la barra al pie de la vista (sin que el módulo tenga que saberlo)."""
        self.bar_hidden = False  # cada vista nueva empieza con la barra visible
        bar = self._build_bar(theme)
        original = list(view.controls)
        view.controls = [ft.Column([ft.Column(original, expand=True, spacing=0), bar],
                                   expand=True, spacing=0)]
        self._hook_resize()

    def _is_narrow(self):
        w = getattr(self.page, "width", None) or 0
        return 0 < w < NARROW_PX

    def _hook_resize(self):
        # main.py limpia page.on_resized en cada cambio de ruta: se encadena con el del módulo, si lo hay
        prev = getattr(self.page, "on_resized", None)

        def handler(e=None):
            if prev:
                try:
                    prev(e)
                except Exception:
                    _log.warning("Falló el handler de cambio de tamaño del módulo", exc_info=True)
            self._relayout()
        self.page.on_resized = handler

    def _relayout(self):
        ui = self.ui
        if not ui:
            return
        narrow = self._is_narrow()
        if narrow == ui["narrow"]:
            return
        ui["narrow"] = narrow
        ui["wide_box"].visible = not narrow
        ui["narrow_box"].visible = narrow
        ui["narrow_row"].visible = narrow
        ui["wide_info"].visible = not narrow
        _upd(ui["box"])

    def set_bar_visible(self, visible):
        """Oculta o muestra la barra de esta vista (p. ej. LyriCraft en «Solo letra»); el audio no se toca."""
        self.bar_hidden = not visible
        ui = self.ui
        if ui:
            ui["box"].visible = self.track is not None and not self.bar_hidden
            _upd(ui["box"])

    def _repeat_icon(self):
        name = _REPEAT_INFO[self.repeat][0]
        icon = getattr(ft.Icons, name, None)
        return icon or (ft.Icons.REPEAT_ONE if self.repeat == "one" else ft.Icons.REPEAT)

    def _volume_icon(self):
        if self.volume <= 0:
            return ft.Icons.VOLUME_OFF
        return ft.Icons.VOLUME_DOWN if self.volume < 0.5 else ft.Icons.VOLUME_UP

    def _vol_change(self, e):
        self.set_volume(float(e.control.value) / 100.0, save=False, source=e.control)

    def _vol_end(self, e):
        self._save_prefs()  # se guarda al soltar, no en cada movimiento del slider

    def _apply_prefs_ui(self, send=True, skip=None):
        ui = self.ui
        if not ui or "extras" not in ui:
            return
        info = _REPEAT_INFO[self.repeat]
        for rep, mute, vol in ui["extras"]:
            rep.icon, rep.tooltip = self._repeat_icon(), info[1]
            rep.icon_color = ui["dim"] if self.repeat == "off" else ui["accent"]
            mute.icon = self._volume_icon()
            mute.tooltip = "Activar sonido" if self.muted else "Silenciar"
            if vol is not skip:
                vol.value = round(self.volume * 100)
            if send:
                _upd(rep, mute, *(() if vol is skip else (vol,)))

    def _build_bar(self, theme):
        ui = {}
        ui["prev"] = ft.IconButton(ft.Icons.SKIP_PREVIOUS, icon_color=theme["text_secondary"], icon_size=22,
                                   tooltip="Anterior", on_click=self.prev)
        ui["play"] = ft.IconButton(ft.Icons.PLAY_ARROW, icon_color=theme["accent"], icon_size=30,
                                   tooltip="Reproducir / pausar", on_click=self.toggle_pause)
        ui["next"] = ft.IconButton(ft.Icons.SKIP_NEXT, icon_color=theme["text_secondary"], icon_size=22,
                                   tooltip="Siguiente", on_click=self.next)
        ui["stop"] = ft.IconButton(ft.Icons.CLOSE, icon_color=theme["text_secondary"], icon_size=20,
                                   tooltip="Detener y cerrar", on_click=self.stop)
        # Título, subtítulo y barra de la canción: una copia para ancho (en la fila de arriba) y otra para
        # estrecho (segunda fila, a todo el ancho). Se mantienen sincronizadas en _apply_ui/_apply_position.
        ui["infos"] = []

        def info():
            title = ft.Text("", size=13, weight=ft.FontWeight.BOLD, color=theme["text_primary"],
                            max_lines=1, overflow=ft.TextOverflow.ELLIPSIS)
            sub = ft.Text("", size=11, color=theme["text_secondary"], max_lines=1,
                          overflow=ft.TextOverflow.ELLIPSIS)
            clock = ft.Text("0:00 / 0:00", size=11, color=theme["text_secondary"])
            slider = ft.Slider(min=0, max=1, value=0, active_color=theme["accent"], expand=True,
                               on_change_start=self._drag_start, on_change_end=self._drag_end)
            ui["infos"].append((title, sub, slider, clock))
            return ft.Column([title, sub, ft.Row([slider, clock], spacing=6)], spacing=0)

        # Repetición + silencio + volumen: una copia para ventana ancha (en línea) y otra para estrecha
        # (segunda fila). Se mantienen sincronizadas desde _apply_prefs_ui.
        ui["extras"], ui["accent"], ui["dim"] = [], theme["accent"], theme["text_secondary"]

        def extras(expand_slider):
            rep = ft.IconButton(self._repeat_icon(), icon_size=20, icon_color=theme["text_secondary"],
                                on_click=self.cycle_repeat)
            mute = ft.IconButton(self._volume_icon(), icon_size=20, icon_color=theme["text_secondary"],
                                 on_click=self.toggle_mute)
            size = {"expand": True} if expand_slider else {"width": 100}
            vol = ft.Slider(min=0, max=100, divisions=20, value=round(self.volume * 100), label="{value}%",
                            active_color=theme["accent"], on_change=self._vol_change,
                            on_change_end=self._vol_end, **size)
            ui["extras"].append((rep, mute, vol))
            return rep, mute, vol

        ui["narrow"] = self._is_narrow()
        ui["wide_box"] = ft.Row(list(extras(False)), spacing=0, visible=not ui["narrow"],
                                vertical_alignment=ft.CrossAxisAlignment.CENTER)
        # Estrecho: fila 1 = controles + repetición + volumen pequeño (ocupa lo que sobra);
        # fila 2 = título y barra de la canción a todo el ancho
        ui["narrow_box"] = ft.Row(list(extras(True)), spacing=0, visible=ui["narrow"], expand=True,
                                  vertical_alignment=ft.CrossAxisAlignment.CENTER)
        ui["wide_info"] = info()
        ui["wide_info"].expand = True
        ui["wide_info"].visible = not ui["narrow"]
        ui["narrow_row"] = info()
        ui["narrow_row"].visible = ui["narrow"]
        ui["box"] = ft.Container(
            content=ft.Column([
                ft.Row([
                    ui["prev"], ui["play"], ui["next"],
                    ui["wide_info"], ui["wide_box"], ui["narrow_box"], ui["stop"],
                ], spacing=0),
                ui["narrow_row"],
            ], spacing=0),
            padding=ft.padding.symmetric(horizontal=10, vertical=4),
            margin=ft.margin.only(left=10, right=10, bottom=8, top=4),
            bgcolor=theme["surface_bg"], border_radius=theme.get("radius") or 10, border=ft.border.all(1, theme["border_color"]),
            visible=False)
        self.ui = ui
        self._apply_ui(send=False)
        return ui["box"]

    def _drag_start(self, e):
        self.dragging = True

    def _drag_end(self, e):
        self.dragging = False
        if self.ui:
            self.seek(e.control.value)

    def _apply_position(self):
        ui = self.ui
        if not ui:
            return
        top = max(self.duration_ms, 1)
        for _t, _s, slider, clock in ui["infos"]:
            slider.max = top
            slider.value = min(self.position_ms, top)
            clock.value = f"{_fmt(self.position_ms)} / {_fmt(self.duration_ms)}"
            _upd(slider, clock)

    def _apply_ui(self, send=True):
        ui = self.ui
        if not ui:
            return
        t = self.track
        ui["box"].visible = t is not None and not self.bar_hidden
        if t:
            artist = t.get("artist")
            if artist:
                title = f"{artist} — {t.get('title', '')}"
            else:
                title = t.get("title", "")
            n = len(self.queue)
            sub = (f"{self.source} · {self.index + 1}/{n}" if n > 1 else self.source) if self.source else ""
            for ctl_title, ctl_sub, _s, _t in ui["infos"]:
                ctl_title.value, ctl_sub.value = title, sub
        ui["play"].icon = ft.Icons.PAUSE if self.playing else ft.Icons.PLAY_ARROW
        ui["prev"].disabled = ui["next"].disabled = len(self.queue) < 2
        top = max(self.duration_ms, 1)
        for _t, _s, slider, clock in ui["infos"]:
            slider.max = top
            slider.value = min(self.position_ms, top)
            clock.value = f"{_fmt(self.position_ms)} / {_fmt(self.duration_ms)}"
        self._apply_prefs_ui(send=False)
        if send:
            _upd(ui["box"])
