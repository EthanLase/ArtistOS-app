"""Pruebas del metrónomo de LyriCraft: el WAV que genera, quién lo reproduce y la luz (ADR 0027), con Flet simulado.

No suena nada: `winsound` y el audio de Android están simulados.
"""
import os
import sys
import tempfile
import time
import types
import unittest
import wave
from array import array
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
TMP = tempfile.mkdtemp()
os.environ["FLET_APP_STORAGE_DATA"] = os.path.join(TMP, "store")

import fake_flet  # noqa: E402
ft = fake_flet.install()

from modules import data_store as ds  # noqa: E402
ds.BUNDLED_FILE = ds.DATA_FILE  # sin siembra
from modules import lyricraft as lc  # noqa: E402
from modules import metronome_sound as ms  # noqa: E402


def wait_for(condition, seconds=3):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.005)
    return False


class WavTest(unittest.TestCase):
    def test_los_clics_no_se_desvian_y_el_bucle_encaja(self):
        for bpm in (20, 92.5, 140, 300):
            with self.subTest(bpm=bpm):
                starts, total = ms.beat_frames(bpm)
                period = ms.RATE * 60 / bpm
                self.assertTrue(all(abs(s - i * period) <= 0.5 for i, s in enumerate(starts)))
                self.assertLessEqual(abs(total - starts[-1] - period), 1)      # del último al primero, un pulso

    def test_el_archivo_tiene_un_golpe_en_cada_pulso_y_silencio_entre_medias(self):
        path = os.path.join(TMP, "m.wav")
        ms.write_track(path, 120)
        with wave.open(path) as f:
            self.assertEqual((f.getnchannels(), f.getsampwidth(), f.getframerate()), (1, 2, ms.RATE))
            samples = array("h", f.readframes(f.getnframes()))
        starts, total = ms.beat_frames(120)
        self.assertEqual((len(samples), len(starts)), (total, 240))
        for start in starts:
            self.assertGreater(max(samples[start:start + 200]), 8000)
            self.assertEqual(max(map(abs, samples[start + 2000:start + 10000])), 0)


class SoundTest(unittest.TestCase):
    def setUp(self):
        self.played = []
        self.winsound = types.SimpleNamespace(SND_FILENAME=1, SND_ASYNC=2, SND_LOOP=4, SND_NODEFAULT=8,
                                              PlaySound=lambda p, flags: self.played.append((p, flags)))

    def test_windows_lo_repite_y_al_parar_calla_y_borra_el_archivo(self):
        with mock.patch.object(ms, "_winsound", return_value=self.winsound):
            sound = ms.MetronomeSound(types.SimpleNamespace(data={}))
            self.assertTrue(sound.start(90))
            path, flags = self.played[-1]
            self.assertTrue(os.path.isfile(path))
            self.assertEqual(flags, 15)
            sound.stop()
            self.assertEqual(self.played[-1], (None, 0))
            self.assertFalse(os.path.exists(path))
            sound.stop()
            self.assertEqual(len(self.played), 2)                                # parado, no vuelve a llamar

    def test_android_usa_la_extension(self):
        os.makedirs(os.path.dirname(ds.DATA_FILE), exist_ok=True)
        calls = []
        native = types.SimpleNamespace(metronome_start=lambda p: calls.append(p), metronome_stop=lambda: calls.append("stop"))
        sound = ms.MetronomeSound(types.SimpleNamespace(data={"native_audio": native}))
        self.assertTrue(sound.start(90))
        self.assertTrue(sound.start(100))                                       # otro tempo, otro nombre
        self.assertEqual(calls[1], "stop")
        self.assertNotEqual(calls[0], calls[2])
        sound.stop()

    def test_donde_no_puede_sonar_no_falla(self):
        with mock.patch.object(ms, "_winsound", return_value=None):
            self.assertFalse(ms.MetronomeSound(types.SimpleNamespace(data={})).start(90))

    def test_un_fallo_del_audio_se_anota_y_no_se_propaga(self):
        def fail(path, flags):
            if path:
                raise RuntimeError("sin dispositivo")
        self.winsound.PlaySound = fail
        with mock.patch.object(ms, "_winsound", return_value=self.winsound), \
                self.assertLogs("artistos.metronome_sound", level="WARNING"):
            sound = ms.MetronomeSound(types.SimpleNamespace(data={}))
            self.assertFalse(sound.start(90))
        self.assertIsNone(sound.path)


class ControllerTest(unittest.TestCase):
    def build(self, bpm="300", **kw):
        self.calls = []
        sound = types.SimpleNamespace(start=lambda b: self.calls.append(b), stop=lambda: self.calls.append("stop"))
        self.led = types.SimpleNamespace(color=None, update=lambda: None)
        self.field = types.SimpleNamespace(value=bpm)
        metro = lc.MetronomeController(self.led, self.field, sound, **kw)
        self.addCleanup(metro.stop)
        return metro

    def test_arranca_y_para_con_sonido(self):
        metro = self.build()
        self.assertTrue(metro.toggle())
        self.assertTrue(wait_for(lambda: self.calls == [300.0]))
        self.assertFalse(metro.toggle())
        self.assertEqual(self.calls, [300.0, "stop"])

    def test_cambia_de_tempo_en_marcha_sin_hacer_caso_de_lo_que_esta_a_medias(self):
        metro = self.build()
        metro.start()
        self.assertTrue(wait_for(lambda: self.calls))
        for partial in ("", "2", "abc", "999"):
            self.field.value = partial
            time.sleep(0.25)                                                    # más de un pulso a 300
        self.assertEqual(self.calls, [300.0])
        self.field.value = "250,5"
        self.assertTrue(wait_for(lambda: self.calls == [300.0, 250.5]))

    def test_sin_sonido_solo_la_luz(self):
        metro = self.build(sound_on=False)
        metro.start()
        self.assertTrue(wait_for(lambda: self.led.color is not None))
        self.assertEqual(self.calls, [])
        metro.set_sound(True)
        self.assertTrue(wait_for(lambda: self.calls == ["stop", 300.0]))
        self.assertTrue(metro.running)

    def test_parar_y_arrancar_seguido_deja_un_solo_hilo(self):
        metro = self.build(bpm="20")
        metro.start()
        first = metro._stop
        metro.stop()
        metro.start()
        self.assertTrue(first.is_set())
        self.assertFalse(metro._stop.is_set())

    def test_si_la_luz_ya_no_esta_en_pantalla_calla(self):
        metro = self.build()

        def gone():
            raise AssertionError("fuera de la página")
        self.led.update = gone
        metro.start()
        self.assertTrue(wait_for(lambda: not metro.running))
        self.assertEqual(self.calls[-1], "stop")


if __name__ == "__main__":
    unittest.main()
