import importlib.util
import os
import sys
import tempfile
import threading
import time
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)
TMP = tempfile.mkdtemp()
os.environ["FLET_APP_STORAGE_DATA"] = os.path.join(TMP, "store")

import fake_flet  # noqa: E402
ft = fake_flet.install()

# ---- módulos auxiliares simulados (no se han subido: tracklists, musickeys, ui_helpers, theme) ----
SNACKS, BUTTONS = [], {}


def _stub(name, **attrs):
    m = types.ModuleType(name)
    m.__dict__.update(attrs)
    sys.modules[name] = m
    return m


class Button(fake_flet.Ctl):
    pass


def btn(theme, text, icon, on_click, **kw):
    b = Button(text=text, icon=icon, on_click=on_click, **kw)
    BUTTONS[text] = b
    return b


class Theme(dict):
    def __missing__(self, k):
        return "#123456"


_stub("modules.tracklists", get_playlists=lambda cfg: [], find_playlist=lambda cfg, i: None,
      fmt_hms=lambda s: "0:00", total_duration=lambda t: 0, move_entry=lambda *a: False,
      remove_entry=lambda *a: None)
_stub("modules.musickeys", camelot=lambda k: "8A" if k else "", detect_key=lambda c: "Am")
_stub("modules.theme_manager", get_theme_colors=lambda name="HUB": Theme(mode="Oscuro"))
CLEANUPS = []
_stub("modules.ui_helpers", is_desktop=lambda page: True, open_with_system=lambda *a: None,
      register_cleanup=lambda page, fn: CLEANUPS.append(fn),
      snack=lambda page, msg: SNACKS.append(msg), btn=btn,
      field=lambda theme, hint, **kw: fake_flet.Ctl(hint=hint, **kw),
      build_appbar=lambda *a, **k: fake_flet.Ctl(), form_dialog=lambda *a, **k: None,
      confirm_dialog=lambda *a, **k: None)

from modules import data_store as ds  # noqa: E402
ds.BUNDLED_FILE = ds.DATA_FILE  # sin siembra: las pruebas no leen el artist_os_data.json real
from modules import laselecta as la  # noqa: E402


class Page:
    def __init__(self):
        self.overlay, self.data, self.width = [], {}, 1000
        self.on_resized = None

    def update(self):
        pass


def wait(cond, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.01)
    return False


