import copy
import importlib.util
import os
import shutil
import sys
import tempfile
import threading
import time
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)
TMP = tempfile.mkdtemp()
os.environ["FLET_APP_STORAGE_DATA"] = os.path.join(TMP, "store")

import fake_flet  # noqa: E402
ft = fake_flet.install()
# Las tracklists reales leen las opciones de los desplegables, así que necesitan su clave.
ft.dropdown = types.SimpleNamespace(
    Option=lambda key=None, text=None, **kw: fake_flet.Ctl(key=key, text=text, **kw))

# ---- módulos auxiliares simulados (musickeys, ui_helpers, theme); las tracklists son las reales ----
SNACKS, BUTTONS, DIALOGS = [], {}, []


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


GIG_BUTTONS = {}


def gig_btn(theme, text, icon, on_click, **kw):
    """Los de Gig Sync van aparte: su «Cancelar» taparía al del análisis."""
    GIG_BUTTONS[text] = Button(text=text, icon=icon, on_click=on_click, **kw)
    return GIG_BUTTONS[text]


class Theme(dict):
    def __missing__(self, k):
        return "#123456"


_stub("modules.musickeys", camelot=lambda k: "8A" if k else "", detect_key=lambda c: "Am")
_stub("modules.theme_manager", get_theme_colors=lambda name="HUB": Theme(mode="Oscuro"))
CLEANUPS = []
_stub("modules.ui_helpers", is_desktop=lambda page: True, open_with_system=lambda *a: None,
      register_cleanup=lambda page, fn: CLEANUPS.append(fn),
      snack=lambda page, msg: SNACKS.append(msg), btn=btn,
      field=lambda theme, hint, **kw: fake_flet.Ctl(hint=hint, **kw),
      fmt_time=lambda s: "%d:%02d" % divmod(int(s or 0), 60),
      build_appbar=lambda *a, **k: fake_flet.Ctl(),
      form_dialog=lambda page, theme, title, controls, *a, **k: DIALOGS.append((title, controls)),
      confirm_dialog=lambda *a, **k: None)

ft.PermissionType = types.SimpleNamespace(AUDIO="AUDIO", VIDEOS="VIDEOS")
from test_media_access import Handler  # noqa: E402
from modules import data_store as ds  # noqa: E402
ds.BUNDLED_FILE = ds.DATA_FILE  # sin siembra: las pruebas no leen el artist_os_data.json real
from modules import laselecta as la  # noqa: E402
la.gig_sync.btn = gig_btn


class Page:
    def __init__(self):
        self.overlay, self.data, self.width = [], {}, 1000
        self.on_resized = None

    def update(self):
        pass

    def close(self, ctl):
        pass


def row_path(row):
    """La ruta de la ficha de una fila de la Biblioteca (la fila guarda su id en `data`)."""
    return next(t["path"] for t in la.catalog.tracks() if t["id"] == row.data)


def walk_all(ctl):
    yield ctl
    for name in ("content", "controls"):
        child = ctl.__dict__.get(name) if isinstance(ctl, fake_flet.Ctl) else None
        for c in (child if isinstance(child, list) else [child]):
            if isinstance(c, fake_flet.Ctl):
                yield from walk_all(c)


def wait(cond, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.01)
    return False


class LaSelectaCase(unittest.TestCase):
    """Cada prueba con su propio catálogo (tarea 10: la biblioteca y las tracklists viven en él)."""

    def setUp(self):
        # Sin close_all: cerraría conexiones que aún usan los hilos de la prueba anterior (descargas,
        # escaneos). Al cambiar de carpeta, catalog.connection() abre otras.
        wait(lambda: not la.library_scan.is_running())      # el escaneo de la prueba anterior
        patcher = mock.patch.object(ds, "BASE_DIR", tempfile.mkdtemp(dir=TMP))
        patcher.start()
        self.addCleanup(patcher.stop)
        # En Android la carpeta de los beats sincronizados entra en la Biblioteca: que no sea la de Documentos
        music = mock.patch.object(ds, "MUSIC_DIR", os.path.join(ds.BASE_DIR, "Proyectos"))
        music.start()
        self.addCleanup(music.stop)
        self.addCleanup(wait, lambda: not la.library_scan.is_running())
        self.addCleanup(leave_views)


def leave_views():
    """Como salir de la vista: lo que siga en marcha de esta prueba ya no toca la pantalla."""
    for fn in list(CLEANUPS):
        try:
            fn()
        except Exception:
            pass


class AnalysisTests(LaSelectaCase):
    def setUp(self):
        super().setUp()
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

    def analysed(self):
        return [t for t in la.catalog.tracks() if t["bpm"]]

    def set_librosa(self, present):
        real = self._orig[2]
        importlib.util.find_spec = (lambda n, *a, **k: object() if n == "librosa" else real(n, *a, **k)) \
            if present else (lambda n, *a, **k: None if n == "librosa" else real(n, *a, **k))

    def build(self):
        self.page = Page()
        view = la.build_laselecta_view(self.page, fake_flet.Ctl())
        tabs = view.controls[0].content
        lib_col = tabs.tabs[la.TAB_LIBRARY].content.content          # Column de la pestaña Biblioteca
        self.col = lib_col.controls
        self.count_text, self.analysis_text, self.analysis_bar = self.col[2], self.col[3], self.col[4]
        BUTTONS["Refrescar"].on_click(None)
        self.assertTrue(wait(lambda: self.count_text.value == f"{len(self.names)} / {len(self.names)} pistas"))
        return view

    def run_analysis(self):
        BUTTONS["Analizar BPM y tonalidad"].on_click(None)
        self.assertTrue(wait(lambda: not la_state_running(self)))

    def test_button_in_library_layout(self):
        self.build()
        first_row = self.col[0].controls[0].content    # en PC, los botones van encima del buscador
        self.assertIn(BUTTONS["Analizar BPM y tonalidad"], first_row.controls)
        self.assertIn(BUTTONS["Cancelar"], first_row.controls)
        self.assertTrue(first_row.wrap)                      # en móvil los botones saltan de línea
        self.assertIn(self.analysis_text, self.col); self.assertIn(self.analysis_bar, self.col)

    def test_buttons_fold_behind_actions_on_a_phone(self):
        """En el móvil los botones se pliegan tras «Acciones», debajo del buscador; en PC siguen a la vista."""
        self.build()
        top = self.col[0]
        actions = top.controls[0]
        toolbar = top.controls[1]
        self.assertIn(BUTTONS["Refrescar"], actions.content.controls)
        fold = toolbar.controls[-1]
        self.assertEqual(fold.text, "Acciones")
        self.assertTrue(actions.visible); self.assertFalse(fold.visible)
        self.page.width = 400
        self.page.on_resized(None)
        self.assertEqual(top.controls[:2], [toolbar, actions])   # buscador primero, botones debajo
        self.assertTrue(fold.visible); self.assertFalse(actions.visible)
        fold.on_click(None)
        self.assertTrue(actions.visible)
        fold.on_click(None)
        self.assertFalse(actions.visible)
        self.page.width = 1000
        self.page.on_resized(None)
        self.assertEqual(top.controls[0], actions); self.assertTrue(actions.visible); self.assertFalse(fold.visible)

    def test_full_analysis_caches_and_reuses(self):
        self.build()
        self.run_analysis()
        self.assertEqual(len(self.calls), 4)
        self.assertTrue(self.analysis_text.value.startswith("✔ Análisis completado: 4 de 4"))
        analysed = self.analysed()
        self.assertEqual(len(analysed), 4)
        for track in analysed:                                     # en la ficha del catálogo (tarea 10)
            self.assertEqual(track["musical_key"], "Am"); self.assertEqual(track["duration"], 200.0)
            self.assertGreater(track["bpm"], 100)
            self.assertEqual(set(track["manual_fields"]), {"bpm", "musical_key", "duration"})   # un escaneo no lo pisa
        self.assertFalse(BUTTONS["Cancelar"].visible); self.assertFalse(BUTTONS["Analizar BPM y tonalidad"].disabled)
        self.assertFalse(self.analysis_bar.visible)
        self.assertNotIn("analysis", ds.get_data()["laselecta"])   # el JSON ya no se toca ni se amplía
        for n in self.names:                                       # ni los archivos (tarea 14)
            with open(os.path.join(self.dir, n), "rb") as fh:
                self.assertEqual(fh.read(), b"x")
        # Nuevo escaneo: bpm/tonalidad/duración siguen en la ficha y ya no hay nada pendiente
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
        self.assertTrue(wait(lambda: len(self.analysed()) == len(self.calls)))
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
        self.assertEqual(len(self.analysed()), 3)

    def test_zero_bpm_counts_as_error(self):
        self.build()
        la.analyze_file = lambda p, h=0.0: (0, "Am")
        self.run_analysis()
        self.assertIn("0 de 4", self.analysis_text.value)
        self.assertEqual(self.analysed(), [])

    def test_without_librosa_button_disabled(self):
        self.set_librosa(False)
        self.build()
        b = BUTTONS["Analizar BPM y tonalidad"]
        self.assertTrue(b.disabled); self.assertIn("librosa", b.tooltip)
        self.assertFalse(b.visible)                          # en el APK no se enseña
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
        self.build()
        # pistas que ya traen BPM pero no tonalidad (p. ej. leído de etiquetas ID3 al escanear)
        for track in la.catalog.tracks():
            la.catalog.save_scanned(track["folder_id"], changed=[(track["id"], dict(track, bpm=90))])
        BUTTONS["Refrescar"].on_click(None)
        self.assertTrue(wait(lambda: all(t["bpm"] == "90" for t in self.view_tracks())))
        self.run_analysis()
        self.assertEqual(len(self.calls), 4)                       # solo faltaba la tonalidad
        for track in la.catalog.tracks():
            self.assertEqual((track["bpm"], track["musical_key"]), (90, "Am"))

    def view_tracks(self):
        rows = self.col[-1].controls
        # En PC el BPM va en su columna («90»); en móvil, en una etiqueta («90 BPM»)
        return [{"bpm": "90"} if any(str(getattr(c, "value", "")) in ("90", "90 BPM") for c in walk_all(r))
                else {"bpm": ""}
                for r in rows]


