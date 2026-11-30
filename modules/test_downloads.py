"""Pruebas de la pestaña Descargas con Flet y yt-dlp simulados. Sin red; carpetas temporales."""
import ast
import os
import shutil
import sys
import tempfile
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
ft.dropdown = types.SimpleNamespace(
    Option=lambda key=None, text=None, **kw: fake_flet.Ctl(key=key, text=text, **kw))

from modules import data_store as ds  # noqa: E402
ds.BUNDLED_FILE = ds.DATA_FILE  # sin siembra: las pruebas no leen el artist_os_data.json real
from modules import downloads  # noqa: E402

YOUTUBE = "https://www.youtube.com/watch?v=inventado"
SOUNDCLOUD = "https://soundcloud.com/inventado/tema"
SPOTIFY = "https://open.spotify.com/track/" + "a" * 22
INFO = {"title": "Tema", "artist": "Ana", "duration": 187}


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


class Theme(dict):
    def __missing__(self, key):
        return key


def candidate(vid="abc", best=True, good=True, delta=0):
    return {"entry": {"id": vid, "title": "Tema", "channel": "Ana", "duration": 187},
            "best": best, "good": good, "delta": delta}


class Base(unittest.TestCase):
    def setUp(self):
        self.out = os.path.join(tempfile.mkdtemp(dir=TMP), "salida")
        self.cfg = {"output_dir": self.out, "quality": "192"}
        self.options, self.urls, self.snacks, self.jobs, self.done = [], [], [], [], []
        self.run_now, self.failure, self.ffmpeg, self.cookies = True, None, False, ""
        test = self

        class YoutubeDL:
            def __init__(self, opts):
                test.options.append(opts)

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def download(self, urls):
                test.urls.extend(urls)
                if test.failure:
                    raise test.failure

        patches = [
            mock.patch.dict(sys.modules, {"yt_dlp": types.SimpleNamespace(YoutubeDL=YoutubeDL)}),
            mock.patch.object(downloads, "snack", lambda page, msg: self.snacks.append(msg)),
            mock.patch.object(downloads, "_spawn", lambda fn: fn() if self.run_now else self.jobs.append(fn)),
            mock.patch.object(downloads.shutil, "which", lambda name: "ffmpeg" if self.ffmpeg else None),
            mock.patch.object(downloads, "cookie_file", lambda: self.cookies),
            mock.patch.dict(downloads._DL, {"running": False, "cancel": False, "proc": None}),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def tab(self):
        return downloads.DownloadsTab(object(), Theme(), self.cfg, on_downloaded=self.done.append)

    def start(self, tab, url):
        tab._url_field.value = url
        tab._download_btn.on_click(None)

    def lines(self, tab):
        return [line.value for line in tab._log_list.controls]

    def assert_idle(self, tab):
        self.assertFalse(downloads._DL["running"])
        self.assertFalse(tab._download_btn.disabled)
        self.assertFalse(tab._cancel_btn.visible)


class PlatformTests(unittest.TestCase):
    def test_detect_platform(self):
        cases = {YOUTUBE: "youtube", "https://youtu.be/x": "youtube", SOUNDCLOUD: "soundcloud",
                 SPOTIFY: "spotify", "spotify:track:x": "spotify", "  HTTPS://YOUTUBE.COM/x ": "youtube",
                 "https://example.com/x": None, "": None, None: None}
        for url, expected in cases.items():
            with self.subTest(url=url):
                self.assertEqual(downloads.detect_platform(url), expected)


class DownloadTests(Base):
    def test_a_finished_download_is_announced_once_with_its_folder(self):
        tab = self.tab()
        seen = []
        tab._on_downloaded = lambda folder: seen.append((folder, tab._progress_text.value, self.lines(tab)[-1]))
        self.start(tab, YOUTUBE)
        self.assertEqual(seen, [(self.out, "✔ Completado", "✨ Descarga completada con éxito.\n")])
        self.assertEqual(self.urls, [YOUTUBE])
        self.assertTrue(os.path.isdir(self.out))
        self.assert_idle(tab)

    def test_a_failed_download_is_not_announced(self):
        self.failure = RuntimeError("fallo inventado")
        tab = self.tab()
        self.start(tab, YOUTUBE)
        self.assertEqual(self.done, [])
        self.assertEqual(self.lines(tab), ["❌ Error: fallo inventado"])
        self.assert_idle(tab)

    def test_while_it_runs_the_buttons_change_and_a_second_one_is_ignored(self):
        self.run_now = False
        tab = self.tab()
        self.start(tab, YOUTUBE)
        self.assertTrue(tab._download_btn.disabled)
        self.assertTrue(tab._cancel_btn.visible)
        self.start(tab, SOUNDCLOUD)
        self.assertEqual(len(self.jobs), 1)
        self.jobs.pop()()
        self.assertEqual(self.urls, [YOUTUBE])
        self.assert_idle(tab)

    def test_a_download_still_running_blocks_a_new_view(self):
        self.run_now = False
        self.start(self.tab(), YOUTUBE)
        self.start(self.tab(), SOUNDCLOUD)
        self.assertEqual(len(self.jobs), 1)

    def test_closing_the_tab_does_not_stop_the_download_or_silence_the_notice(self):
        self.run_now = False
        tab = self.tab()
        self.start(tab, YOUTUBE)
        tab.close()
        self.jobs.pop()()
        self.assertEqual((self.urls, self.done), ([YOUTUBE], [self.out]))

    def test_an_invalid_link_downloads_nothing(self):
        tab = self.tab()
        for url in ("", "https://example.com/x"):
            self.start(tab, url)
        self.assertEqual(len(self.snacks), 2)
        self.assertEqual((self.options, self.done), ([], []))

    def test_options_without_ffmpeg(self):
        self.start(self.tab(), YOUTUBE)
        self.assertEqual(self.options, [{
            "format": "bestaudio[ext=m4a]/bestaudio/best", "noplaylist": True,
            "outtmpl": os.path.join(self.out, "%(title)s.%(ext)s"), "quiet": True, "no_warnings": True}])

    def test_options_with_ffmpeg_use_the_chosen_quality(self):
        self.ffmpeg = True
        self.start(self.tab(), YOUTUBE)
        self.assertEqual(self.options[0]["format"], "bestaudio/best")
        self.assertEqual(self.options[0]["postprocessors"],
                         [{"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"}])

    def test_cookies_are_only_used_with_youtube(self):
        self.cookies = "cookies.txt"
        tab = self.tab()
        self.start(tab, YOUTUBE)
        self.start(tab, SOUNDCLOUD)
        self.assertEqual([o.get("cookiefile") for o in self.options], ["cookies.txt", None])

    def test_the_whole_playlist_only_if_asked(self):
        tab = self.tab()
        self.start(tab, YOUTUBE)
        tab._full_playlist_sw.value = True
        self.start(tab, YOUTUBE)
        tab._full_playlist_sw.value = False
        self.start(tab, SOUNDCLOUD)              # fuera de YouTube nunca se recorta la lista
        self.assertEqual([o["noplaylist"] for o in self.options], [True, False, False])

    def test_pressing_enter_also_downloads(self):
        tab = self.tab()
        tab._url_field.value = YOUTUBE
        tab._url_field.on_submit(None)
        self.assertEqual(self.urls, [YOUTUBE])

    def test_changing_the_quality_is_saved(self):
        tab = self.tab()
        tab._quality_dd.value = "128"
        with mock.patch.object(downloads.ds, "save_data") as save:
            tab._quality_dd.on_change(None)
        self.assertEqual(self.cfg["quality"], "128")
        save.assert_called_once_with()

    def test_the_log_replaces_its_list_and_keeps_it_short(self):
        tab = self.tab()
        for i in range(300):
            tab.log(f"línea {i}")
        before = tab._log_list.controls
        tab.log("última")
        self.assertEqual(len(before), 300)
        self.assertIsNot(tab._log_list.controls, before)
        self.assertEqual(len(tab._log_list.controls), 251)
        self.assertEqual(self.lines(tab)[-1], "última")


class SpotifyTests(Base):
    def find(self, result=None, error=None):
        def fake(url):
            if error:
                raise error
            return INFO, [candidate()] if result is None else result
        return mock.patch.object(downloads.sm, "find_candidates", fake)

    def test_a_spotify_link_shows_versions_and_downloads_nothing(self):
        tab = self.tab()
        with self.find():
            self.start(tab, SPOTIFY)
        self.assertTrue(tab._cand_box.visible)
        self.assertEqual(len(tab._cand_list.controls), 1)
        self.assertTrue(tab._cand_list.controls[0].subtitle.value.startswith("Recomendada · Ana · 3:07"))
        self.assertIn("Elige la versión", tab._cand_title.value)
        self.assertEqual((self.urls, self.done), ([], []))
        self.assertFalse(tab._download_btn.disabled)

    def test_choosing_a_version_downloads_it_from_youtube(self):
        tab = self.tab()
        tab._full_playlist_sw.value = True       # la versión elegida es una sola canción
        with self.find():
            self.start(tab, SPOTIFY)
        tab._cand_list.controls[0].on_click(None)
        self.assertEqual(self.urls, ["https://www.youtube.com/watch?v=abc"])
        self.assertTrue(self.options[0]["noplaylist"])
        self.assertEqual(self.done, [self.out])
        self.assertFalse(tab._cand_box.visible)
        self.assertEqual(tab._cand_list.controls, [])

    def test_without_a_sure_match_it_warns(self):
        tab = self.tab()
        with self.find([candidate(best=False, good=False, delta=40)]):
            self.start(tab, SPOTIFY)
        self.assertIn("Ninguna coincide con seguridad", tab._cand_title.value)

    def test_no_versions_found(self):
        tab = self.tab()
        with self.find([]):
            self.start(tab, SPOTIFY)
        self.assertFalse(tab._cand_box.visible)
        self.assertEqual(self.lines(tab), ["❌ No se encontró ninguna versión en YouTube."])

    def test_a_failed_lookup_is_explained_and_can_be_retried(self):
        for error, line in ((ValueError("enlace de álbum"), "❌ enlace de álbum"),
                            (RuntimeError("sin red"), "❌ Error: sin red")):
            with self.subTest(error=error):
                tab = self.tab()
                with self.find(error=error):
                    self.start(tab, SPOTIFY)
                self.assertEqual(self.lines(tab), [line])
                self.assertFalse(tab._download_btn.disabled)
                self.assertFalse(tab._looking)

    def test_only_one_lookup_at_a_time(self):
        self.run_now = False
        tab = self.tab()
        self.start(tab, SPOTIFY)
        self.start(tab, SPOTIFY)
        self.assertEqual(len(self.jobs), 1)

    def test_a_lookup_that_ends_after_leaving_shows_nothing(self):
        self.run_now = False
        tab = self.tab()
        with self.find():
            self.start(tab, SPOTIFY)
            tab.close()
            self.jobs.pop()()
        self.assertFalse(tab._cand_box.visible)
        self.assertEqual(self.lines(tab), [])


# ---------------------------------------------------------------- independencia (ADR 0019)
def own_imports(name):
    """Los módulos de la app que importa modules/<name>.py, también dentro de funciones."""
    with open(os.path.join(HERE, name + ".py"), encoding="utf-8-sig") as f:
        tree = ast.parse(f.read())
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "modules":
            found.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and (node.module or "").startswith("modules."):
            found.add(node.module.split(".")[1])
        elif isinstance(node, ast.ImportFrom) and node.level:
            found.update([node.module] if node.module else [a.name for a in node.names])
        elif isinstance(node, ast.Import):
            found.update(a.name.split(".")[1] for a in node.names if a.name.startswith("modules."))
    return found


class IndependenceTests(unittest.TestCase):
    def test_the_downloader_does_not_reach_any_library_code(self):
        reached, pending = set(), ["downloads"]
        while pending:
            for name in own_imports(pending.pop()) - reached:
                reached.add(name)
                pending.append(name)
        # Si hace falta ampliarla, comprueba que lo nuevo no es parte de la biblioteca.
        allowed = {"applog", "data_store", "spotify_match", "ui_helpers"}
        self.assertEqual(reached - allowed, set())
        self.assertIn("spotify_match", reached, "la revisión no ve los imports: ¿ha dejado de funcionar?")


if __name__ == "__main__":
    unittest.main(verbosity=2)