class AnalysisTests(unittest.TestCase):
    def setUp(self):
        SNACKS.clear(); BUTTONS.clear(); CLEANUPS.clear()
        ds._cache = None
        if os.path.exists(ds.DATA_FILE):
            os.remove(ds.DATA_FILE)
        self.dir = tempfile.mkdtemp(dir=TMP)
        self.names = ["Ana - uno.mp3", "Ana - dos.mp3", "Ana - tres.mp3", "Ana - cuatro.mp3"]
        for n in self.names:
            with open(os.path.join(self.dir, n), "wb") as fh:
                fh.write(b"x")
        ds.get_data()["laselecta"] = {"output_dir": self.dir, "library_dir": self.dir}
        self._orig = (la.analyze_file, la.probe_duration, importlib.util.find_spec)
        self.calls = []

        def fake_analyze(path, hint=0.0):
            self.calls.append(os.path.basename(path))
            return 100 + len(self.calls), "Am"
        la.analyze_file = fake_analyze
        la.probe_duration = lambda p: 200.0
        self.set_librosa(True)

    def tearDown(self):
        la.analyze_file, la.probe_duration, importlib.util.find_spec = self._orig

    def set_librosa(self, present):
        real = self._orig[2]
        importlib.util.find_spec = (lambda n, *a, **k: object() if n == "librosa" else real(n, *a, **k)) \
            if present else (lambda n, *a, **k: None if n == "librosa" else real(n, *a, **k))

    def build(self):
        view = la.build_laselecta_view(Page(), fake_flet.Ctl())
        tabs = view.controls[0].content
        lib_col = tabs.tabs[1].content.content          # Column de la pestaña Biblioteca
        self.col = lib_col.controls
        self.count_text, self.analysis_text, self.analysis_bar = self.col[3], self.col[4], self.col[5]
        BUTTONS["Refrescar"].on_click(None)
        self.assertTrue(wait(lambda: self.count_text.value == f"{len(self.names)} / {len(self.names)} pistas"))
        return view

    def run_analysis(self):
        BUTTONS["Analizar BPM y tonalidad"].on_click(None)
        self.assertTrue(wait(lambda: not la_state_running(self)))

    def test_button_in_library_layout(self):
        self.build()
        first_row = self.col[0]
        self.assertIn(BUTTONS["Analizar BPM y tonalidad"], first_row.controls)
        self.assertIn(BUTTONS["Cancelar"], first_row.controls)
        self.assertTrue(first_row.wrap)                      # en móvil los botones saltan de línea
        self.assertIn(self.analysis_text, self.col); self.assertIn(self.analysis_bar, self.col)

    def test_full_analysis_caches_and_reuses(self):
        self.build()
        self.run_analysis()
        self.assertEqual(len(self.calls), 4)
        self.assertTrue(self.analysis_text.value.startswith("✔ Análisis completado: 4 de 4"))
        cache = ds.get_data()["laselecta"]["analysis"]
        self.assertEqual(len(cache), 4)
        for entry in cache.values():
            self.assertEqual(entry["key"], "Am"); self.assertEqual(entry["duration"], 200.0)
            self.assertGreater(entry["bpm"], 100)
        self.assertFalse(BUTTONS["Cancelar"].visible); self.assertFalse(BUTTONS["Analizar BPM y tonalidad"].disabled)
        self.assertFalse(self.analysis_bar.visible)
        # persistido en el JSON
        import json
        self.assertEqual(len(json.load(open(ds.DATA_FILE))["laselecta"]["analysis"]), 4)
        # Nuevo escaneo: bpm/tonalidad/duración salen de la caché y ya no hay nada pendiente
        BUTTONS["Refrescar"].on_click(None)
        time.sleep(0.2)
        SNACKS.clear()
        BUTTONS["Analizar BPM y tonalidad"].on_click(None)
        self.assertEqual(len(self.calls), 4)
        self.assertTrue(any("ya tienen" in m for m in SNACKS))

    def test_cancel(self):
        self.build()
        gate = threading.Event()

        def slow(path, hint=0.0):
            self.calls.append(path)
            time.sleep(0.15)
            return 120, "Am"
        la.analyze_file = slow
        BUTTONS["Analizar BPM y tonalidad"].on_click(None)
        self.assertTrue(BUTTONS["Analizar BPM y tonalidad"].disabled)    # sin doble lanzamiento
        BUTTONS["Analizar BPM y tonalidad"].on_click(None)
        time.sleep(0.2)
        BUTTONS["Cancelar"].on_click(None)
        self.assertTrue(wait(lambda: not BUTTONS["Cancelar"].visible))
        self.assertTrue(self.analysis_text.value.startswith("Análisis cancelado"))
        self.assertLess(len(self.calls), 4)
        self.assertEqual(len(ds.get_data()["laselecta"]["analysis"]), len(self.calls))
        self.assertFalse(BUTTONS["Analizar BPM y tonalidad"].disabled)

    def test_errors_do_not_stop_the_batch(self):
        self.build()

        def flaky(path, hint=0.0):
            if "dos" in path:
                raise RuntimeError("archivo ilegible")
            return 128, "Cm"
        la.analyze_file = flaky
        self.run_analysis()
        self.assertIn("3 de 4", self.analysis_text.value); self.assertIn("1 con error", self.analysis_text.value)
        self.assertEqual(len(ds.get_data()["laselecta"]["analysis"]), 3)

    def test_zero_bpm_counts_as_error(self):
        self.build()
        la.analyze_file = lambda p, h=0.0: (0, "Am")
        self.run_analysis()
        self.assertIn("0 de 4", self.analysis_text.value)
        self.assertEqual(ds.get_data()["laselecta"]["analysis"], {})

    def test_without_librosa_button_disabled(self):
        self.set_librosa(False)
        self.build()
        b = BUTTONS["Analizar BPM y tonalidad"]
        self.assertTrue(b.disabled); self.assertIn("librosa", b.tooltip)
        b.on_click(None)
        self.assertEqual(self.calls, []); self.assertTrue(any("librosa" in m for m in SNACKS))

    def test_leaving_the_view_stops_worker(self):
        self.build()

        def slow(path, hint=0.0):
            self.calls.append(path); time.sleep(0.1); return 120, "Am"
        la.analyze_file = slow
        BUTTONS["Analizar BPM y tonalidad"].on_click(None)
        time.sleep(0.12)
        for fn in CLEANUPS:
            fn()                                            # equivale a salir de la vista
        time.sleep(0.5)
        self.assertLess(len(self.calls), 4)

    def test_cleanup_removes_player_listener(self):
        page = Page()
        player = la.get_player(page)
        base = len(player.listeners)
        for _ in range(3):                                  # tres visitas a LaSelecta
            CLEANUPS.clear()
            la.build_laselecta_view(page, fake_flet.Ctl())
            self.assertEqual(len(player.listeners), base + 1)
            for fn in CLEANUPS:
                fn()                                        # equivale a salir de la vista
            self.assertEqual(len(player.listeners), base)

    def test_existing_tags_not_overwritten(self):
        view = self.build()
        # simula pistas que ya traen BPM pero no tonalidad (p. ej. leído de etiquetas ID3)
        orig = la.read_track_info

        def with_bpm(path, cfg=None):
            info = orig(path, cfg)
            info["bpm"] = info["bpm"] or "90"
            return info
        la.read_track_info = with_bpm
        try:
            BUTTONS["Refrescar"].on_click(None); time.sleep(0.2)
            self.run_analysis()
        finally:
            la.read_track_info = orig
        for entry in ds.get_data()["laselecta"]["analysis"].values():
            self.assertEqual(entry["bpm"], 90)