class SpotifyDownloadTests(LaSelectaCase):
    """Un enlace de Spotify no se descarga: se enseñan candidatos de YouTube y el usuario elige."""
    INFO = {"title": "Tema", "artist": "Ana", "album": "", "duration": 200}
    ENTRIES = [{"id": "malo", "title": "Ana - Tema (Live)", "duration": 260, "channel": "Fan"},
               {"id": "bueno", "title": "Ana - Tema", "duration": 200, "channel": "Ana - Topic"}]

    def setUp(self):
        super().setUp()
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
        self.sm = la.downloads.sm
        self._find = self.sm.find_candidates
        self.sm.find_candidates = lambda url: (self.INFO, self.sm.rank_candidates(self.INFO, self.ENTRIES))
        view = la.build_laselecta_view(Page(), fake_flet.Ctl())
        col = view.controls[0].content.tabs[la.TAB_DOWNLOADS].content.content.controls
        self.url_field = col[0].content
        self.cand_box = col[2]
        self.cand_list = self.cand_box.content.controls[1]
        self.log_list = col[-1].content

    def tearDown(self):
        self.sm.find_candidates = self._find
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
        self.sm.find_candidates = lambda url: (self.INFO, self.sm.rank_candidates(
            self.INFO, [{"id": "x", "title": "Ana - Tema", "duration": 400, "channel": "Fan"}]))
        self.start("https://open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT")
        self.assertTrue(wait(lambda: self.cand_box.visible))
        self.assertIn("Ninguna coincide", self.cand_box.content.controls[0].value)
        self.assertFalse(self.cand_list.controls[0].subtitle.value.startswith("Recomendada"))

    def test_spotify_errors_are_logged_and_button_recovers(self):
        def fail(url):
            raise ValueError("Solo se admiten enlaces de una canción de Spotify")
        self.sm.find_candidates = fail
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


