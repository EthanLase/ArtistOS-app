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
import functools
import os
import threading
import time
import flet as ft
from modules import data_store as ds
from modules import applog
from modules import cover_art
from modules import native_audio

_log = applog.get_logger("player")


def _spawn(fn):
    """Un hilo en segundo plano (las pruebas lo sustituyen por una llamada directa)."""
    threading.Thread(target=fn, daemon=True).start()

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


def _one_at_a_time(method):
    """Cada clic llega en su propio hilo: dos «siguiente» seguidos cambiaban el audio a la vez y uno podía quedarse
    cargado sin sonar (0:00 con el botón en «pausa»; reproducido con Flet real el 2026-12-04)."""
    @functools.wraps(method)
    def wrapper(self, *args, **kwargs):
        with self._lock:
            return method(self, *args, **kwargs)
    return wrapper


def get_player(page):
    player = page.data.get("player")
    if player is None:
        player = Player(page)
        page.data["player"] = player
    return player


class Player:
    # Tras cambiar de tema, si en este tiempo la posición no ha avanzado, se le vuelve a dar al play. Con saltos
    # muy seguidos el audio a veces se quedaba cargado sin sonar (reproducido con Flet real el 2026-12-04).
    STALL_CHECK = 1.5
    STALL_RETRIES = 2

    def __init__(self, page):
        self.page = page
        self.ctl = None            # el ft.Audio cuando hay un tema cargado; None tras stop()
        self._audio = None         # el único ft.Audio de la sesión (en page.overlay); ver _start
        self._lock = threading.RLock()  # play, next, prev, stop y pausa, de uno en uno (_one_at_a_time)
        self._gen = 0              # cuenta los cambios de tema: una comprobación de arranque vieja no hace nada
        self._moved = False        # la posición del tema actual ya avanzó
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
        # En Android, el audio nativo (ADR 0024): la cola entera va al lado nativo, que pasa de tema también con la
        # app en segundo plano y pone la notificación. `_native_map[i]` es el índice en `queue` del tema i que se le
        # mandó (los que no existen no se mandan). En el resto, el único ft.Audio de siempre.
        self.native = native_audio.get(page)
        self._native_map = []
        self._covers_gen = 0            # cada cola nueva deja atrás la extracción de carátulas de la anterior
        if self.native is not None:
            self.native.on_event = self._on_native_event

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
        self._apply_release_mode()
        self._apply_prefs_ui()
        self._save_prefs()

    def _release_mode(self):
        """«Repetir uno»: el bucle lo hace el propio audio. Si no, STOP, que conserva el archivo al acabar.

        Con el modo por defecto (RELEASE), Android suelta el archivo al terminar el tema y el `seek(0)` +
        `resume()` de repetir el mismo tema no volvía a sonar: la reproducción se quedaba parada (visto por el
        usuario en el móvil con la 0.10.0; causa leída en el código de audioplayers, sin reproducir).
        Además, el bucle nativo sigue funcionando con la app en segundo plano, donde Flet no aplica un `src` nuevo.
        """
        return ft.audio.ReleaseMode.LOOP if self.repeat == "one" else ft.audio.ReleaseMode.STOP

    def _apply_release_mode(self):
        ctl = self.ctl
        if ctl is None:
            return
        if self.native is not None:
            self.native.set_loop(self.repeat)       # los mismos nombres: off, queue, one
            return
        try:
            ctl.release_mode = self._release_mode()
            ctl.update()
        except Exception:
            _log.debug("No se pudo cambiar el modo de repetición del audio", exc_info=True)

    def _apply_volume(self):
        ctl = self.ctl
        if ctl is None:
            return
        if self.native is not None:
            self.native.set_volume(self.volume)
            return
        try:
            ctl.volume = self.volume
            ctl.update()
        except Exception:
            _log.warning("No se pudo aplicar el volumen al audio", exc_info=True)

    # ------------------------------------------------------------ control
    @_one_at_a_time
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
        if self.native is not None:
            return self._start_native()
        return self._start(track)

    def _start_native(self):
        """Manda la cola al audio nativo, desde el tema `self.index`. Los temas cuyo archivo falta no se mandan."""
        self._native_map = [i for i, t in enumerate(self.queue) if t.get("path") and os.path.isfile(t["path"])]
        start = next((n for n, i in enumerate(self._native_map) if i >= self.index), None)
        if start is None:
            return False
        self.index = self._native_map[start]
        self.track = self.queue[self.index]
        self.ctl = self.native
        self.playing, self.duration_ms, self.position_ms = True, 0, 0
        self.native.set_loop(self.repeat)
        self.native.set_volume(self.volume)
        tracks = [self.queue[i] for i in self._native_map]
        self.native.set_queue(self._with_covers(tracks, start), start)
        self._apply_ui()
        self._notify()
        try:
            self.page.update()
        except Exception:
            _log.debug("No se pudo refrescar la página al empezar a reproducir", exc_info=True)
        return True

    def covers_dir(self):
        return os.path.join(ds.BASE_DIR, "cache", "covers")

    def _with_covers(self, tracks, start):
        """La cola con la ruta de la carátula de cada tema (tarea 3c). La del primero se extrae ya; las demás, en un
        hilo, desde ese tema hacia delante: la notificación carga la imagen al empezar cada tema."""
        folder = self.covers_dir()
        paths = [cover_art.cache_path(t["path"], folder) for t in tracks]
        cover_art.extract(tracks[start]["path"], folder)
        self._covers_gen += 1
        gen = self._covers_gen
        order = list(range(start + 1, len(tracks))) + list(range(start))

        def work():
            for i in order:
                if gen != self._covers_gen:
                    return                  # otra cola: lo que falte lo hará la siguiente extracción
                cover_art.extract(tracks[i]["path"], folder)
            cover_art.prune(folder)

        _spawn(work)
        return [dict(t, art=p) if p else t for t, p in zip(tracks, paths)]

    def _start(self, track):
        path = track.get("path")
        if not path or not os.path.isfile(path):
            return False
        # Un solo ft.Audio para toda la sesión: cada tema cambia su `src`. Crear uno por tema y quitar el
        # anterior cerraba flet.exe en Windows (0xc0000005 en audioplayers_windows_plugin.dll, 2026-12-04):
        # reproducido con Flet 0.25 real tras 6 a 8 cambios, también con 0,3 s entre ellos; con uno solo,
        # 300 cambios cada 0,02 s sin fallo.
        audio, same = self._audio, False
        if audio is None:
            audio = self._audio = ft.Audio(src=path, autoplay=True, volume=self.volume,
                                           release_mode=self._release_mode(),
                                           on_duration_changed=self._on_duration,
                                           on_position_changed=self._on_position, on_state_changed=self._on_state)
            self.page.overlay.append(audio)
        else:
            same = audio.src == path       # el mismo archivo: cambiar `src` no lo haría empezar de nuevo
            audio.src, audio.volume, audio.release_mode = path, self.volume, self._release_mode()
        self.ctl, self.track = audio, track
        self._t0 = time.monotonic()
        self.playing, self.duration_ms, self.position_ms = True, 0, 0
        self._apply_ui()
        self._notify()
        try:
            self.page.update()
        except Exception:
            _log.debug("No se pudo refrescar la página al empezar a reproducir", exc_info=True)
        if same:
            try:
                audio.seek(0)
                audio.resume()
            except Exception:
                _log.warning("No se pudo volver a empezar el tema", exc_info=True)
        self._gen += 1
        self._moved = False
        self._check_later(self._gen, self.STALL_RETRIES)
        return True

    def _check_later(self, gen, retries):
        timer = threading.Timer(self.STALL_CHECK, self._after_start, args=(gen, retries))
        timer.daemon = True
        timer.start()

    def _after_start(self, gen, retries):
        """Al poco de cambiar de tema: la duración, preguntada al audio, y si arrancó.

        Con saltos muy seguidos llegaba a veces el aviso de duración del tema anterior y la barra se quedaba
        con esa (visto con Flet real el 2026-12-04; el audio sí era el correcto). Se pregunta sin el cerrojo:
        la respuesta puede tardar y no debe frenar los clics.
        """
        ctl = self.ctl
        if retries == self.STALL_RETRIES and gen == self._gen and ctl is not None:
            try:
                ms = ctl.get_duration(wait_timeout=2)
            except Exception:
                _log.debug("No se pudo preguntar la duración al audio", exc_info=True)
                ms = None
            if ms and gen == self._gen and ms != self.duration_ms:
                self.duration_ms = ms
                self._apply_position()
        self._check_started(gen, retries)

    @_one_at_a_time
    def _check_started(self, gen, retries):
        """Si el tema sigue en 0:00 «sonando», se pausa y se le da al play (lo que hacía el usuario a mano)."""
        if gen != self._gen or self._moved or not self.playing or self.ctl is None:
            return
        _log.info("El tema no arrancó tras cambiarlo; se le vuelve a dar al play: %s", (self.track or {}).get("title"))
        try:
            self.ctl.pause()               # pausa y play: lo que lo despertaba a mano (solo play no bastaba)
            self.ctl.resume()
        except Exception:
            _log.warning("No se pudo reanudar el tema que no arrancó", exc_info=True)
        if retries > 1:
            self._check_later(gen, retries - 1)

    def _release_audio(self):
        """Pausa el audio y deja el reproductor sin tema. El ft.Audio se queda en el overlay para el siguiente."""
        ctl, self.ctl = self.ctl, None
        if ctl is not None and ctl is self.native:
            self.native.stop()                      # quita también la notificación
            self._native_map = []
        elif ctl is not None:
            try:
                ctl.pause()
            except Exception:
                _log.debug("No se pudo pausar el audio al parar", exc_info=True)

    @_one_at_a_time
    def toggle_pause(self, e=None):
        if self.ctl is None:
            return
        try:
            if self.playing:
                self.ctl.pause()
            elif self.ctl is self.native:
                self.native.play()
            else:
                self.ctl.resume()
            self.playing = not self.playing
        except Exception:
            _log.warning("No se pudo pausar o reanudar el audio", exc_info=True)
        self._apply_ui()
        self._notify()

    @_one_at_a_time
    def stop(self, e=None):
        """Detiene, vacía la cola y oculta la barra."""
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

    @_one_at_a_time
    def next(self, e=None, auto=False):
        if auto:
            self._on_completed()  # avance automático (respeta la repetición)
            return
        if self.ctl is not None and self.ctl is self.native:
            self.native.next()  # el aviso index_changed pondrá el tema nuevo
        elif self.queue:
            self._advance(1)  # manual: igual en todos los modos

    @_one_at_a_time
    def prev(self, e=None):
        if self.ctl is not None and self.ctl is self.native:
            if self.position_ms < 3000 and self._native_map and self.index > self._native_map[0]:
                self.native.previous()
                return
        elif self.queue and self.index > 0 and self.position_ms < 3000 and self._advance(-1):
            return
        self.seek(0)

    def seek(self, ms):
        if self.ctl is not None:
            try:
                self.ctl.seek(int(ms))
            except Exception:
                _log.warning("No se pudo mover la posición del audio", exc_info=True)

    # ------------------------------------------------------------ eventos del audio nativo (Android)
    def _on_native_event(self, name, data):
        """Avisos del audio nativo. Llegan también con la app en segundo plano: solo actualizan el estado y la barra."""
        with self._lock:
            if self.ctl is not self.native:
                return                              # parado: avisos que llegan tarde
            try:
                if name == "index_changed":
                    n = int(data)
                    if 0 <= n < len(self._native_map):
                        self.index = self._native_map[n]
                        self.track = self.queue[self.index]
                        self.duration_ms, self.position_ms = 0, 0
                        self._apply_ui()
                        self._notify()
                elif name == "state_changed":
                    if data == "completed":         # fin de la cola sin repetir: igual que con ft.Audio
                        self.stop()
                        return
                    self.playing = data == "playing"
                    self._apply_ui()
                    self._notify()
                elif name == "duration_changed":
                    ms = int(float(data))
                    if ms > 0:
                        self.duration_ms = ms
                        self._apply_position()
                elif name == "position_changed" and not self.dragging:
                    self.position_ms = int(float(data))
                    self._apply_position()
                elif name == "error":
                    _log.warning("El audio nativo avisó de un error: %s", data)
            except (TypeError, ValueError):
                _log.debug("Aviso del audio nativo que no se entiende: %s %r", name, data)

    # ------------------------------------------------------------ eventos del audio
    def _on_duration(self, e):
        if e.control is not self.ctl:
            return
        try:
            ms = int(float(e.data))
        except (TypeError, ValueError):
            return
        if ms > 0:
            self.duration_ms = ms
            self._apply_position()

    def _on_position(self, e):
        if e.control is not self.ctl or self.dragging:
            return
        try:
            self.position_ms = int(float(e.data))
        except (TypeError, ValueError):
            return
        if self.position_ms > 0:
            self._moved = True
        self._apply_position()

    def _on_state(self, e):
        if e.control is not self.ctl:
            return  # evento de un audio ya sustituido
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