class SpotifyDownloadTests(unittest.TestCase):
    """Un enlace de Spotify no se descarga: se enseñan candidatos de YouTube y el usuario elige."""
    INFO = {"title": "Tema", "artist": "Ana", "album": "", "duration": 200}
    ENTRIES = [{"id": "malo", "title": "Ana - Tema (Live)", "duration": 260, "channel": "Fan"},
               {"id": "bueno", "title": "Ana - Tema", "duration": 200, "channel": "Ana - Topic"}]

    def setUp(self):
        SNACKS.clear(); BUTTONS.clear(); CLEANUPS.clear()
        ds._cache = None
        if os.path.exists(ds.DATA_FILE):
            os.remove(ds.DATA_FILE)
        out = tempfile.mkdtemp(dir=TMP)
        ds.get_data()["laselecta"] = {"output_dir": out, "library_dir": out}
        self.downloaded = []
        outer = self

        class FakeYDL:
            def __init__(self, opts):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def download(self, urls):
                outer.downloaded.extend(urls)
        self._ydl = sys.modules.get("yt_dlp")
        sys.modules["yt_dlp"] = types.SimpleNamespace(YoutubeDL=FakeYDL)
        self._find = la.sm.find_candidates
        la.sm.find_candidates = lambda url: (self.INFO, la.sm.rank_candidates(self.INFO, self.ENTRIES))
        view = la.build_laselecta_view(Page(), fake_flet.Ctl())
        col = view.controls[0].content.tabs[0].content.content.controls
        self.url_field = col[0].content
        self.cand_box = col[2]
        self.cand_list = self.cand_box.content.controls[1]
        self.log_list = col[-1].content

    def tearDown(self):
        la.sm.find_candidates = self._find
        if self._ydl is None:
            sys.modules.pop("yt_dlp", None)
        else:
            sys.modules["yt_dlp"] = self._ydl

    def start(self, url):
        self.url_field.value = url
        BUTTONS["INICIAR DESCARGA"].on_click(None)

    def log_text(self):
        return " ".join(c.value for c in self.log_list.controls)

    def test_spotify_link_shows_candidates_and_downloads_nothing(self):
        self.start("https://open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT")
        self.assertTrue(wait(lambda: self.cand_box.visible))
        time.sleep(0.1)
        self.assertEqual(self.downloaded, [])
        self.assertEqual(len(self.cand_list.controls), 2)
        first = self.cand_list.controls[0]
        self.assertEqual(first.title.value, "Ana - Tema")
        self.assertTrue(first.subtitle.value.startswith("Recomendada"))
        self.assertIn("Ana - Topic", first.subtitle.value)
        self.assertFalse(self.cand_list.controls[1].subtitle.value.startswith("Recomendada"))
        self.assertFalse(BUTTONS["INICIAR DESCARGA"].disabled)

    def test_choosing_a_candidate_downloads_that_youtube_video(self):
        self.start("spotify:track:4cOdK2wGLETKBW3PvgPWqT")
        self.assertTrue(wait(lambda: self.cand_box.visible))
        self.cand_list.controls[1].on_click(None)       # el usuario elige el segundo
        self.assertTrue(wait(lambda: self.downloaded))
        self.assertEqual(self.downloaded, ["https://www.youtube.com/watch?v=malo"])
        self.assertFalse(self.cand_box.visible)

    def test_no_confident_match_warns_instead_of_recommending(self):
        la.sm.find_candidates = lambda url: (self.INFO, la.sm.rank_candidates(
            self.INFO, [{"id": "x", "title": "Ana - Tema", "duration": 400, "channel": "Fan"}]))
        self.start("https://open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT")
        self.assertTrue(wait(lambda: self.cand_box.visible))
        self.assertIn("Ninguna coincide", self.cand_box.content.controls[0].value)
        self.assertFalse(self.cand_list.controls[0].subtitle.value.startswith("Recomendada"))

    def test_spotify_errors_are_logged_and_button_recovers(self):
        def fail(url):
            raise ValueError("Solo se admiten enlaces de una canción de Spotify")
        la.sm.find_candidates = fail
        self.start("https://open.spotify.com/album/5Z9iiGl2FcIfa3BMiv6OIw")
        self.assertTrue(wait(lambda: "Solo se admiten" in self.log_text()))
        self.assertTrue(wait(lambda: not BUTTONS["INICIAR DESCARGA"].disabled))
        self.assertFalse(self.cand_box.visible)
        self.assertEqual(self.downloaded, [])

    def test_youtube_link_still_downloads_directly(self):
        self.start("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
        self.assertTrue(wait(lambda: self.downloaded))
        self.assertEqual(self.downloaded, ["https://www.youtube.com/watch?v=dQw4w9WgXcQ"])
        self.assertFalse(self.cand_box.visible)


def la_state_running(test):
    b = BUTTONS["Analizar BPM y tonalidad"]
    return bool(b.disabled or BUTTONS["Cancelar"].visible)


if __name__ == "__main__":
    unittest.main(verbosity=2)