class DownloadWiringTests(LaSelectaCase):
    """La biblioteca se reescanea al terminar una descarga solo si cae en su carpeta."""

    def setUp(self):
        super().setUp()
        SNACKS.clear(); BUTTONS.clear(); CLEANUPS.clear()
        ds._cache = None
        if os.path.exists(ds.DATA_FILE):
            os.remove(ds.DATA_FILE)
        self.out = tempfile.mkdtemp(dir=TMP)
        self.leave_first = False
        test = self

        class FakeYDL:
            def __init__(self, opts):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def download(self, urls):
                if test.leave_first:
                    for fn in CLEANUPS:
                        fn()                                # equivale a salir de la vista
                with open(os.path.join(test.out, "Ana - nuevo.mp3"), "wb") as fh:
                    fh.write(b"x")
        patcher = mock.patch.dict(sys.modules, {"yt_dlp": types.SimpleNamespace(YoutubeDL=FakeYDL)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def download(self, library):
        ds.get_data()["laselecta"] = {"output_dir": self.out, "library_dir": library}
        view = la.build_laselecta_view(Page(), fake_flet.Ctl())
        tabs = view.controls[0].content.tabs
        downloads_col = tabs[la.TAB_DOWNLOADS].content.content.controls
        count_text = tabs[la.TAB_LIBRARY].content.content.controls[2]
        # La biblioteca se escanea al abrir: se espera a ese primer escaneo antes de descargar.
        self.assertTrue(wait(lambda: count_text.value == "0 / 0 pistas"), count_text.value)
        downloads_col[0].content.value = "https://www.youtube.com/watch?v=inventado"
        BUTTONS["INICIAR DESCARGA"].on_click(None)
        log_list = downloads_col[-1].content
        self.assertTrue(wait(lambda: any("completada" in c.value for c in log_list.controls)))
        return count_text

    def test_a_download_into_the_library_folder_shows_up(self):
        count_text = self.download(library=self.out)
        self.assertTrue(wait(lambda: count_text.value == "1 / 1 pistas"), count_text.value)

    def test_a_download_while_a_scan_is_running_waits_and_then_rescans(self):
        """Si el escaneo en marcha ya pasó por la carpeta, saltarse el nuevo dejaría la descarga sin ver."""
        real = la.library_scan.is_running
        busy = iter([True, True, True])
        with mock.patch.object(la.library_scan, "is_running", lambda: next(busy, None) or real()):
            count_text = self.download(library=self.out)
            self.assertTrue(wait(lambda: count_text.value == "1 / 1 pistas"), count_text.value)

    def test_a_download_into_another_folder_does_not_rescan(self):
        count_text = self.download(library=tempfile.mkdtemp(dir=TMP))
        time.sleep(0.3)
        self.assertEqual(count_text.value, "0 / 0 pistas")

    def test_after_leaving_the_view_nothing_is_rescanned(self):
        self.leave_first = True
        count_text = self.download(library=self.out)
        time.sleep(0.3)
        self.assertEqual(count_text.value, "0 / 0 pistas")

    def test_the_output_folder_is_chosen_with_the_shared_picker(self):
        ds.get_data()["laselecta"] = {"output_dir": self.out, "library_dir": self.out}
        other, asked = tempfile.mkdtemp(dir=TMP), []
        picker = fake_flet.Ctl(get_directory_path=lambda **kw: asked.append(kw))
        la.build_laselecta_view(Page(), picker)
        BUTTONS["Carpeta de salida"].on_click(None)
        self.assertEqual(asked, [{"dialog_title": "Carpeta de salida de las descargas"}])
        picker.on_result(types.SimpleNamespace(path=None, files=None))      # se cierra sin elegir
        self.assertEqual(ds.get_data()["laselecta"]["output_dir"], self.out)
        picker.on_result(types.SimpleNamespace(path=other, files=None))
        cfg = ds.get_data()["laselecta"]
        self.assertEqual((cfg["output_dir"], cfg["library_dir"]), (other, self.out))

    def test_a_new_view_takes_over_a_download_that_is_still_running(self):
        ds.get_data()["laselecta"] = {"output_dir": self.out, "library_dir": self.out}
        jobs = []
        with mock.patch.object(la.downloads, "_spawn", jobs.append), \
                mock.patch.dict(la.downloads._DL, {"running": False, "cancel": False, "viewer": None}):
            first = la.build_laselecta_view(Page(), fake_flet.Ctl())
            first.controls[0].content.tabs[la.TAB_DOWNLOADS].content.content.controls[0].content.value = \
                "https://www.youtube.com/watch?v=inventado"
            BUTTONS["INICIAR DESCARGA"].on_click(None)
            for fn in CLEANUPS:
                fn()
            second = la.build_laselecta_view(Page(), fake_flet.Ctl())
            self.assertTrue(BUTTONS["INICIAR DESCARGA"].disabled)       # ya es el de la vista nueva
            jobs.pop()()
            column = second.controls[0].content.tabs[la.TAB_DOWNLOADS].content.content.controls
            self.assertTrue(any("completada" in c.value for c in column[-1].content.controls))
            count_text = second.controls[0].content.tabs[la.TAB_LIBRARY].content.content.controls[2]
            self.assertTrue(wait(lambda: count_text.value == "1 / 1 pistas"), count_text.value)


class TabOrderTests(LaSelectaCase):
    """Descargas va la última, para poder quitarla sin mover las demás, y LaSelecta abre en Biblioteca."""

    def setUp(self):
        super().setUp()
        SNACKS.clear(); BUTTONS.clear(); CLEANUPS.clear()
        ds._cache = None
        if os.path.exists(ds.DATA_FILE):
            os.remove(ds.DATA_FILE)
        music = tempfile.mkdtemp(dir=TMP)
        with open(os.path.join(music, "Ana - uno.mp3"), "wb") as fh:
            fh.write(b"x")
        ds.get_data()["laselecta"] = {"output_dir": music, "library_dir": music}
        patcher = mock.patch.dict(ds.STATE, clear=False)
        patcher.start()
        self.addCleanup(patcher.stop)
        ds.STATE.pop("laselecta_tab", None)
        ds.STATE.pop("restore_view", None)

    def build(self):
        self.tabs = la.build_laselecta_view(Page(), fake_flet.Ctl()).controls[0].content
        self.count_text = self.tabs.tabs[la.TAB_LIBRARY].content.content.controls[2]

    def test_the_order(self):
        self.build()
        self.assertEqual([t.text for t in self.tabs.tabs], ["Biblioteca", "Tracklist", "Gig Sync", "Descargas"])
        self.assertEqual((la.TAB_LIBRARY, la.TAB_DOWNLOADS), (0, len(self.tabs.tabs) - 1))

    def test_it_opens_on_the_library_and_loads_it_without_touching_anything(self):
        ds.STATE["laselecta_tab"] = la.TAB_DOWNLOADS        # recordada, pero se viene del Hub
        self.build()
        self.assertEqual(self.tabs.selected_index, la.TAB_LIBRARY)
        self.assertTrue(wait(lambda: self.count_text.value == "1 / 1 pistas"), self.count_text.value)

    def test_coming_back_from_settings_returns_to_downloads_without_scanning(self):
        ds.STATE.update(restore_view="/laselecta", laselecta_tab=la.TAB_DOWNLOADS)
        self.build()
        self.assertEqual(self.tabs.selected_index, la.TAB_DOWNLOADS)
        time.sleep(0.2)
        self.assertEqual(self.count_text.value, "")
        self.tabs.on_change(types.SimpleNamespace(control=types.SimpleNamespace(selected_index=la.TAB_LIBRARY)))
        self.assertTrue(wait(lambda: self.count_text.value == "1 / 1 pistas"), self.count_text.value)

    def test_a_remembered_tab_that_does_not_exist_opens_the_library(self):
        ds.STATE.update(restore_view="/laselecta", laselecta_tab=9)
        self.build()
        self.assertEqual(self.tabs.selected_index, la.TAB_LIBRARY)


def texts(control):
    """Todos los textos que hay dentro de un control simulado, en orden."""
    found = [control.value] if isinstance(getattr(control, "value", None), str) else []
    content = getattr(control, "content", None)
    for child in list(getattr(control, "controls", None) or []) + ([content] if content is not None else []):
        found += texts(child)
    return found


def texts_of_pills(list_view):
    """El texto de la etiqueta de estado de cada fila de Gig Sync."""
    return [row.content.controls[1].content.value for row in list_view.controls]


class UnknownMetaTests(LaSelectaCase):
    """Artista o álbum desconocidos: vacíos en los datos; la palabra solo se ve en pantalla."""

    def setUp(self):
        super().setUp()
        SNACKS.clear(); BUTTONS.clear(); CLEANUPS.clear(); DIALOGS.clear()
        ds._cache = None
        if os.path.exists(ds.DATA_FILE):
            os.remove(ds.DATA_FILE)
        self.dir = tempfile.mkdtemp(dir=TMP)
        self.files = {}
        for name in ("zeta.mp3", "Ana - uno.mp3", "Desconocido - viejo.mp3"):
            self.files[name] = os.path.join(self.dir, name)
            with open(self.files[name], "wb") as fh:
                fh.write(b"x")

    def playlist(self, *entries):
        ds.get_data()["laselecta"] = {
            "output_dir": self.dir, "library_dir": self.dir, "active_playlist": "pl",
            "playlists": [{"id": "pl", "name": "Set", "tracks": list(entries)}]}

    def build(self):
        view = la.build_laselecta_view(Page(), fake_flet.Ctl())
        self.tabs = view.controls[0].content
        self.library = self.tabs.tabs[la.TAB_LIBRARY].content.content.controls
        self.tracklist = self.tabs.tabs[la.TAB_TRACKLIST].content.content.controls
        self.sync = self.tabs.tabs[la.TAB_GIG].content.content.controls
        return view

    def build_without_scanning(self):
        """LaSelecta abre en Biblioteca, que escanea en otro hilo. Para ver lo guardado, sin carreras, se
        abre como al volver de Ajustes a Descargas, que no escanea nada."""
        with mock.patch.dict(ds.STATE, {"restore_view": "/laselecta", "laselecta_tab": la.TAB_DOWNLOADS}):
            self.build()
        self.assertEqual(self.library[2].value, "")

    def open_tab(self, index):
        self.tabs.on_change(types.SimpleNamespace(control=types.SimpleNamespace(selected_index=index)))

    def scan(self):
        BUTTONS["Refrescar"].on_click(None)
        self.assertTrue(wait(lambda: self.library[2].value == "3 / 3 pistas"))

    def test_gig_sync_ensena_el_texto_traducido(self):
        self.playlist({"path": self.files["zeta.mp3"], "title": "zeta", "artist": "", "album": ""})
        ds.get_data()["laselecta"]["sync_dest_dir"] = tempfile.mkdtemp(dir=TMP)
        self.build()
        self.open_tab(la.TAB_GIG)
        self.assertIn("Desconocido · zeta.mp3", texts(self.sync[-1]))

    def test_gig_sync_conectado_elige_destino_y_copia(self):
        self.playlist({"path": self.files["Ana - uno.mp3"], "title": "uno", "artist": "Ana", "album": ""})
        picker = fake_flet.Ctl(get_directory_path=lambda **kw: None)
        view = la.build_laselecta_view(Page(), picker)
        sync = view.controls[0].content.tabs[la.TAB_GIG].content.content.controls
        dest = tempfile.mkdtemp(dir=TMP)
        GIG_BUTTONS["Destino USB / Disco"].on_click(None)
        picker.on_result(types.SimpleNamespace(path=dest))
        self.assertEqual(ds.get_data()["laselecta"]["sync_dest_dir"], dest)
        self.assertIn("Falta en el destino", texts_of_pills(sync[-1]))
        original = la.gig_sync._spawn
        la.gig_sync._spawn = lambda fn: fn()
        try:
            GIG_BUTTONS["Sincronizar tracklist"].on_click(None)
        finally:
            la.gig_sync._spawn = original
        self.assertIn("Ana - uno.mp3", os.listdir(dest))
        self.assertIn("✔ Copiado", texts_of_pills(sync[-1]))
        self.assertIn(la.gig_sync.GigSyncTab.close,          # salir de la vista cancela la copia
                      [getattr(fn, "__func__", None) for fn in CLEANUPS])

    def test_leer_un_archivo_sin_datos(self):
        for name in ("zeta.mp3", "Desconocido - viejo.mp3"):
            info = la.read_track_info(self.files[name])
            self.assertEqual((info["artist"], info["album"]), ("", ""), name)
        self.assertEqual(la.read_track_info(self.files["Ana - uno.mp3"])["artist"], "Ana")

    def test_sin_artista_va_al_final_en_los_dos_sentidos(self):
        tracks = [la.read_track_info(p) for p in self.files.values()]
        for ascending in (True, False):
            ordered = la.sort_tracks(tracks, "artist", ascending)
            self.assertEqual(ordered[0]["artist"], "Ana")
            self.assertEqual([t["artist"] for t in ordered[1:]], ["", ""])

    def test_la_biblioteca_ensena_el_texto_traducido(self):
        self.playlist()
        self.build()
        self.scan()
        rows = [texts(row) for row in self.library[-1].controls]
        by_title = {r[0]: r[1] for r in rows}
        self.assertEqual(by_title, {"uno": "Ana", "viejo": "Desconocido", "zeta": "Desconocido"})

    def test_anadir_temas_sin_artista_pone_solo_el_titulo(self):
        self.playlist()
        self.build()
        self.scan()
        BUTTONS["Añadir temas"].on_click(None)
        box = DIALOGS[-1][1][2]                         # Container con la lista de casillas
        self.assertEqual([c.label for c in box.content.controls], ["Ana — uno", "viejo", "zeta"])

    def test_tracklist_antigua_se_ve_igual_y_no_se_reescribe(self):
        entry = {"path": self.files["zeta.mp3"], "title": "zeta", "artist": "Desconocido",
                 "album": "Desconocido", "genre": "", "duration": 0.0, "bpm": "", "key": ""}
        self.playlist(entry)
        self.build_without_scanning()
        shown = texts(self.tracklist[-1])
        self.assertIn("Desconocido", shown)
        self.assertEqual(entry["artist"], "Desconocido")          # lo guardado queda como estaba

    def test_en_la_tracklist_manda_la_biblioteca(self):
        entry = {"path": ds.to_stored_path(self.files["zeta.mp3"]), "title": "zeta",
                 "artist": "Nombre antiguo", "album": "", "genre": "", "duration": 0.0, "bpm": "", "key": ""}
        self.playlist(entry)
        self.build_without_scanning()
        self.assertIn("Nombre antiguo", texts(self.tracklist[-1]))     # sin escanear: lo guardado
        self.scan()
        self.open_tab(la.TAB_TRACKLIST)
        self.assertNotIn("Nombre antiguo", texts(self.tracklist[-1]))
        self.assertIn("Desconocido", texts(self.tracklist[-1]))


class MissingOriginalTests(LaSelectaCase):
    """Un original que falta, en la pantalla entera: se dice que falta y se puede buscar."""

    def setUp(self):
        super().setUp()
        SNACKS.clear(); BUTTONS.clear(); GIG_BUTTONS.clear(); CLEANUPS.clear()
        ds._cache = None
        if os.path.exists(ds.DATA_FILE):
            os.remove(ds.DATA_FILE)
        self.addCleanup(shutil.rmtree, ds.MUSIC_DIR, True)
        self.library = tempfile.mkdtemp(dir=TMP)
        self.dest = tempfile.mkdtemp(dir=TMP)
        # Hay otro archivo que se llama igual dentro de Proyectos/: no debe usarse sin preguntar.
        self.other = os.path.join(ds.MUSIC_DIR, "OtraCarpeta", "tema.mp3")
        os.makedirs(os.path.dirname(self.other))
        with open(self.other, "wb") as fh:
            fh.write(b"x")
        self.entry = {"path": "Album/tema.mp3", "title": "tema", "artist": "Ana", "album": "",
                      "genre": "", "duration": 0.0, "bpm": "95", "key": "Am"}
        ds.get_data()["laselecta"] = {
            "output_dir": self.library, "library_dir": self.library, "sync_dest_dir": self.dest,
            "active_playlist": "pl", "playlists": [{"id": "pl", "name": "Set", "tracks": [self.entry]}]}
        ft.FilePickerFileType = fake_flet._Names()
        self.asked = []
        self.picker = fake_flet.Ctl(pick_files=lambda **kw: self.asked.append(kw))
        self.dialogs = []
        page = Page()
        page.open, page.close = self.dialogs.append, self.dialogs.remove
        patches = [mock.patch.object(la.relocate, "_spawn", lambda fn: fn()),
                   mock.patch.object(la.relocate, "btn", lambda theme, text, icon, on_click, **kw:
                                     fake_flet.Ctl(text=text, on_click=on_click, **kw)),
                   mock.patch.object(la.relocate, "snack", lambda page, msg: SNACKS.append(msg))]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.page = page
        self.build_view()

    def build_view(self):
        view = la.build_laselecta_view(self.page, self.picker)
        tabs = self.tabs = view.controls[0].content
        self.tracklist = tabs.tabs[la.TAB_TRACKLIST].content.content.controls
        self.sync = tabs.tabs[la.TAB_GIG].content.content.controls
        tabs.on_change(types.SimpleNamespace(control=types.SimpleNamespace(selected_index=la.TAB_GIG)))

    def saved(self, index=0):
        """La entrada tal como está guardada en el catálogo (tarea 10: el JSON ya no cambia)."""
        return la.tl.catalog_load()["playlists"][0]["tracks"][index]

    def find_button(self, row_column):
        return next((c for c in row_column.controls if c.text == "Buscar archivo"), None)

    def tracklist_button(self):
        # Cada fila es DragTarget → Container → Row (asa, número, reproducir, datos…), desde la tarea 18.
        return self.find_button(self.tracklist[-1].controls[0].content.content.controls[3])

    def gig_button(self):
        return self.find_button(self.sync[-1].controls[0].content.controls[0])

    def press(self, label):
        next(a for a in self.dialogs[-1].actions if a.text == label).on_click(None)

    def test_las_dos_pantallas_dicen_que_falta(self):
        self.assertTrue(ds.resolve_path(self.entry["path"]))      # por nombre sí aparecería
        self.assertIn("⚠️ Archivo no encontrado", texts(self.tracklist[-1]))
        self.assertEqual(texts_of_pills(self.sync[-1]), ["Original no encontrado"])
        self.assertIsNotNone(self.tracklist_button())
        self.assertIsNotNone(self.gig_button())

    def test_desde_gig_sync_confirmar_arregla_las_dos(self):
        self.gig_button().on_click(None)
        candidate = self.dialogs[-1].content.controls[3].controls[0]
        self.assertEqual(candidate.content.value, self.other)
        candidate.on_click(None)
        self.assertEqual(self.saved()["path"], "Album/tema.mp3")     # aún sin confirmar
        self.press("Usar este archivo")
        self.assertEqual(self.saved()["path"], "OtraCarpeta/tema.mp3")
        self.assertEqual(self.saved()["bpm"], "95")
        self.assertNotIn("⚠️ Archivo no encontrado", texts(self.tracklist[-1]))
        self.assertEqual(texts_of_pills(self.sync[-1]), ["Falta en el destino"])
        self.assertIsNone(self.tracklist_button())
        self.assertIsNone(self.gig_button())
        self.assertEqual(ds.get_data()["laselecta"]["playlists"][0]["tracks"][0]["path"], "Album/tema.mp3")

    def test_desde_tracklist_con_el_selector(self):
        new = os.path.join(self.library, "otro nombre.flac")
        with open(new, "wb") as fh:
            fh.write(b"x")
        self.tracklist_button().on_click(None)
        self.press("Elegir otro archivo…")
        self.assertEqual(self.asked[0]["file_type"], "CUSTOM")
        self.assertIn("flac", self.asked[0]["allowed_extensions"])
        self.picker.on_result(types.SimpleNamespace(path=None, files=None))     # se cierra el selector
        self.assertEqual(len(self.dialogs), 1)
        self.picker.on_result(types.SimpleNamespace(path=None, files=[types.SimpleNamespace(path=new)]))
        self.press("Usar este archivo")
        self.assertEqual(self.saved()["path"], ds.to_stored_path(new))
        self.assertEqual((self.saved()["title"], self.saved()["bpm"]), ("otro nombre", ""))
        self.assertIsNone(self.tracklist_button())

    def test_buscar_todos_desde_tracklist_y_con_otra_carpeta(self):
        disk = tempfile.mkdtemp(dir=TMP)
        far = os.path.join(disk, "lejos.mp3")
        with open(far, "wb") as fh:
            fh.write(b"x")
        tracks = ds.get_data()["laselecta"]["playlists"][0]["tracks"]
        tracks.append(dict(self.entry, path="Album/lejos.mp3"))
        # Con dos entradas desde el principio: un catálogo nuevo, que las importa al abrir.
        patcher = mock.patch.object(ds, "BASE_DIR", tempfile.mkdtemp(dir=TMP))
        patcher.start()
        self.addCleanup(patcher.stop)
        BUTTONS.clear(); GIG_BUTTONS.clear()
        self.build_view()
        self.picker.get_directory_path = lambda **kw: self.asked.append(kw)
        button = BUTTONS["Buscar todos los que faltan (0)"]
        gig_button = GIG_BUTTONS["Buscar todos los que faltan (0)"]
        for tab in (la.TAB_TRACKLIST, la.TAB_GIG):
            self.tabs.on_change(types.SimpleNamespace(control=types.SimpleNamespace(selected_index=tab)))
        for each in (button, gig_button):
            self.assertEqual((each.text, each.visible), ("Buscar todos los que faltan (2)", True))

        button.on_click(None)
        apply = self.dialogs[-1].actions[2]
        self.assertEqual(apply.text, "Aplicar (1)")                    # tema.mp3; lejos.mp3 no aparece
        self.dialogs[-1].actions[1].on_click(None)                     # otra carpeta
        self.picker.on_result(types.SimpleNamespace(path=disk, files=None))
        self.assertEqual(apply.text, "Aplicar (2)")
        self.assertEqual(ds.get_data()["laselecta"]["library_dir"], self.library)   # no se cambia
        apply.on_click(None)
        self.assertEqual([self.saved(i)["path"] for i in (0, 1)], ["OtraCarpeta/tema.mp3", ds.to_stored_path(far)])
        self.assertFalse(button.visible or gig_button.visible)
        self.assertEqual(texts_of_pills(self.sync[-1]), ["Falta en el destino"] * 2)

    def test_elegir_un_archivo_desde_la_revision(self):
        renamed = os.path.join(self.library, "con otro nombre.flac")
        with open(renamed, "wb") as fh:
            fh.write(b"x")
        BUTTONS["Buscar todos los que faltan (0)"].on_click(None)
        dialog = self.dialogs[-1]
        row_lines = dialog.content.controls[2].content.controls[0].content.controls
        next(c for c in row_lines if c.text == "Elegir archivo…").on_click(None)
        self.assertEqual(self.asked[-1]["file_type"], "CUSTOM")      # el selector que enseña archivos
        self.picker.on_result(types.SimpleNamespace(path=None,
                                                    files=[types.SimpleNamespace(path=renamed)]))
        self.assertEqual(self.saved()["path"], "Album/tema.mp3")        # aún sin aplicar
        dialog.actions[2].on_click(None)
        self.assertEqual(self.saved()["path"], ds.to_stored_path(renamed))
        self.assertEqual((self.saved()["title"], self.saved()["bpm"]), ("con otro nombre", ""))
        self.assertIsNone(self.tracklist_button())

    def test_salir_de_la_vista_cierra_el_buscador(self):
        self.assertIn(la.relocate.Relocator.close, [getattr(fn, "__func__", None) for fn in CLEANUPS])


def la_state_running(test):
    b = BUTTONS["Analizar BPM y tonalidad"]
    return bool(b.disabled or BUTTONS["Cancelar"].visible)


class AndroidFolderTests(LaSelectaCase):
    """«Añadir carpeta» en Android: se pide el permiso y sin él no se lee nada (ADR 0015, tarea 10 bis)."""

    def setUp(self):
        super().setUp()
        SNACKS.clear(); BUTTONS.clear(); CLEANUPS.clear()
        ds._cache = None
        if os.path.exists(ds.DATA_FILE):
            os.remove(ds.DATA_FILE)
        self.music = tempfile.mkdtemp(dir=TMP)
        for name in ("Ana - uno.mp3", "Ana - dos.webm"):
            with open(os.path.join(self.music, name), "wb") as fh:
                fh.write(b"x")
        ds.get_data()["laselecta"] = {"output_dir": self.music, "library_dir": self.music}
        patcher = mock.patch.dict(ds.STATE, clear=False)
        patcher.start()
        self.addCleanup(patcher.stop)
        ds.STATE.pop("laselecta_tab", None)
        ds.STATE.pop("restore_view", None)
        desktop = mock.patch.object(la, "is_desktop", lambda page: False)
        desktop.start()
        self.addCleanup(desktop.stop)
        self.asked = []
        self.picker = fake_flet.Ctl(get_directory_path=lambda **kw: self.asked.append(kw))

    def build(self, handler, platform="android"):
        page = Page()
        page.platform = platform
        if handler is not None:
            page.data["media_permissions"] = handler
        col = la.build_laselecta_view(page, self.picker).controls[0].content.tabs[la.TAB_LIBRARY].content.content
        self.col = col.controls
        self.count_text = self.col[2]
        self.access_text = self.col[5]
        self.list_view = self.col[-1]

    def test_the_button_is_shown_on_android_and_hidden_elsewhere(self):
        self.build(Handler(audio="granted", video="granted"))
        self.assertTrue(BUTTONS["Añadir carpeta"].visible)
        BUTTONS.clear()
        self.build(None, platform="ios")
        self.assertFalse(BUTTONS["Añadir carpeta"].visible)

    def test_with_both_permissions_everything_is_read_without_a_warning(self):
        self.build(Handler(audio="granted", video="granted"))
        self.assertTrue(wait(lambda: self.count_text.value == "2 / 2 pistas"), self.count_text.value)
        self.assertFalse(self.access_text.visible)

    def test_with_audio_only_it_reads_and_warns_about_webm(self):
        self.build(Handler(audio="granted"))
        self.assertTrue(wait(lambda: self.count_text.value == "2 / 2 pistas"), self.count_text.value)
        self.assertTrue(self.access_text.visible)
        self.assertIn(".webm", self.access_text.value)

    def test_without_permission_nothing_is_read_or_marked_as_gone(self):
        handler = Handler()
        self.build(handler)
        self.assertTrue(wait(lambda: self.access_text.visible))
        time.sleep(0.2)
        self.assertIn(self.count_text.value, ("", "0 / 0 pistas"))   # solo lo que ya había en el catálogo
        self.assertEqual(self.list_view.controls, [])
        self.assertEqual(la.catalog.tracks(), [])             # no se ha leído la carpeta
        self.assertEqual(handler.asked, [])                   # al entrar se mira, no se pregunta
        self.assertIn("permiso", self.access_text.value)

    def test_a_rescan_without_permission_keeps_what_was_there(self):
        handler = Handler(audio="granted", video="granted")
        self.build(handler)
        self.assertTrue(wait(lambda: self.count_text.value == "2 / 2 pistas"), self.count_text.value)
        handler.state.update(AUDIO="denied", VIDEOS="denied")    # el usuario quita el permiso
        BUTTONS["Refrescar"].on_click(None)
        self.assertTrue(wait(lambda: self.access_text.visible))
        time.sleep(0.2)
        self.assertEqual(self.count_text.value, "2 / 2 pistas")
        self.assertEqual(len(self.list_view.controls), 2)

    def test_choosing_a_folder_asks_first_and_then_opens_the_picker(self):
        handler = Handler(answer={"AUDIO": "granted", "VIDEOS": "granted"})
        self.build(handler)
        self.assertTrue(wait(lambda: self.access_text.visible))
        BUTTONS["Añadir carpeta"].on_click(None)
        self.assertEqual(handler.asked, ["AUDIO", "VIDEOS"])
        self.assertEqual(len(self.asked), 1)
        self.assertFalse(self.access_text.visible)
        self.picker.on_result(types.SimpleNamespace(path=self.music, files=None))
        self.assertTrue(wait(lambda: self.count_text.value == "2 / 2 pistas"), self.count_text.value)

    def test_synced_beats_show_up_in_the_library(self):
        """Los beats que deja «Sincronizar» (ds.MUSIC_DIR) se encuentran desde la Biblioteca."""
        song = os.path.join(ds.MUSIC_DIR, "Álbum", "Tema")
        os.makedirs(song)
        with open(os.path.join(song, "beat.mp3"), "wb") as fh:
            fh.write(b"x")
        self.build(Handler(audio="granted", video="granted"))
        self.assertTrue(wait(lambda: self.count_text.value == "3 / 3 pistas"), self.count_text.value)
        self.assertIn(os.path.normpath(ds.MUSIC_DIR), [f["path"] for f in la.catalog.folders()])
        self.assertTrue(ds.get_data()["laselecta"]["synced_beats_folder"])

    def test_the_synced_beats_folder_is_added_once(self):
        self.build(Handler(audio="granted", video="granted"))
        wait(lambda: not la.library_scan.is_running())
        folder = next(f for f in la.catalog.folders() if f["path"] == os.path.normpath(ds.MUSIC_DIR))
        la.catalog.remove_folder(folder["id"])                   # el usuario la quita
        self.build(Handler(audio="granted", video="granted"))
        wait(lambda: not la.library_scan.is_running())
        self.assertNotIn(os.path.normpath(ds.MUSIC_DIR), [f["path"] for f in la.catalog.folders()])

    def test_on_the_pc_the_synced_beats_folder_is_not_added(self):
        self.assertFalse(la.media_access.is_android(types.SimpleNamespace(platform="windows")))
        la.prepare_catalog(ds.get_data()["laselecta"])
        self.assertNotIn(os.path.normpath(ds.MUSIC_DIR), [f["path"] for f in la.catalog.folders()])

    def test_choosing_a_folder_without_permission_does_not_open_the_picker(self):
        handler = Handler(answer={"AUDIO": "denied"})
        self.build(handler)
        BUTTONS["Añadir carpeta"].on_click(None)
        self.assertEqual(self.asked, [])
        self.assertTrue(SNACKS and "permiso" in SNACKS[-1])
        self.assertTrue(self.access_text.visible)


class CatalogButtonsTests(unittest.TestCase):
    """Exportar e importar el catálogo desde la Biblioteca (tarea 7), con el catálogo en una carpeta temporal."""

    def setUp(self):
        SNACKS.clear(); BUTTONS.clear(); CLEANUPS.clear()
        ds._cache = None
        if os.path.exists(ds.DATA_FILE):
            os.remove(ds.DATA_FILE)
        self.dir = tempfile.mkdtemp(dir=TMP)
        ds.get_data()["laselecta"] = {"output_dir": self.dir, "library_dir": self.dir}
        patcher = mock.patch.object(ds, "BASE_DIR", tempfile.mkdtemp(dir=TMP))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(lambda: (wait(lambda: not la.library_scan.is_running()), la.catalog.close_all()))
        self.addCleanup(leave_views)
        wait(lambda: not la.library_scan.is_running())
        la.catalog.close_all()
        ft.FilePickerFileType = fake_flet._Names()
        self.asked, self.dialogs = [], []
        self.picker = fake_flet.Ctl(save_file=lambda **kw: self.asked.append(("save", kw)),
                                    pick_files=lambda **kw: self.asked.append(("pick", kw)),
                                    get_directory_path=lambda **kw: None)
        dialogs = mock.patch.object(la, "confirm_dialog",
                                    side_effect=lambda page, theme, title, text, on_ok, **kw:
                                    self.dialogs.append((title, text, on_ok)))
        dialogs.start()
        self.addCleanup(dialogs.stop)

    def build(self, platform="windows"):
        page = Page()
        page.platform = platform
        la.build_laselecta_view(page, self.picker)

    def test_export_writes_the_file_and_adds_the_extension(self):
        self.build()
        BUTTONS["Exportar catálogo"].on_click(None)
        kind, kw = self.asked[-1]
        self.assertEqual(kind, "save")
        self.assertEqual(kw["allowed_extensions"], ["db"])
        self.assertTrue(kw["file_name"].startswith("artistos-catalogo-") and kw["file_name"].endswith(".db"))
        dest = os.path.join(self.dir, "mi_copia")
        self.picker.on_result(types.SimpleNamespace(path=dest, files=None))
        self.assertTrue(os.path.exists(dest + ".db"))
        self.assertEqual(SNACKS[-1], f"Catálogo exportado a {dest}.db")

    def test_closing_the_dialog_does_nothing(self):
        self.build()
        BUTTONS["Exportar catálogo"].on_click(None)
        self.picker.on_result(types.SimpleNamespace(path=None, files=None))
        BUTTONS["Importar catálogo"].on_click(None)
        self.picker.on_result(types.SimpleNamespace(path=None, files=None))
        self.assertEqual((SNACKS, self.dialogs, os.listdir(self.dir)), ([], [], []))

    def test_import_asks_first_and_then_replaces(self):
        conn = la.catalog.connection()
        conn.execute("INSERT INTO meta (key, value) VALUES ('nota', 'exportada')")
        src = la.catalog.export_to(os.path.join(self.dir, "copia.db"))
        conn.execute("UPDATE meta SET value = 'cambiada' WHERE key = 'nota'")
        self.build()
        BUTTONS["Importar catálogo"].on_click(None)
        self.assertEqual(self.asked[-1][0], "pick")
        self.picker.on_result(types.SimpleNamespace(path=None, files=[types.SimpleNamespace(path=src)]))
        self.assertEqual(len(self.dialogs), 1)
        title, text, on_ok = self.dialogs[0]
        self.assertIn("«copia.db»", text)
        self.assertEqual(conn.execute("SELECT value FROM meta WHERE key='nota'").fetchone()[0], "cambiada")
        on_ok()
        self.assertEqual(conn.execute("SELECT value FROM meta WHERE key='nota'").fetchone()[0], "exportada")
        self.assertTrue(SNACKS[-1].startswith("Catálogo importado. Copia del anterior: artist_os_catalog.import-"))

    def test_a_bad_file_is_not_offered(self):
        bad = os.path.join(self.dir, "mal.db")
        with open(bad, "wb") as fh:
            fh.write(b"no soy un catalogo")
        self.build()
        BUTTONS["Importar catálogo"].on_click(None)
        self.picker.on_result(types.SimpleNamespace(path=None, files=[types.SimpleNamespace(path=bad)]))
        self.assertEqual(self.dialogs, [])
        self.assertEqual(SNACKS, ["El archivo no es una base de datos o está dañado. No se ha cambiado nada."])

    def test_a_file_without_path_is_not_offered(self):
        self.build()
        BUTTONS["Importar catálogo"].on_click(None)
        self.picker.on_result(types.SimpleNamespace(path=None, files=[types.SimpleNamespace(path=None)]))
        self.assertEqual((self.dialogs, SNACKS), ([], ["No se ha podido leer el archivo."]))

    def test_outside_the_pc_export_is_disabled_and_import_is_not(self):
        with mock.patch.object(la, "is_desktop", lambda page: False):
            self.build(platform="android")
        self.assertTrue(BUTTONS["Exportar catálogo"].disabled)
        self.assertEqual(BUTTONS["Exportar catálogo"].tooltip, "Exportar el catálogo (solo en el PC)")
        self.assertFalse(BUTTONS["Importar catálogo"].__dict__.get("disabled", False))

    def test_every_reason_has_its_own_text(self):
        reasons = ["unreadable", "damaged", "not_catalog", "newer", "migration_failed", "read_only", "same_file"]
        texts = [la.catalog_error_text(la.catalog.CatalogFileError(r)) for r in reasons]
        self.assertEqual(len(set(texts)), len(reasons))
        self.assertFalse(any(t.startswith("catalog.") for t in texts))


class CatalogLibraryTests(LaSelectaCase):
    """Tarea 10: la Biblioteca, la Tracklist y Gig Sync leen del catálogo; el JSON no se toca."""

    def setUp(self):
        super().setUp()
        SNACKS.clear(); BUTTONS.clear(); GIG_BUTTONS.clear(); CLEANUPS.clear(); DIALOGS.clear()
        ds._cache = None
        if os.path.exists(ds.DATA_FILE):
            os.remove(ds.DATA_FILE)
        self.music = tempfile.mkdtemp(dir=TMP)
        self.seed = 900
        self.a = self.put(self.music, "Ana - uno.flac")
        self.b = self.put(self.music, "Ana - dos.flac")
        self.cfg = {"output_dir": self.music, "library_dir": self.music, "active_playlist": "pl_set",
                    "playlists": [{"id": "pl_set", "name": "Set", "tracks": [
                        {"path": self.a, "title": "uno", "artist": "Desconocido", "album": "", "genre": "",
                         "duration": 0.0, "bpm": "", "key": ""},
                        {"path": self.b, "title": "dos", "artist": "Ana", "album": "", "genre": "",
                         "duration": 0.0, "bpm": "", "key": ""}]}],
                    "analysis": {ds.to_stored_path(self.a): {"bpm": 93, "key": "Gm", "duration": 61.0}}}
        ds.get_data()["laselecta"] = copy.deepcopy(self.cfg)
        self.confirms = []
        patcher = mock.patch.object(la, "confirm_dialog", side_effect=lambda page, theme, title, text, on_ok, **kw:
                                    self.confirms.append((title, text, on_ok)))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.asked = []
        self.picker = fake_flet.Ctl(get_directory_path=lambda **kw: self.asked.append(kw))

    def put(self, folder, name):
        from modules import test_fingerprint as samples
        path = os.path.join(folder, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        self.seed += 1
        with open(path, "wb") as fh:
            fh.write(samples.flac(samples.noise(self.seed), "uno"))
        return path

    def build(self):
        view = la.build_laselecta_view(Page(), self.picker)
        self.tabs = view.controls[0].content
        self.lib = self.tabs.tabs[la.TAB_LIBRARY].content.content.controls
        self.count_text, self.list_view = self.lib[2], self.lib[-1]
        self.scan_text = next(c for c in self.lib if getattr(c, "value", None) is not None
                              and c is not self.count_text and c in self.lib[6:8])
        self.tracklist = self.tabs.tabs[la.TAB_TRACKLIST].content.content.controls
        self.assertTrue(wait(lambda: not la.library_scan.is_running() and "Biblioteca al día" in
                             (self.scan_text.value or "")), self.scan_text.value)
        return view

    def lists(self):
        return la.tl.catalog_load()["playlists"]

    def test_the_first_time_the_folder_and_the_json_data_come_in(self):
        self.build()
        self.assertEqual([os.path.normcase(f["path"]) for f in la.catalog.folders()],
                         [os.path.normcase(os.path.normpath(self.music))])
        self.assertEqual(self.count_text.value, "2 / 2 pistas")
        [playlist] = self.lists()
        self.assertEqual((playlist["id"], playlist["name"]), ("pl_set", "Set"))
        self.assertEqual([t["artist"] for t in playlist["tracks"]], ["", "Ana"])
        self.assertTrue(all(t["track_id"] for t in playlist["tracks"]))      # enlazadas al escanear
        uno = next(t for t in la.catalog.tracks() if t["path"] == os.path.normpath(self.a))
        self.assertEqual((uno["bpm"], uno["musical_key"]), (93, "Gm"))        # el análisis del JSON
        saved = ds.get_data()["laselecta"]
        self.assertEqual((saved["playlists"], saved["analysis"]), (self.cfg["playlists"], self.cfg["analysis"]))

    def test_opening_again_does_not_import_again(self):
        self.build()
        leave_views()
        BUTTONS.clear()
        self.build()
        self.assertEqual(len(self.lists()), 1)
        self.assertEqual(len(self.lists()[0]["tracks"]), 2)

    def test_tracklist_changes_go_to_the_catalog_and_not_to_the_json(self):
        self.build()
        self.tabs.on_change(types.SimpleNamespace(control=types.SimpleNamespace(selected_index=la.TAB_TRACKLIST)))
        rows = self.tracklist[-1].controls
        rows[0].content.content.controls[-1].on_click(None)                  # quitar la primera
        self.assertEqual([t["title"] for t in self.lists()[0]["tracks"]], ["dos"])
        self.assertEqual(ds.get_data()["laselecta"]["playlists"], self.cfg["playlists"])

    def test_duplicating_a_tracklist_proposes_a_free_name_and_saves_an_independent_copy(self):
        """Tarea 19: el botón propone «(copia)», la copia queda detrás, pasa a ser la activa y es independiente."""
        self.build()
        self.tabs.on_change(types.SimpleNamespace(control=types.SimpleNamespace(selected_index=la.TAB_TRACKLIST)))
        dup = next(c for c in self.tracklist[0].controls if getattr(c, "tooltip", None) == "Duplicar tracklist")
        sent = []
        with mock.patch.object(la, "form_dialog", side_effect=lambda page, theme, title, controls, ok_text, on_ok,
                               **kw: sent.append((title, controls, ok_text, on_ok))):
            dup.on_click(None)
            title, controls, ok_text, on_ok = sent[-1]
            self.assertEqual((title, ok_text, controls[0].value), ("Duplicar «Set»", "Duplicar", "Set (copia)"))
            controls[0].value = "  "
            self.assertIs(on_ok(), False)                                  # vacío: no se cierra ni se crea
            self.assertEqual(len(self.lists()), 1)
            controls[0].value = "Set (copia)"
            on_ok()
            dup.on_click(None)                                             # la activa ya es la copia
            self.assertEqual(sent[-1][1][0].value, "Set (copia) (copia)")
        lists = self.lists()
        self.assertEqual([p["name"] for p in lists], ["Set", "Set (copia)"])
        self.assertEqual(ds.get_data()["laselecta"]["active_playlist"], lists[1]["id"])
        self.assertEqual([t["track_id"] for t in lists[1]["tracks"]], [t["track_id"] for t in lists[0]["tracks"]])
        rows = self.tracklist[-1].controls
        rows[0].content.content.controls[-1].on_click(None)                  # quitar la primera de la copia
        lists = self.lists()
        self.assertEqual([[t["title"] for t in p["tracks"]] for p in lists], [["uno", "dos"], ["dos"]])

    def test_importing_an_m3u_creates_a_new_active_tracklist_after_review(self):
        """Tarea 20: «Importar M3U» abre el selector; lo que está en su ruta entra solo, lo demás se elige y la
        tracklist nueva (con otro nombre si ya existe) pasa a ser la activa."""
        self.build()
        self.tabs.on_change(types.SimpleNamespace(control=types.SimpleNamespace(selected_index=la.TAB_TRACKLIST)))
        lists_dir = tempfile.mkdtemp(dir=TMP)
        m3u_path = os.path.join(lists_dir, "Set.m3u")
        foreign = "/otro/Ana - dos.flac" if os.name == "nt" else "C:\\otro\\Ana - dos.flac"
        with open(m3u_path, "w", encoding="cp1252") as fh:
            fh.write(f"#EXTM3U\n{self.a}\n#EXTINF:-1,Ana - dos\n{foreign}\nhttp://radio/x.mp3\n")
        picked, opened = [], []
        self.picker.pick_files = lambda **kw: picked.append(kw)
        with mock.patch.object(la.ft, "FilePickerFileType", fake_flet._Names(), create=True), \
                mock.patch.object(Page, "open", lambda page, dialog: opened.append(dialog), create=True):
            BUTTONS["Importar M3U"].on_click(None)
            self.assertEqual(picked[-1]["allowed_extensions"], ["m3u", "m3u8"])
            self.picker.on_result(types.SimpleNamespace(path=None, files=[types.SimpleNamespace(path=m3u_path)]))
        [dialog] = opened
        group = next(c for c in walk_all(dialog.content) if type(c).__name__ == "RadioGroup")
        self.assertEqual(group.value, "-")                                 # sin duración: no viene marcado
        group.value = os.path.normpath(self.b)
        group.on_change(types.SimpleNamespace(control=group))
        importer = dialog.actions[1]
        self.assertEqual(importer.text, "Importar (2)")
        importer.on_click(None)
        lists = self.lists()
        self.assertEqual([p["name"] for p in lists], ["Set", "Set (2)"])
        self.assertEqual([t["title"] for t in lists[1]["tracks"]], ["uno", "dos"])
        self.assertTrue(all(t["track_id"] for t in lists[1]["tracks"]))     # enlazadas a sus fichas
        self.assertEqual(ds.get_data()["laselecta"]["active_playlist"], lists[1]["id"])
        self.assertEqual(SNACKS[-1], "2 temas importados en «Set (2)». 1 sin importar.")

    def test_a_second_folder_adds_its_files(self):
        self.build()
        other = tempfile.mkdtemp(dir=TMP)
        self.put(other, "Bea - tres.flac")
        BUTTONS["Añadir carpeta"].on_click(None)
        self.assertEqual(len(self.asked), 1)
        self.picker.on_result(types.SimpleNamespace(path=other, files=None))
        self.assertTrue(wait(lambda: self.count_text.value == "3 / 3 pistas"), self.count_text.value)
        self.assertEqual(len(la.catalog.folders()), 2)
        self.assertEqual(ds.get_data()["laselecta"]["library_dir"], other)  # la usan Descargas y «Buscar archivo»

    def test_a_folder_inside_another_is_refused_with_a_reason(self):
        self.build()
        inner = os.path.join(self.music, "dentro")
        os.makedirs(inner)
        self.picker.on_result(types.SimpleNamespace(path=inner, files=None))
        self.assertIn("ya se lee", SNACKS[-1])
        self.assertEqual(len(la.catalog.folders()), 1)

    def test_types_and_tags_from_the_row_menu_the_folders_dialog_and_their_button(self):
        """Tarea 12: el menú de cada fila, el tipo por defecto en «Carpetas» y el botón «Tipos y etiquetas»."""
        self.build()
        row = self.list_view.controls[0]
        menu = row.content.controls[-1]
        self.assertEqual([i.text for i in menu.items][1:3], ["Tipo…", "Etiquetas…"])
        menu.items[1].on_click(None)
        self.assertTrue(DIALOGS[-1][0].startswith("Tipo de «"))
        BUTTONS["Tipos y etiquetas"].on_click(None)
        self.assertEqual(DIALOGS[-1][0], "Tipos y etiquetas")
        BUTTONS["Carpetas"].on_click(None)
        dropdown = DIALOGS[-1][1][0].controls[1]
        self.assertEqual(dropdown.value, "none")
        beat = la.catalog.builtin_type_id("beat")
        dropdown.on_change(types.SimpleNamespace(control=types.SimpleNamespace(value=str(beat))))
        self.assertEqual(la.catalog.folders()[0]["default_type_id"], beat)
        self.assertTrue(wait(lambda: "Beat" in [getattr(c, "value", None) for c in walk_all(self.list_view)]))

    def test_the_sheet_opens_from_the_title_and_the_menu_and_the_bar_writes_all_selected(self):
        """Tarea 14: «Ficha…» y el título abren la ficha; «Escribir en los archivos» va con todas las seleccionadas."""
        self.build()
        row = self.list_view.controls[0]
        menu = row.content.controls[-1]
        self.assertEqual([i.text for i in menu.items], ["Añadir a tracklist", "Tipo…", "Etiquetas…", "Ficha…"])
        with mock.patch.object(la.library_sheet.SheetDialogs, "open") as opened, \
                mock.patch.object(la.library_sheet.SheetDialogs, "write_files") as written:
            menu.items[3].on_click(None)
            row.content.controls[2].on_click(None)                           # el título
            self.assertEqual([c.args[0]["path"] for c in opened.call_args_list], [row_path(row)] * 2)
            for r in self.list_view.controls:
                box = r.content.controls[0].content
                box.value = True
                box.on_change(types.SimpleNamespace(control=box))
            bar = self.lib[-3]
            next(c for c in walk_all(bar) if getattr(c, "args", None)
                 and c.args[0] == "Escribir en los archivos").on_click(None)
        self.assertEqual(sorted(t["path"] for t in written.call_args.args[0]), sorted([self.a, self.b]))

    def test_only_beats_offer_using_them_in_a_song(self):
        """Tarea 15: «Usar en un tema…» sale en el menú de los beats y abre el diálogo de la ficha."""
        self.build()                                                          # añade la carpeta al catálogo
        self.assertNotIn("Usar en un tema…", [i.text for i in self.list_view.controls[0].content.controls[-1].items])
        la.catalog.set_folder_type(la.catalog.folders()[0]["id"], la.catalog.builtin_type_id("beat"))
        self.build()
        row = self.list_view.controls[0]
        menu = row.content.controls[-1]
        self.assertEqual([i.text for i in menu.items][-1], "Usar en un tema…")
        with mock.patch.object(la.library_sheet.SheetDialogs, "use_in_song") as used:
            menu.items[-1].on_click(None)
        self.assertEqual(used.call_args.args[0]["path"], row_path(row))

    def test_selecting_several_tracks_and_sending_them_to_a_tracklist(self):
        """Tarea 13: la barra de selección está encima de la cabecera y «A tracklist» recibe todas."""
        self.build()
        bar = self.lib[-3]
        self.assertFalse(bar.visible)
        for row in self.list_view.controls:
            box = row.content.controls[0].content
            box.value = True
            box.on_change(types.SimpleNamespace(control=box))
        self.assertTrue(bar.visible)
        sent = []
        with mock.patch.object(la, "form_dialog", side_effect=lambda page, theme, title, controls, ok_text, on_ok,
                               **kw: sent.append((title, on_ok))):
            next(c for c in walk_all(bar) if getattr(c, "args", None) and c.args[0] == "A tracklist").on_click(None)
        title, on_ok = sent[-1]
        self.assertEqual(title, "Añadir a tracklist")
        with mock.patch.object(la.tl, "add_tracks", wraps=la.tl.add_tracks) as add:
            on_ok()
        self.assertEqual(sorted(t["path"] for t in add.call_args.args[1]), sorted([self.a, self.b]))
        [playlist] = self.lists()
        self.assertEqual(len(playlist["tracks"]), 2)                          # ya estaban: no se duplican

    def test_removing_a_folder_asks_and_keeps_the_tracklist(self):
        self.build()
        BUTTONS["Carpetas"].on_click(None)
        title, controls = DIALOGS[-1]
        self.assertEqual(title, "Carpetas de la biblioteca")
        controls[0].controls[0].controls[1].on_click(None)                   # la papelera de la carpeta
        title, text, on_ok = self.confirms[-1]
        self.assertIn("2 fichas", text)
        self.assertIn("BPM, tonalidad", text)                                # «uno» tiene el análisis importado
        on_ok()
        self.assertTrue(wait(lambda: self.count_text.value == "0 / 0 pistas"), self.count_text.value)
        self.assertEqual(la.catalog.folders(), [])
        self.assertEqual(len(self.lists()[0]["tracks"]), 2)                  # las tracklists conservan sus temas
        self.assertTrue(os.path.exists(self.a))                              # y los archivos siguen ahí

    def test_a_moved_file_is_found_again_and_the_tracklist_follows_it(self):
        self.build()
        moved = os.path.join(self.music, "sub", "renombrado.flac")
        os.makedirs(os.path.dirname(moved))
        os.replace(self.a, moved)
        BUTTONS["Refrescar"].on_click(None)
        self.assertTrue(wait(lambda: "Movidos: 1" in (self.scan_text.value or "")), self.scan_text.value)
        first = self.lists()[0]["tracks"][0]
        self.assertEqual(os.path.normpath(ds.expected_path(first["path"])), os.path.normpath(moved))
        self.tabs.on_change(types.SimpleNamespace(control=types.SimpleNamespace(selected_index=la.TAB_TRACKLIST)))
        self.assertNotIn("⚠️ Archivo no encontrado", texts(self.tracklist[-1]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
