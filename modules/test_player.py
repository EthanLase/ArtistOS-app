import json
import os
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)
TMP = tempfile.mkdtemp()
os.environ["FLET_APP_STORAGE_DATA"] = os.path.join(TMP, "store")  # JSON real, en carpeta temporal

import fake_flet  # noqa: E402
ft = fake_flet.install()
from modules import cover_art  # noqa: E402
from modules import data_store as ds  # noqa: E402
ds.BUNDLED_FILE = ds.DATA_FILE  # sin siembra: las pruebas no leen el artist_os_data.json real
from modules import player as player_mod  # noqa: E402
from modules.player import Player  # noqa: E402

THEME = {k: "#abc" for k in ("text_primary", "text_secondary", "accent", "surface_bg", "border_color")}


class Page:
    def __init__(self, width=1000):
        self.overlay, self.data, self.width = [], {}, width
        self.on_resized = None

    def update(self):
        pass


class Ev:
    def __init__(self, control, data=None):
        self.control, self.data = control, data


def mk_files(n, prefix="t"):
    d = tempfile.mkdtemp(dir=TMP)
    out = []
    for i in range(n):
        p = os.path.join(d, f"{prefix}{i}.mp3")
        with open(p, "wb") as fh:
            fh.write(b"x")
        out.append({"path": p, "title": f"{prefix}{i}"})
    return out


def finish(pl, instant=False):
    """Simula el fin natural del audio actual (por defecto, tras haber sonado de verdad)."""
    ctl = pl.ctl
    if not instant:
        pl._t0 = time.monotonic() - 200.0
    ctl.on_state_changed(Ev(ctl, "completed"))


def reset_store(content=None):
    ds._cache = None
    if os.path.exists(ds.DATA_FILE):
        os.remove(ds.DATA_FILE)
    if content is not None:
        os.makedirs(ds.BASE_DIR, exist_ok=True)
        json.dump(content, open(ds.DATA_FILE, "w"))


def new_player(width=1000):
    reset_store()
    return Player(Page(width))


