"""Control de Python para la extensión Flutter `artistos_audio` (flutter_ext/artistos_audio, ADR 0024).

Reproduce una cola entera en el lado nativo (just_audio + just_audio_background): pasa de tema con la app en segundo
plano y enseña la notificación del reproductor. Solo en Android, donde el APK se construye con la plantilla parcheada
(packaging/flet-build-template-0.25.0.patch). `modules/player.py` lo usa por dentro; los módulos no lo tocan, salvo
`keep_awake`, que la pantalla de sincronizar usa para que el móvil no apague la pantalla mientras copia.
"""
import json

import flet as ft
from modules import applog

_log = applog.get_logger("native_audio")


class NativeAudio(ft.Control):
    """Eventos (e.data es texto): index_changed, state_changed (playing/paused/completed), duration_changed,
    position_changed (ms, una vez por segundo) y error."""

    def __init__(self, on_event=None):
        super().__init__()
        self.on_event = on_event
        for name in ("index_changed", "state_changed", "duration_changed", "position_changed", "error"):
            self._add_event_handler(name, lambda e, name=name: self._dispatch(name, e))

    def _get_control_name(self):
        return "artistos_audio"

    def _dispatch(self, name, e):
        if self.on_event:
            try:
                self.on_event(name, e.data)
            except Exception:
                _log.warning("Falló el manejador del evento %s del audio nativo", name, exc_info=True)

    def _call(self, method, **args):
        try:
            self.invoke_method(method, {k: str(v) for k, v in args.items()})
        except Exception:
            _log.warning("Falló la llamada %s al audio nativo", method, exc_info=True)

    def set_queue(self, tracks, index=0, autoplay=True):
        """tracks: [{"path", "title", "artist", "album", "art"}]. `art` es la ruta de la carátula (puede no existir
        todavía: la notificación la busca al empezar el tema)."""
        items = [{"path": t["path"], "title": t.get("title") or "", "artist": t.get("artist") or None,
                  "album": t.get("album") or None, "art": t.get("art") or None} for t in tracks]
        self._call("set_queue", items=json.dumps(items), index=index, autoplay="true" if autoplay else "false")

    def play(self):
        self._call("play")

    def pause(self):
        self._call("pause")

    def stop(self):
        """Para y quita la notificación."""
        self._call("stop")

    def set_volume(self, value):
        self._call("volume", value=f"{float(value):.3f}")

    def seek(self, ms):
        self._call("seek", position=int(ms))

    def skip_to(self, index):
        self._call("skip_to", index=index)

    def next(self):
        self._call("next")

    def previous(self):
        self._call("previous")

    def set_loop(self, mode):
        """off, queue u one (los mismos modos que el reproductor)."""
        self._call("loop", mode=mode)

    def metronome_start(self, path):
        """Reproduce en bucle el WAV del metrónomo, a la vez que la cola (ADR 0027)."""
        self._call("metronome_start", path=path)

    def metronome_stop(self):
        self._call("metronome_stop")

    def keep_awake(self, on):
        """Mantiene la pantalla encendida (wakelock_plus) mientras on sea True."""
        self._call("keep_awake", on="true" if on else "false")


def get(page):
    """El control de la sesión, o None (fuera de Android)."""
    return (page.data or {}).get("native_audio")


def keep_awake(page, on):
    """Pantalla encendida o no. Fuera de Android no hace nada: el PC no corta la red por apagar la pantalla."""
    ctl = get(page)
    if ctl is not None:
        ctl.keep_awake(on)


def install(page):
    """Un solo control por sesión, al arrancar (como el SnackBar: nada no visual al overlay después)."""
    if page.data is None:
        page.data = {}
    platform = getattr(page, "platform", None)
    # Por su valor y no con ft.PagePlatform.ANDROID: así vale también con la página simulada de las pruebas
    if "native_audio" not in page.data and getattr(platform, "value", platform) == "android":
        ctl = NativeAudio()
        page.overlay.append(ctl)
        page.data["native_audio"] = ctl
    return page.data.get("native_audio")
