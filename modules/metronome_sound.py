"""Sonido del metrónomo de LyriCraft (ADR 0027). Suena a la vez que el beat o la mezcla, sin pasar por el reproductor.

Los clics van ya colocados en un WAV generado para ese tempo, que se reproduce en bucle: el ritmo lo lleva el audio y
no un hilo de Python, que se retrasa. No usa `ft.Audio` (hay uno solo por sesión y es el del reproductor):

- Windows: `winsound`, de la librería estándar; suena aparte del reproductor.
- Android: `metronome_start` / `metronome_stop` de la extensión `artistos_audio`, sin pedir el foco de audio (pedirlo
  pausaría el beat).
- En otro sistema no suena; queda la luz.
"""
import array
import math
import os
import sys
import tempfile
import wave

from modules import applog
from modules import data_store as ds
from modules import native_audio

_log = applog.get_logger("metronome_sound")

RATE = 22050
LOOP_SECONDS = 120      # largo para que la costura del bucle, si se nota, sea rara
CLICK_SECONDS = 0.03
CLICK_HZ = 1500
CLICK_LEVEL = 0.6


def _click():
    """Un golpe seco: un tono que se apaga enseguida."""
    return array.array("h", (int(32767 * CLICK_LEVEL * math.exp(-i / RATE / 0.006) * math.sin(math.tau * CLICK_HZ * i / RATE))
                             for i in range(int(RATE * CLICK_SECONDS))))


def beat_frames(bpm):
    """(muestra en la que empieza cada clic, muestras en total). El total es un número entero de pulsos: el bucle encaja."""
    period = RATE * 60.0 / bpm
    beats = max(1, round(LOOP_SECONDS * bpm / 60.0))
    return [round(i * period) for i in range(beats)], round(beats * period)


def write_track(path, bpm):
    starts, total = beat_frames(bpm)
    samples, click = array.array("h", bytes(total * 2)), _click()
    for start in starts:
        samples[start:start + len(click)] = click
    if sys.byteorder == "big":
        samples.byteswap()
    with wave.open(path, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(RATE)
        f.writeframes(samples.tobytes())


class MetronomeSound:
    def __init__(self, page):
        self.native = native_audio.get(page)
        self.path = None

    def start(self, bpm):
        """Empieza (o vuelve a empezar) a ese tempo. Devuelve False si aquí no puede sonar."""
        self.stop()
        try:
            winsound = None if self.native is not None else _winsound()
            if self.native is None and winsound is None:
                return False
            # En Android no hay carpeta temporal garantizada: la de datos de la app
            folder = os.path.dirname(ds.DATA_FILE) if self.native is not None else tempfile.gettempdir()
            # El tempo va en el nombre: el audio de Android no vuelve a leer un archivo que se llama igual
            path = os.path.join(folder, f"artistos-metronomo-{os.getpid()}-{bpm:g}.wav")
            self.path = path
            write_track(path, bpm)
            if self.native is not None:
                self.native.metronome_start(path)
            else:
                winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_LOOP
                                   | winsound.SND_NODEFAULT)
            return True
        except (OSError, RuntimeError):
            _log.warning("No se pudo reproducir el metrónomo", exc_info=True)
            self.stop()
            return False

    def stop(self):
        path, self.path = self.path, None
        if path is None:
            return
        try:
            if self.native is not None:
                self.native.metronome_stop()
            else:
                winsound = _winsound()
                winsound.PlaySound(None, 0)
        except (OSError, RuntimeError):
            _log.warning("No se pudo parar el metrónomo", exc_info=True)
        try:
            if os.path.exists(path):
                os.remove(path)
        except OSError:
            _log.debug("No se pudo borrar %s", path, exc_info=True)


def _winsound():
    """El módulo `winsound`, o None fuera de Windows."""
    if sys.platform != "win32":
        return None
    try:
        import winsound
    except ImportError:
        _log.warning("Esta copia de Python no trae winsound: el metrónomo no suena", exc_info=True)
        return None
    return winsound