class RepeatTests(unittest.TestCase):
    def setUp(self):
        fake_flet.Audio.created.clear()
        self.pl = new_player()
        self.q = mk_files(3)

    def test_off_stops_at_end(self):
        pl = self.pl
        pl.play(self.q[0], self.q, "Lib", 0)
        finish(pl); self.assertEqual(pl.index, 1)
        finish(pl); self.assertEqual(pl.index, 2)
        finish(pl)
        self.assertIsNone(pl.track); self.assertEqual(pl.queue, []); self.assertIsNone(pl.ctl)
        self.assertTrue(pl.page.overlay[0].paused)   # el audio se queda en el overlay, en pausa

    def test_queue_wraps(self):
        pl = self.pl; pl.repeat = "queue"
        pl.play(self.q[0], self.q, "Lib", 0)
        for expected in (1, 2, 0, 1):
            finish(pl); self.assertEqual(pl.index, expected)
        self.assertTrue(pl.playing)

    def test_release_mode_follows_repeat(self):
        """«Repetir uno» deja el bucle al audio; los demás modos usan STOP (no RELEASE, que suelta el archivo)."""
        pl = self.pl
        pl.play(self.q[0], self.q, "Lib", 0)
        self.assertEqual(pl.ctl.release_mode, "stop")
        seen = []
        for _ in range(3):
            pl.cycle_repeat(); seen.append((pl.repeat, pl.ctl.release_mode))
        self.assertEqual(seen, [("queue", "stop"), ("one", "loop"), ("off", "stop")])

    def test_release_mode_set_on_new_track(self):
        pl = self.pl; pl.repeat = "one"
        pl.play(self.q[0], self.q, "Lib", 0)
        self.assertEqual(pl.ctl.release_mode, "loop")
        pl.repeat = "off"
        pl.next()
        self.assertEqual(pl.ctl.release_mode, "stop")

    def test_cycle_repeat_without_audio(self):
        self.pl.cycle_repeat()                    # sin tema sonando: no debe lanzar
        self.assertEqual(self.pl.repeat, "queue")

    def test_one_restarts_same_track(self):
        pl = self.pl; pl.repeat = "one"
        pl.play(self.q[1], self.q, "Lib", 1)
        first = pl.ctl
        finish(pl)
        self.assertEqual(pl.index, 1); self.assertEqual(pl.track, self.q[1])
        self.assertIs(pl.ctl, first)              # el mismo audio, desde el principio
        self.assertEqual(first.seeks, [0]); self.assertFalse(first.paused)
        self.assertEqual(len(pl.page.overlay), 1)
        self.assertTrue(pl.playing)

    def test_manual_next_prev_same_in_all_modes(self):
        for mode in ("off", "queue", "one"):
            pl = new_player(); pl.repeat = mode
            pl.play(self.q[0], self.q, "Lib", 0)
            pl.next(); self.assertEqual(pl.index, 1, mode)
            pl.next(); self.assertEqual(pl.index, 2, mode)
            pl.next(); self.assertEqual(pl.index, 2, mode)   # en el último no hace nada
            self.assertIsNotNone(pl.track, mode)
            pl.position_ms = 0
            pl.prev(); self.assertEqual(pl.index, 1, mode)
            pl.position_ms = 5000
            pl.prev(); self.assertEqual(pl.index, 1, mode)   # >3 s: reinicia el tema, no retrocede
            self.assertEqual(pl.ctl.seeks[-1], 0, mode)

    def test_missing_files_skipped(self):
        for mode, expect_index in (("off", None), ("queue", 0), ("one", 0)):
            pl = new_player(); pl.repeat = mode
            q = mk_files(3)
            pl.play(q[0], q, "Lib", 0)
            os.remove(q[1]["path"]); os.remove(q[2]["path"])
            finish(pl)
            self.assertEqual(None if pl.track is None else pl.index, expect_index, mode)

    def test_all_missing_no_infinite_loop(self):
        for mode in ("queue", "one"):
            pl = new_player(); pl.repeat = mode
            q = mk_files(3)
            pl.play(q[0], q, "Lib", 0)
            for t in q:
                os.remove(t["path"])
            finish(pl)
            self.assertIsNone(pl.track, mode)

    def test_instant_completion_guard(self):
        """Archivos que 'terminan' al instante no deben repetirse indefinidamente."""
        for mode in ("queue", "one"):
            pl = new_player(); pl.repeat = mode
            q = mk_files(3)
            pl.play(q[0], q, "Lib", 0)
            n = 0
            while pl.ctl is not None and n < 100:
                finish(pl, instant=True); n += 1
            self.assertIsNone(pl.ctl, mode)
            self.assertLessEqual(n, len(q) + 2, mode)

    def test_real_playback_loops_many_laps(self):
        pl = self.pl; pl.repeat = "queue"
        pl.play(self.q[0], self.q, "Lib", 0)
        for _ in range(30):
            finish(pl)
        self.assertIsNotNone(pl.track)
        self.assertEqual(pl.index, 30 % 3)

    def test_stop_keeps_mode_and_toggle_api(self):
        pl = self.pl; pl.repeat = "queue"
        pl.play(self.q[0], self.q, "Lib", 0)
        pl.play(self.q[0])                         # mismo tema: alterna pausa
        self.assertFalse(pl.playing)
        pl.stop(); self.assertEqual(pl.repeat, "queue"); self.assertIsNone(pl.current_path)

    def test_cycle(self):
        pl = self.pl
        seq = [pl.repeat]
        for _ in range(3):
            pl.cycle_repeat(); seq.append(pl.repeat)
        self.assertEqual(seq, ["off", "queue", "one", "off"])


class OneAudioTests(unittest.TestCase):
    """Un solo ft.Audio por sesión: crear uno por tema cerraba flet.exe en Windows (2026-12-04)."""

    def setUp(self):
        self.pl = new_player()
        self.q = mk_files(4)

    def test_many_skips_use_one_audio(self):
        pl = self.pl
        before = len(fake_flet.Audio.created)
        pl.play(self.q[0], self.q, "Lib", 0)
        for _ in range(20):
            pl.next() if pl.index < 3 else pl.play(self.q[0], self.q, "Lib", 0)
        self.assertEqual(len(fake_flet.Audio.created) - before, 1)
        self.assertEqual(pl.page.overlay, [pl.ctl])

    def test_changing_track_changes_src_and_keeps_playing(self):
        pl = self.pl
        pl.play(self.q[0], self.q, "Lib", 0)
        pl.next()
        self.assertEqual(pl.ctl.src, self.q[1]["path"])
        self.assertEqual(pl.ctl.seeks, [])                 # otro archivo: empieza solo, sin seek
        self.assertTrue(pl.playing); self.assertEqual(pl.position_ms, 0)

    def test_after_stop_the_next_play_reuses_it(self):
        pl = self.pl
        pl.play(self.q[0], self.q, "Lib", 0)
        audio = pl.ctl
        pl.stop()
        self.assertIsNone(pl.ctl)
        audio.on_state_changed(Ev(audio, "completed"))   # un aviso tardío no hace nada tras parar
        self.assertIsNone(pl.track)
        pl.play(self.q[2], self.q, "Lib", 2)
        self.assertIs(pl.ctl, audio); self.assertEqual(audio.src, self.q[2]["path"])
        self.assertEqual(pl.page.overlay, [audio])

    def test_playing_the_same_file_again_starts_from_zero(self):
        pl = self.pl
        pl.play(self.q[0], self.q, "Lib", 0)
        pl.stop()
        pl.play(self.q[0], self.q, "Lib", 0)
        self.assertEqual(pl.ctl.seeks, [0]); self.assertFalse(pl.ctl.paused)


class StallTests(unittest.TestCase):
    """Con saltos muy seguidos el audio a veces se quedaba en 0:00 «sonando»: se pausa y se le da al play."""

    def setUp(self):
        self.addCleanup(setattr, Player, "STALL_CHECK", Player.STALL_CHECK)
        Player.STALL_CHECK = 0.05
        self.pl = new_player()
        self.q = mk_files(3)

    def test_a_track_that_does_not_move_is_paused_and_resumed(self):
        pl = self.pl
        pl.play(self.q[0], self.q, "Lib", 0)
        audio = pl.ctl
        audio.calls = []
        audio.pause = lambda: audio.calls.append("pause")
        audio.resume = lambda: audio.calls.append("resume")
        time.sleep(0.3)
        self.assertEqual(audio.calls[:2], ["pause", "resume"])
        self.assertLessEqual(len(audio.calls), 2 * Player.STALL_RETRIES)   # no lo intenta sin fin

    def test_a_track_that_moves_is_left_alone(self):
        pl = self.pl
        pl.play(self.q[0], self.q, "Lib", 0)
        audio = pl.ctl
        audio.on_position_changed(Ev(audio, "1000"))
        audio.calls = []
        audio.resume = lambda: audio.calls.append("resume")
        time.sleep(0.2)
        self.assertEqual(audio.calls, [])

    def test_paused_stopped_or_changed_tracks_are_left_alone(self):
        pl = self.pl
        pl.play(self.q[0], self.q, "Lib", 0)
        audio = pl.ctl
        pl.toggle_pause()                       # pausado a propósito
        audio.calls = []
        audio.resume = lambda: audio.calls.append("resume")
        time.sleep(0.2)
        self.assertEqual(audio.calls, [])
        pl.stop()
        time.sleep(0.2)
        self.assertEqual(audio.calls, [])

    def test_the_duration_is_asked_to_the_audio_after_a_change(self):
        pl = self.pl
        pl.play(self.q[0], self.q, "Lib", 0)
        audio = pl.ctl
        audio.get_duration = lambda wait_timeout=None: 239000
        audio.on_duration_changed(Ev(audio, "3600000"))     # aviso tardío del tema anterior
        audio.on_position_changed(Ev(audio, "1000"))
        self.assertEqual(pl.duration_ms, 3600000)
        time.sleep(0.2)
        self.assertEqual(pl.duration_ms, 239000)

    def test_skips_from_many_threads_end_on_a_consistent_track(self):
        pl = self.pl
        q = mk_files(30)
        pl.play(q[0], q, "Lib", 0)
        threads = [threading.Thread(target=pl.next) for _ in range(20)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(pl.index, 20)
        self.assertEqual(pl.ctl.src, q[20]["path"])


class VolumeTests(unittest.TestCase):
    def setUp(self):
        fake_flet.Audio.created.clear()
        self.pl = new_player()
        self.q = mk_files(3)

    def test_volume_applies_live_and_to_new_audio(self):
        pl = self.pl
        pl.play(self.q[0], self.q, "Lib", 0)
        pl.set_volume(0.3)
        self.assertAlmostEqual(pl.ctl.volume, 0.3)
        pl.next()
        self.assertEqual(pl.ctl.src, self.q[1]["path"])
        self.assertAlmostEqual(pl.ctl.volume, 0.3)          # se mantiene al cambiar de tema

    def test_mute_remembers_previous(self):
        pl = self.pl
        pl.set_volume(0.4)
        pl.play(self.q[0], self.q, "Lib", 0)
        pl.toggle_mute()
        self.assertEqual(pl.ctl.volume, 0.0); self.assertTrue(pl.muted)
        pl.next()
        self.assertEqual(pl.ctl.volume, 0.0)                # audio nuevo también silenciado
        pl.toggle_mute()
        self.assertAlmostEqual(pl.ctl.volume, 0.4); self.assertFalse(pl.muted)

    def test_slider_to_zero_then_unmute_restores_last(self):
        pl = self.pl
        pl.set_volume(0.7); pl.set_volume(0.0)
        pl.toggle_mute()
        self.assertAlmostEqual(pl.volume, 0.7)

    def test_dragging_from_mute_unmutes(self):
        pl = self.pl
        pl.set_volume(0.5); pl.toggle_mute(); self.assertTrue(pl.muted)
        pl.set_volume(0.25)
        self.assertFalse(pl.muted); self.assertAlmostEqual(pl.volume, 0.25)

    def test_clamp_and_garbage(self):
        pl = self.pl
        pl.set_volume(5); self.assertEqual(pl.volume, 1.0)
        pl.set_volume(-2); self.assertEqual(pl.volume, 0.0)
        pl.set_volume("x"); self.assertEqual(pl.volume, 0.0)

    def test_constructor_receives_volume(self):
        pl = self.pl
        pl.set_volume(0.55)
        pl.play(self.q[0], self.q, "Lib", 0)
        self.assertAlmostEqual(pl.ctl.volume, 0.55)


class PersistenceTests(unittest.TestCase):
    def test_roundtrip_through_json(self):
        pl = new_player()
        pl.set_volume(0.35); pl.cycle_repeat(); pl.cycle_repeat()
        pl.toggle_mute()
        raw = json.load(open(ds.DATA_FILE))
        self.assertEqual(raw["player"], {"volume": 0.0, "last_volume": 0.35, "repeat": "one"})
        ds._cache = None                       # "nueva sesión"
        pl2 = Player(Page())
        self.assertEqual((pl2.volume, pl2.repeat), (0.0, "one"))
        pl2.toggle_mute(); self.assertAlmostEqual(pl2.volume, 0.35)

    def test_old_json_without_key(self):
        reset_store({"theme_mode": "Oscuro", "projects": []})
        pl = Player(Page())
        self.assertEqual((pl.volume, pl.repeat), (1.0, "off"))
        self.assertIn("player", ds.get_data())

    def test_corrupt_values(self):
        for bad in ("hola", {"volume": "x", "repeat": "bucle", "last_volume": None}, {"volume": 9}):
            reset_store({"player": bad})
            pl = Player(Page())
            self.assertIn(pl.repeat, player_mod.REPEAT_MODES)
            self.assertTrue(0.0 <= pl.volume <= 1.0)

    def test_save_error_does_not_break(self):
        pl = new_player()
        real = ds.save_data
        ds.save_data = lambda: (_ for _ in ()).throw(OSError("disco lleno"))
        try:
            pl.set_volume(0.2); pl.cycle_repeat()      # no debe lanzar
        finally:
            ds.save_data = real
        self.assertAlmostEqual(pl.volume, 0.2)


class BarTests(unittest.TestCase):
    def build(self, width):
        pl = new_player(width)
        view = ft.View(controls=["modulo"])
        pl.decorate_view(view, THEME)
        return pl, view

    def test_wide_vs_narrow_layout_and_resize(self):
        pl, _ = self.build(1000)
        def shown(pl):
            ui = pl.ui
            return (ui["wide_box"].visible, ui["wide_info"].visible,
                    ui["narrow_box"].visible, ui["narrow_row"].visible)
        self.assertEqual(shown(pl), (True, True, False, False))
        pl.page.width = 360; pl.page.on_resized(None)
        self.assertEqual(shown(pl), (False, False, True, True))
        pl.page.width = 900; pl.page.on_resized(None)
        self.assertEqual(shown(pl), (True, True, False, False))
        pl2, _ = self.build(360)
        self.assertEqual(shown(pl2), (False, False, True, True))

    def test_narrow_layout_seek_bar_full_width_and_small_volume_on_top(self):
        pl, _ = self.build(360)
        top_row = pl.ui["box"].content.controls[0]
        self.assertIn(pl.ui["narrow_box"], top_row.controls)          # volumen en la primera fila
        self.assertIs(pl.ui["box"].content.controls[1], pl.ui["narrow_row"])  # título y barra debajo
        seek_row = pl.ui["narrow_row"].controls[2]
        self.assertTrue(seek_row.controls[0].expand)                  # la barra ocupa todo el ancho
        self.assertTrue(pl.ui["narrow_box"].controls[2].expand)       # el volumen ocupa solo lo que sobra

    def test_both_copies_of_title_and_seek_stay_in_sync(self):
        pl, _ = self.build(360)
        q = mk_files(2)
        pl.play(q[0], q, "Lib", 0)
        pl.duration_ms, pl.position_ms = 200000, 50000
        pl._apply_position()
        self.assertEqual(len(pl.ui["infos"]), 2)
        for title, sub, slider, clock in pl.ui["infos"]:
            self.assertTrue(title.value)
            self.assertEqual(sub.value, "Lib · 1/2")
            self.assertEqual(slider.value, 50000)
            self.assertEqual(clock.value, "0:50 / 3:20")

    def test_seek_uses_the_slider_that_was_dragged(self):
        pl, _ = self.build(360)
        seen = []
        pl.seek = lambda v: seen.append(v)
        slider = pl.ui["infos"][1][2]
        slider.value = 1234
        slider.on_change_end(Ev(slider))
        self.assertEqual(seen, [1234])

    def test_set_bar_visible_hides_bar_without_stopping_audio(self):
        pl, _ = self.build(1000)
        q = mk_files(2)
        pl.play(q[0], q, "Lib", 0)
        self.assertTrue(pl.ui["box"].visible)
        pl.set_bar_visible(False)
        self.assertFalse(pl.ui["box"].visible)
        self.assertTrue(pl.playing)
        pl.next()                                   # un cambio de tema no la vuelve a mostrar
        self.assertFalse(pl.ui["box"].visible)
        pl.set_bar_visible(True)
        self.assertTrue(pl.ui["box"].visible)

    def test_new_view_starts_with_visible_bar(self):
        pl, _ = self.build(1000)
        pl.set_bar_visible(False)
        pl.decorate_view(ft.View(controls=[]), THEME)
        q = mk_files(1)
        pl.play(q[0], q, "Lib", 0)
        self.assertTrue(pl.ui["box"].visible)

    def test_no_expand_inside_wrapping_row(self):
        pl, _ = self.build(360)
        for box in (pl.ui["wide_box"], pl.ui["narrow_box"], pl.ui["narrow_row"]):
            self.assertFalse(getattr(box, "wrap", False))

    def test_resize_chains_previous_handler(self):
        pl = new_player(1000)
        seen = []
        pl.page.on_resized = lambda e: seen.append(1)
        pl.decorate_view(ft.View(controls=[]), THEME)
        pl.page.on_resized(None)
        self.assertEqual(seen, [1])

    def test_ui_reflects_mode_and_volume(self):
        pl, _ = self.build(1000)
        icons = []
        for _ in range(3):
            pl.cycle_repeat()
            for rep, _m, _v in pl.ui["extras"]:
                self.assertEqual(rep.icon, player_mod._REPEAT_INFO[pl.repeat][0])
                self.assertEqual(rep.tooltip, player_mod._REPEAT_INFO[pl.repeat][1])
            icons.append(pl.ui["extras"][0][0].icon)
        self.assertEqual(icons, ["REPEAT_ON", "REPEAT_ONE_ON", "REPEAT"])
        pl.set_volume(0.0)
        for _r, mute, vol in pl.ui["extras"]:
            self.assertEqual(mute.icon, "VOLUME_OFF"); self.assertEqual(vol.value, 0)
        pl.toggle_mute()
        for _r, mute, vol in pl.ui["extras"]:
            self.assertEqual(mute.icon, "VOLUME_UP"); self.assertEqual(vol.value, 100)

    def test_slider_saves_only_on_release(self):
        pl, _ = self.build(1000)
        saves = []
        real = ds.save_data
        ds.save_data = lambda: saves.append(1)
        try:
            sl = pl.ui["extras"][0][2]
            for v in (10, 20, 30, 40):
                sl.value = v; sl.on_change(Ev(sl))
            self.assertEqual(saves, [])
            sl.on_change_end(Ev(sl))
            self.assertEqual(saves, [1])
        finally:
            ds.save_data = real
        self.assertAlmostEqual(pl.volume, 0.4)
        other = pl.ui["extras"][1][2]
        self.assertEqual(other.value, 40)            # la copia oculta se sincroniza

    def test_bar_hidden_without_track_and_shown_with(self):
        pl, _ = self.build(1000)
        self.assertFalse(pl.ui["box"].visible)
        q = mk_files(2)
        pl.play(q[0], q, "Lib", 0)
        self.assertTrue(pl.ui["box"].visible)
        pl.stop()
        self.assertFalse(pl.ui["box"].visible)



class FakeNative:
    """Lo que el reproductor le pide al audio nativo de Android (modules/native_audio.NativeAudio)."""

    def __init__(self):
        self.calls, self.on_event = [], None

    def __getattr__(self, name):
        if name in ("set_queue", "play", "pause", "stop", "seek", "next", "previous", "set_loop", "set_volume"):
            return lambda *a, **k: self.calls.append((name,) + a)
        raise AttributeError(name)

    def last(self, name):
        return next((c for c in reversed(self.calls) if c[0] == name), None)

    def send(self, name, data):
        self.on_event(name, str(data))


def native_player():
    reset_store()
    page = Page(400)
    page.data["native_audio"] = FakeNative()
    return Player(page), page.data["native_audio"]


class NativeAudioTests(unittest.TestCase):
    """En Android la cola entera va al audio nativo (ADR 0024): sin ft.Audio, y el estado llega por avisos."""

    def setUp(self):
        fake_flet.Audio.created.clear()
        self.pl, self.na = native_player()
        self.q = mk_files(4)

    def test_play_sends_the_whole_queue_and_no_ft_audio(self):
        self.assertTrue(self.pl.play(self.q[1], self.q, "Lib", 1))
        name, tracks, start = self.na.last("set_queue")
        self.assertEqual([t["path"] for t in tracks], [t["path"] for t in self.q])
        self.assertEqual(start, 1)
        self.assertEqual(fake_flet.Audio.created, [])
        self.assertIs(self.pl.ctl, self.na)
        self.assertEqual(self.pl.current_path, self.q[1]["path"])
        self.assertEqual(self.na.last("set_loop"), ("set_loop", "off"))

    def test_the_queue_carries_cover_paths_and_extracts_from_the_start(self):
        """Tarea 3c: cada tema lleva la ruta de su carátula en la caché; se extrae desde el que empieza."""
        seen, jobs = [], []
        with mock.patch.object(cover_art, "extract", lambda path, folder: seen.append(path)), \
                mock.patch.object(player_mod, "_spawn", jobs.append):
            self.pl.play(self.q[2], self.q, "Lib", 2)
            _, tracks, _ = self.na.last("set_queue")
            self.assertEqual(seen, [self.q[2]["path"]])              # el primero, antes de mandar la cola
            jobs[0]()
        self.assertEqual(seen, [self.q[i]["path"] for i in (2, 3, 0, 1)])
        folder = self.pl.covers_dir()
        self.assertEqual([t["art"] for t in tracks], [cover_art.cache_path(t["path"], folder) for t in self.q])

    def test_a_new_queue_stops_the_previous_cover_extraction(self):
        seen, jobs = [], []
        with mock.patch.object(cover_art, "extract", lambda path, folder: seen.append(path)), \
                mock.patch.object(player_mod, "_spawn", jobs.append):
            self.pl.play(self.q[0], self.q, "Lib", 0)
            self.pl.play(self.q[3], self.q, "Lib", 3)
            seen.clear()
            jobs[0]()                                                # la de la primera cola ya no hace nada
            self.assertEqual(seen, [])

    def test_missing_files_are_not_sent_and_indexes_map_back(self):
        os.remove(self.q[1]["path"])
        self.pl.play(self.q[0], self.q, "Lib", 0)
        _, tracks, start = self.na.last("set_queue")
        self.assertEqual([t["path"] for t in tracks], [self.q[i]["path"] for i in (0, 2, 3)])
        self.na.send("index_changed", 1)              # el segundo mandado es el tercero de la cola
        self.assertEqual(self.pl.index, 2)
        self.assertEqual(self.pl.current_path, self.q[2]["path"])

    def test_starting_on_a_missing_file_starts_on_the_next(self):
        os.remove(self.q[1]["path"])
        self.pl.play(self.q[1], self.q, "Lib", 1)
        _, tracks, start = self.na.last("set_queue")
        self.assertEqual(start, 1)                    # el q[2], segundo de los mandados
        self.assertEqual(self.pl.index, 2)

    def test_nothing_playable_returns_false(self):
        for t in self.q:
            os.remove(t["path"])
        self.assertFalse(self.pl.play(self.q[0], self.q, "Lib", 0))
        self.assertIsNone(self.na.last("set_queue"))

    def test_events_update_state(self):
        seen = []
        self.pl.add_listener(lambda: seen.append(self.pl.playing))
        self.pl.play(self.q[0], self.q, "Lib", 0)
        self.na.send("duration_changed", 180000)
        self.na.send("position_changed", 42000)
        self.assertEqual((self.pl.duration_ms, self.pl.position_ms), (180000, 42000))
        self.na.send("state_changed", "paused")
        self.assertFalse(self.pl.playing)
        self.na.send("state_changed", "playing")
        self.assertTrue(self.pl.playing)
        self.na.send("index_changed", 2)              # pasó de tema solo (p. ej. con la pantalla bloqueada)
        self.assertEqual((self.pl.index, self.pl.position_ms, self.pl.duration_ms), (2, 0, 0))
        self.assertTrue(seen)

    def test_end_of_queue_stops_and_removes_the_notification(self):
        self.pl.play(self.q[0], self.q, "Lib", 0)
        self.na.send("state_changed", "completed")
        self.assertIsNone(self.pl.track); self.assertIsNone(self.pl.ctl)
        self.assertIsNotNone(self.na.last("stop"))

    def test_late_events_after_stop_are_ignored(self):
        self.pl.play(self.q[0], self.q, "Lib", 0)
        self.pl.stop()
        self.na.send("index_changed", 2)
        self.na.send("state_changed", "playing")
        self.assertIsNone(self.pl.track); self.assertFalse(self.pl.playing)

    def test_buttons_go_to_the_native_audio(self):
        self.pl.play(self.q[1], self.q, "Lib", 1)
        self.pl.toggle_pause()
        self.assertIsNotNone(self.na.last("pause")); self.assertFalse(self.pl.playing)
        self.pl.toggle_pause()
        self.assertEqual(self.na.calls[-1], ("play",)); self.assertTrue(self.pl.playing)
        self.pl.next()
        self.assertEqual(self.na.calls[-1], ("next",))
        self.pl.position_ms = 1000
        self.pl.prev()
        self.assertEqual(self.na.calls[-1], ("previous",))
        self.pl.position_ms = 8000                    # con el tema avanzado, «anterior» vuelve al principio
        self.pl.prev()
        self.assertEqual(self.na.calls[-1], ("seek", 0))
        self.pl.set_volume(0.4)
        self.assertEqual(self.na.calls[-1], ("set_volume", 0.4))
        self.pl.cycle_repeat()
        self.assertEqual(self.na.last("set_loop"), ("set_loop", "queue"))

    def test_prev_on_the_first_track_restarts_it(self):
        self.pl.play(self.q[0], self.q, "Lib", 0)
        self.pl.position_ms = 500
        self.pl.prev()
        self.assertEqual(self.na.calls[-1], ("seek", 0))

    def test_same_track_toggles_pause_instead_of_reloading(self):
        self.pl.play(self.q[0], self.q, "Lib", 0)
        n = len([c for c in self.na.calls if c[0] == "set_queue"])
        self.pl.play(self.q[0], self.q, "Lib", 0)
        self.assertEqual(len([c for c in self.na.calls if c[0] == "set_queue"]), n)
        self.assertFalse(self.pl.playing)

    def test_bad_event_data_does_not_raise(self):
        self.pl.play(self.q[0], self.q, "Lib", 0)
        self.na.send("index_changed", "x")
        self.na.send("position_changed", None)
        self.assertEqual(self.pl.index, 0)

if __name__ == "__main__":
    unittest.main(verbosity=2)
