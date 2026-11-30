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


class Cancelled(Exception):
    """Como yt_dlp.utils.DownloadCancelled."""


HOOKS = ("match_filter", "progress_hooks", "postprocessor_hooks", "logger")


def without_hooks(options):
    return {k: v for k, v in options.items() if k not in HOOKS}


def candidate(vid="abc", best=True, good=True, delta=0):
    return {"entry": {"id": vid, "title": "Tema", "channel": "Ana", "duration": 187},
            "best": best, "good": good, "delta": delta}


class Base(unittest.TestCase):
    def setUp(self):
        self.out = os.path.join(tempfile.mkdtemp(dir=TMP), "salida")
        self.cfg = {"output_dir": self.out, "quality": "192"}
        self.options, self.urls, self.snacks, self.jobs, self.done = [], [], [], [], []
        self.run_now, self.failure, self.ffmpeg, self.cookies = True, None, False, ""
        self.script, self.current = None, None      # script(opciones): lo que hace yt-dlp al descargar
        test = self

        class YoutubeDL:
            def __init__(self, opts):
                self.opts = opts
                test.options.append(opts)

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def download(self, urls):
                test.urls.extend(urls)
                if test.script:
                    test.script(self.opts)
                if test.failure:
                    raise test.failure

        patches = [
            mock.patch.dict(sys.modules, {"yt_dlp": types.SimpleNamespace(
                YoutubeDL=YoutubeDL, utils=types.SimpleNamespace(DownloadCancelled=Cancelled))}),
            mock.patch.object(downloads, "snack", lambda page, msg: self.snacks.append(msg)),
            mock.patch.object(downloads, "_spawn", lambda fn: fn() if self.run_now else self.jobs.append(fn)),
            mock.patch.object(downloads.shutil, "which", lambda name: "ffmpeg" if self.ffmpeg else None),
            mock.patch.object(downloads, "cookie_file", lambda: self.cookies),
            mock.patch.dict(downloads._DL, {"running": False, "cancel": False, "viewer": None, "progress": None}),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def tab(self, **kw):
        kw.setdefault("on_downloaded", self.done.append)
        self.current = downloads.DownloadsTab(object(), Theme(), self.cfg, **kw)
        return self.current

    def press_cancel(self):
        self.current._cancel_btn.on_click(None)

    def touch(self, *names):
        os.makedirs(self.out, exist_ok=True)
        for name in names:
            with open(os.path.join(self.out, name), "w", encoding="utf-8") as f:
                f.write(name)

    def files(self):
        return sorted(os.listdir(self.out))

    def song(self, opts, name, press=None):
        """Los pasos y archivos de una canción como los da yt-dlp (visto con el real el 2026-11-30).
        `press` es el momento en que el usuario pulsa «Cancelar»."""
        def moment(label):
            if press == label:
                self.press_cancel()

        def post(step, status, path):
            opts["postprocessor_hooks"][0](
                {"postprocessor": step, "status": status, "info_dict": {"filepath": path}})

        folder = os.path.dirname(opts["outtmpl"])
        webm, mp3 = os.path.join(folder, name + ".webm"), os.path.join(folder, name + ".mp3")
        moment("entry")
        opts["match_filter"]({}, incomplete=False)
        self.touch(name + ".webm.part")
        moment("downloading")
        opts["progress_hooks"][0]({"status": "downloading", "filename": webm})
        os.replace(webm + ".part", webm)
        opts["progress_hooks"][0]({"status": "finished", "filename": webm})
        moment("starting_conversion")
        post("ExtractAudio", "started", webm)
        self.touch(name + ".mp3")
        moment("converting")                            # ffmpeg trabajando: aquí no hay avisos
        post("ExtractAudio", "finished", mp3)
        os.remove(webm)
        post("MoveFiles", "started", mp3)
        post("MoveFiles", "finished", mp3)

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
        self.assertEqual([without_hooks(o) for o in self.options], [{
            "format": "bestaudio[ext=m4a]/bestaudio/best", "noplaylist": True,
            "outtmpl": os.path.join(self.out, "%(title)s.%(ext)s"), "quiet": True, "no_warnings": True,
            "ignoreerrors": "only_download"}])
        self.assertTrue(set(HOOKS) <= set(self.options[0]))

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


# ---------------------------------------------------------------- lista completa
LIST = "https://www.youtube.com/watch?v=inventado&list=PLinventada"
NO_LIST = ("⚠ No se ha podido leer la lista de este enlace: solo aparece un vídeo. No se ha descargado nada. "
           "Si quieres solo ese vídeo, desactiva «Descargar lista de reproducción completa» y vuelve a pulsar "
           "«INICIAR DESCARGA».")


class PlaylistLinkTests(unittest.TestCase):
    def test_which_links_ask_for_a_list(self):
        cases = {LIST: True, "https://youtu.be/x?list=PL1": True, "youtube.com/watch?v=x&list=PL1&index=2": True,
                 "https://www.youtube.com/playlist?list=PL1": True,
                 "https://music.youtube.com/watch?v=x&list=PL1": True, YOUTUBE: False,
                 "https://www.youtube.com/watch?v=x&list=": False, "https://www.youtube.com/watch?v=x&playlist=1": False}
        for url, expected in cases.items():
            with self.subTest(url=url):
                self.assertEqual(downloads.asks_for_list(url), expected)


class PlaylistTests(Base):
    """Las llamadas a match_filter, en el orden visto con yt-dlp 2026.10.26 el 2026-11-30."""

    def single_video(self, opts):
        """Lo que hace yt-dlp cuando no reconoce la lista: sigue solo con el vídeo del enlace."""
        opts["match_filter"]({"id": "uno"}, incomplete=True)
        opts["match_filter"]({"id": "uno", "playlist_id": None}, incomplete=False)
        self.touch("uno.mp3")                             # solo se llega aquí si no se ha detenido

    def recognized_list(self, opts, ids=("uno", "dos")):
        opts["match_filter"]({"playlist_id": "PL1"}, incomplete=True)
        for vid in ids:                                   # antes de empezar, aún sin playlist_id
            opts["match_filter"]({"id": vid}, incomplete=True)
        for vid in ids:
            info = {"id": vid, "playlist_id": "PL1"}
            opts["match_filter"](info, incomplete=True)
            opts["match_filter"](info, incomplete=False)
            self.touch(vid + ".mp3")

    def asking_for_the_list(self, url=LIST, full=True):
        tab = self.tab()
        tab._full_playlist_sw.value = full
        self.start(tab, url)
        return tab

    def assert_nothing_downloaded(self, tab):
        self.assertEqual((self.files(), self.done), ([], []))
        self.assertEqual(self.lines(tab), [NO_LIST])
        self.assertEqual((tab._progress_text.value, tab._progress_bar.value), ("⚠ No se ha descargado nada", 0))
        self.assert_idle(tab)

    def test_a_single_video_instead_of_the_list_is_not_downloaded(self):
        for url in (LIST, "https://youtu.be/inventado?list=PLinventada"):
            with self.subTest(url=url):
                self.script = self.single_video
                self.assert_nothing_downloaded(self.asking_for_the_list(url))

    def test_a_recognized_list_is_downloaded_whole(self):
        for ids in (("uno", "dos"), ("uno",)):
            with self.subTest(ids=ids):
                self.out = self.cfg["output_dir"] = tempfile.mkdtemp(dir=TMP)
                self.done.clear()
                self.script = lambda opts, ids=ids: self.recognized_list(opts, ids)
                tab = self.asking_for_the_list()
                self.assertEqual(self.files(), sorted(vid + ".mp3" for vid in ids))
                self.assertEqual((tab._progress_text.value, self.done), ("✔ Completado", [self.out]))

    def test_where_a_single_video_is_what_was_asked_it_is_downloaded(self):
        cases = (("sin la lista completa", LIST, False), ("enlace sin lista", YOUTUBE, True),
                 ("fuera de YouTube", SOUNDCLOUD + "?list=x", True))
        for label, url, full in cases:
            with self.subTest(label):
                self.out = self.cfg["output_dir"] = tempfile.mkdtemp(dir=TMP)
                self.script = self.single_video
                tab = self.asking_for_the_list(url, full)
                self.assertEqual(self.files(), ["uno.mp3"])
                self.assertEqual(tab._progress_text.value, "✔ Completado")

    def test_cancelling_wins_over_the_notice(self):
        def script(opts):
            self.press_cancel()
            self.single_video(opts)

        self.script = script
        tab = self.asking_for_the_list()
        self.assertEqual(self.lines(tab), ["⏹ Descarga cancelada."])

    def test_after_the_notice_the_video_alone_can_be_downloaded(self):
        self.script = self.single_video
        tab = self.asking_for_the_list()
        tab._full_playlist_sw.value = False
        self.start(tab, LIST)
        self.assertEqual((self.files(), self.done), (["uno.mp3"], [self.out]))
        self.assertEqual(tab._progress_text.value, "✔ Completado")

    def test_a_new_view_also_gets_the_notice(self):
        self.script, self.run_now = self.single_video, False
        old = self.asking_for_the_list()
        old.close()
        new = self.tab()
        new.attach()
        self.jobs.pop()()
        self.assertEqual(self.lines(old), [])
        self.assert_nothing_downloaded(new)


# ---------------------------------------------------------------- cancelar
CANCELLED = "⏹ Descarga cancelada."


class CancelTests(Base):
    def assert_cancelled(self, tab):
        self.assertIn(CANCELLED, self.lines(tab))
        self.assertEqual(tab._progress_text.value, "⏹ Cancelado")
        self.assertEqual(tab._progress_bar.value, 0)
        self.assert_idle(tab)

    def test_cancelling_at_any_moment_leaves_the_folder_as_it_was(self):
        for moment in ("entry", "downloading", "starting_conversion", "converting"):
            with self.subTest(moment=moment):
                self.out = self.cfg["output_dir"] = tempfile.mkdtemp(dir=TMP)
                self.touch("otro.txt")
                self.script = lambda opts, m=moment: self.song(opts, "tema", press=m)
                tab = self.tab()
                self.start(tab, YOUTUBE)
                self.assertEqual(self.files(), ["otro.txt"])
                self.assertEqual((self.lines(tab), self.done), ([CANCELLED], []))
                self.assert_cancelled(tab)

    def test_cancelling_before_the_thread_starts_never_calls_yt_dlp(self):
        self.run_now = False
        tab = self.tab()
        self.start(tab, YOUTUBE)
        self.press_cancel()
        self.jobs.pop()()
        self.assertEqual((self.options, self.urls, self.done), ([], [], []))
        self.assert_cancelled(tab)

    def test_the_pieces_of_a_download_in_fragments_are_removed(self):
        def script(opts):
            self.touch("tema.mp4.part", "tema.mp4.part-Frag1", "tema.mp4.part-Frag2.part", "tema.mp4.ytdl",
                       "tema.temp.mp4")
            self.press_cancel()
            opts["progress_hooks"][0]({"status": "downloading", "filename": os.path.join(self.out, "tema.mp4")})

        self.script = script
        tab = self.tab()
        self.start(tab, SOUNDCLOUD)
        self.assertEqual(self.files(), [])
        self.assert_cancelled(tab)

    def test_what_was_already_there_is_never_removed(self):
        self.touch("tema.mp3", "tema.webm.ytdl")
        self.script = lambda opts: self.song(opts, "tema", press="converting")
        self.start(self.tab(), YOUTUBE)
        self.assertEqual(self.files(), ["tema.mp3", "tema.webm.ytdl"])

    def test_new_files_that_are_not_from_this_download_are_kept(self):
        others = ["copiado a mano.mp3", "tema 2.webm.part", "tema.webm.copia", "tema.wav"]

        def script(opts):
            self.touch(*others)
            self.song(opts, "tema", press="converting")

        self.script = script
        self.start(self.tab(), YOUTUBE)
        self.assertEqual(self.files(), sorted(others))

    def test_a_path_outside_the_output_folder_does_not_claim_a_file_with_its_name(self):
        elsewhere = os.path.join(tempfile.mkdtemp(dir=TMP), "tema.webm")

        def script(opts):
            self.touch("tema.webm")                     # nuevo en la carpeta, pero no de esta descarga
            self.press_cancel()
            opts["progress_hooks"][0]({"status": "downloading", "filename": elsewhere})

        self.script = script
        self.start(self.tab(), YOUTUBE)
        self.assertEqual(self.files(), ["tema.webm"])

    def test_in_a_list_the_finished_songs_stay_and_are_announced(self):
        def script(opts):
            self.song(opts, "uno")
            self.song(opts, "dos", press="downloading")
            self.fail("la lista no se ha detenido")

        self.script = script
        tab = self.tab()
        self.start(tab, SOUNDCLOUD)
        self.assertEqual(self.files(), ["uno.mp3"])
        self.assertEqual(self.done, [self.out])
        self.assertEqual(self.lines(tab),
                         ["✓ uno", CANCELLED, "Se conserva 1 canción que ya había terminado."])
        self.assert_cancelled(tab)

    def test_a_file_that_cannot_be_removed_is_named(self):
        real_remove = os.remove

        def remove(path):
            if path.endswith(".mp3"):
                raise PermissionError("en uso")
            real_remove(path)

        self.script = lambda opts: self.song(opts, "tema", press="converting")
        tab = self.tab()
        with mock.patch.object(downloads.os, "remove", remove):
            self.start(tab, YOUTUBE)
        self.assertEqual(self.files(), ["tema.mp3"])
        self.assertEqual(self.lines(tab),
                         [CANCELLED, "No se ha podido borrar «tema.mp3»: se ha quedado en la carpeta de salida."])
        self.assert_cancelled(tab)

    def test_if_the_folder_cannot_be_checked_it_says_so(self):
        self.script = lambda opts: self.song(opts, "tema", press="downloading")
        tab = self.tab()
        with mock.patch.object(downloads._Created, "_leftovers", side_effect=OSError("disco quitado")):
            self.start(tab, YOUTUBE)
        self.assertIn("No se ha podido revisar", self.lines(tab)[-1])
        self.assert_cancelled(tab)

    def test_nothing_else_can_start_while_it_is_cleaning_up(self):
        real_remove = downloads._Created.remove_leftovers
        seen = []

        def remove_leftovers(created):
            self.start(self.current, SOUNDCLOUD)
            seen.append((downloads._DL["running"], list(self.urls)))
            return real_remove(created)

        self.script = lambda opts: self.song(opts, "tema", press="downloading")
        tab = self.tab()
        with mock.patch.object(downloads._Created, "remove_leftovers", remove_leftovers):
            self.start(tab, YOUTUBE)
        self.assertEqual(seen, [(True, [YOUTUBE])])

    def test_while_it_is_cancelling(self):
        seen = []

        def script(opts):
            self.press_cancel()
            self.press_cancel()                          # pulsar otra vez no hace nada
            tab = self.current
            self.start(tab, SOUNDCLOUD)
            seen.append((tab._cancel_btn.visible, tab._cancel_btn.disabled, tab._download_btn.disabled,
                         tab._progress_text.value, len(self.urls)))
            opts["match_filter"]({}, incomplete=True)

        self.script = script
        self.start(self.tab(), YOUTUBE)
        self.assertEqual(seen, [(True, True, True, "Cancelando…", 1)])

    def test_an_error_after_pressing_cancel_counts_as_cancelled(self):
        def script(opts):
            self.press_cancel()
            raise RuntimeError("la red se ha cortado")

        self.script = script
        tab = self.tab()
        self.start(tab, YOUTUBE)
        self.assertEqual(self.lines(tab), [CANCELLED])

    def test_an_error_without_cancelling_removes_nothing(self):
        self.script = lambda opts: self.touch("tema.webm.part")
        self.failure = RuntimeError("fallo inventado")
        tab = self.tab()
        self.start(tab, YOUTUBE)
        self.assertEqual(self.files(), ["tema.webm.part"])
        self.assertEqual(self.lines(tab), ["❌ Error: fallo inventado"])

    def test_cancelling_too_late_leaves_the_song_and_says_it_finished(self):
        def script(opts):
            self.song(opts, "tema")
            self.press_cancel()

        self.script = script
        tab = self.tab()
        self.start(tab, YOUTUBE)
        self.assertEqual(self.files(), ["tema.mp3"])
        self.assertEqual((tab._progress_text.value, self.done), ("✔ Completado", [self.out]))
        self.assert_idle(tab)

    def test_after_cancelling_the_next_download_works(self):
        self.script = lambda opts: self.song(opts, "tema", press="downloading")
        tab = self.tab()
        self.start(tab, YOUTUBE)
        self.run_now = False
        self.script = lambda opts: self.song(opts, "tema")
        self.start(tab, YOUTUBE)
        self.assertTrue(tab._cancel_btn.visible)
        self.assertFalse(tab._cancel_btn.disabled)
        self.jobs.pop()()
        self.assertEqual((self.files(), self.done), (["tema.mp3"], [self.out]))

    def test_cancel_without_a_download_does_nothing(self):
        tab = self.tab()
        self.press_cancel()
        self.assertFalse(downloads._DL["cancel"])
        self.assertEqual((tab._progress_text.value, self.lines(tab)), ("", []))


class ComingBackTests(Base):
    """Salir de LaSelecta (también a Ajustes) y volver con la descarga en marcha."""

    def leave_and_come_back(self):
        self.run_now, self.old_done, self.new_done = False, [], []
        old = self.tab(on_downloaded=self.old_done.append)
        self.start(old, YOUTUBE)
        old.close()
        new = self.tab(on_downloaded=self.new_done.append)
        new.attach()
        return old, new

    def test_the_new_view_says_there_is_a_download_and_can_cancel_it(self):
        self.script = lambda opts: self.song(opts, "tema")
        old, new = self.leave_and_come_back()
        self.assertEqual((new._progress_text.value, new._progress_bar.value), ("Consultando el enlace…", None))
        self.assertTrue(new._download_btn.disabled)
        self.assertTrue(new._cancel_btn.visible)
        self.assertFalse(new._cancel_btn.disabled)
        self.press_cancel()
        self.jobs.pop()()
        self.assertEqual((self.lines(new), self.lines(old)), ([CANCELLED], []))
        self.assert_idle(new)

    def test_the_new_view_shows_how_it_ends_and_hears_about_it(self):
        self.script = lambda opts: self.song(opts, "tema")
        old, new = self.leave_and_come_back()
        self.jobs.pop()()
        self.assertEqual(new._progress_text.value, "✔ Completado")
        self.assertEqual((self.old_done, self.new_done), ([], [self.out]))
        self.assert_idle(new)

    def test_a_failure_does_not_leave_the_new_view_saying_it_is_running(self):
        self.failure = RuntimeError("fallo inventado")
        _old, new = self.leave_and_come_back()
        self.jobs.pop()()
        self.assertEqual((new._progress_text.value, self.lines(new)), (NOTHING, ["❌ Error: fallo inventado"]))
        self.assert_idle(new)

    def test_coming_back_while_it_is_cancelling(self):
        self.run_now = False
        old = self.tab()
        self.start(old, YOUTUBE)
        self.press_cancel()
        old.close()
        new = self.tab()
        new.attach()
        self.assertTrue(new._cancel_btn.disabled)
        self.assertEqual(new._progress_text.value, "Cancelando…")

    def test_without_a_download_nothing_changes(self):
        tab = self.tab()
        tab.attach()
        self.assertFalse(tab._cancel_btn.visible)
        self.assertEqual(tab._progress_text.value, "")
        self.assertIsNone(downloads._DL["viewer"])


# ---------------------------------------------------------------- avance
CHECKING = "Consultando el enlace…"
NEXT = "Preparando la siguiente canción…"


class ProgressTests(Base):
    def watch(self, tab):
        """Lo que va enseñando la pestaña: (barra, texto) en cada refresco."""
        seen, real = [], tab._set_progress

        def record(frac, text=None, color=None):
            real(frac, text, color)
            seen.append((tab._progress_bar.value, tab._progress_text.value))

        tab._set_progress = record
        return seen

    def download(self, *steps):
        """Una descarga en la que yt-dlp da estos avisos. Devuelve lo que se ve entre el principio y el final."""
        def script(opts):
            for kind, data in steps:
                if kind == "bytes":
                    opts["progress_hooks"][0]({"status": "downloading", **data})
                elif kind == "downloaded":
                    opts["progress_hooks"][0]({"status": "finished", **data})
                else:
                    step, status = kind
                    opts["postprocessor_hooks"][0](
                        {"postprocessor": step, "status": status, "info_dict": dict(data)})

        self.script = script
        tab = self.tab()
        seen = self.watch(tab)
        self.start(tab, YOUTUBE)
        self.assertEqual((seen[0], seen[-1]), ((None, CHECKING), (1.0, "✔ Completado")))
        return tab, seen[1:-1]

    def part(self, done, total=None, estimate=None, **info):
        info.setdefault("title", "Tema")
        return "bytes", {"downloaded_bytes": done, "total_bytes": total, "total_bytes_estimate": estimate,
                         "info_dict": info, "filename": os.path.join(self.out, "archivo.webm")}

    def test_before_yt_dlp_answers_the_bar_moves_and_says_what_it_is_doing(self):
        self.run_now = False
        tab = self.tab()
        self.start(tab, YOUTUBE)
        self.assertEqual((tab._progress_bar.value, tab._progress_text.value), (None, CHECKING))

    def test_the_percentage_of_the_song(self):
        _tab, seen = self.download(self.part(450, 1000), self.part(999, 1000), self.part(1000, 1000))
        self.assertEqual(seen, [(0.45, "Tema — 45 %"), (0.99, "Tema — 99 %"), (1.0, "Tema — 100 %")])

    def test_an_estimated_size_also_works_and_never_passes_100(self):
        _tab, seen = self.download(self.part(250, estimate=1000.0), self.part(1300, estimate=1000.0))
        self.assertEqual(seen, [(0.25, "Tema — 25 %"), (1.0, "Tema — 100 %")])

    def test_without_a_size_it_shows_what_has_arrived(self):
        _tab, seen = self.download(self.part(3_355_443), self.part(None))
        self.assertEqual(seen, [(None, "Tema — 3,2 MB"), (None, "Tema — 0,0 MB")])

    def test_in_a_list_it_says_which_song(self):
        _tab, seen = self.download(self.part(1, 2, playlist_autonumber=3, n_entries=12, playlist_index=7))
        self.assertEqual(seen, [(0.5, "3 de 12 · Tema — 50 %")])

    def test_without_a_title_it_uses_the_file_name(self):
        _tab, seen = self.download(self.part(1, 2, title=None))
        self.assertEqual(seen, [(0.5, "archivo — 50 %")])

    def test_it_only_refreshes_when_what_is_shown_changes(self):
        _tab, seen = self.download(*[self.part(done, 100_000) for done in range(1000, 3000, 10)])
        self.assertEqual(seen, [(0.01, "Tema — 1 %"), (0.02, "Tema — 2 %")])

    def test_the_end_of_the_transfer_alone_changes_nothing(self):
        _tab, seen = self.download(("downloaded", {"filename": "x.webm", "downloaded_bytes": 5}))
        self.assertEqual(seen, [])

    def test_converting_and_the_finished_song(self):
        info = {"title": "Tema", "filepath": "tema.webm"}
        tab, seen = self.download((("ExtractAudio", "started"), info), (("ExtractAudio", "finished"), info),
                                  (("MoveFiles", "started"), info), (("MoveFiles", "finished"), info))
        self.assertEqual(seen, [(None, "Tema — Convirtiendo a MP3…")])
        self.assertEqual(self.lines(tab), ["✓ Tema", "✨ Descarga completada con éxito.\n"])

    def test_between_the_songs_of_a_list_it_says_it_is_preparing_the_next_one(self):
        first = {"title": "Uno", "filepath": "uno.mp3", "playlist_autonumber": 1, "n_entries": 2}
        last = {"title": "Dos", "filepath": "dos.mp3", "playlist_autonumber": 2, "n_entries": 2}
        tab, seen = self.download((("MoveFiles", "finished"), first), (("ExtractAudio", "started"), last),
                                  (("MoveFiles", "finished"), last))
        self.assertEqual(seen, [(None, NEXT), (None, "2 de 2 · Dos — Convirtiendo a MP3…")])
        self.assertEqual(self.lines(tab)[:2], ["✓ Uno", "✓ Dos"])

    def test_progress_does_not_replace_the_cancelling_notice(self):
        seen = []

        def script(opts):
            self.press_cancel()
            self.current._report(0.5, "Tema — 50 %")
            seen.append(self.current._progress_text.value)
            opts["match_filter"]({}, incomplete=True)

        self.script = script
        self.start(self.tab(), YOUTUBE)
        self.assertEqual(seen, ["Cancelando…"])

    def test_a_new_view_shows_where_it_is_and_keeps_following(self):
        self.run_now = False
        old = self.tab()
        self.start(old, YOUTUBE)
        old._report(0.4, "Tema — 40 %")
        old.close()
        new = self.tab()
        new.attach()
        self.assertEqual((new._progress_bar.value, new._progress_text.value), (0.4, "Tema — 40 %"))
        old._report(0.6, "Tema — 60 %")                  # el hilo sigue siendo el de la primera vista
        old._report_finished("Tema")
        self.assertEqual((new._progress_bar.value, new._progress_text.value), (0.6, "Tema — 60 %"))
        self.assertEqual(old._progress_text.value, "Tema — 40 %")
        self.assertEqual((self.lines(new), self.lines(old)), (["✓ Tema"], []))

    def test_a_failure_stops_the_bar(self):
        self.failure = RuntimeError("fallo inventado")
        tab = self.tab()
        self.start(tab, YOUTUBE)
        self.assertEqual((tab._progress_bar.value, tab._progress_text.value), (0, NOTHING))

    def test_nothing_is_left_over_for_the_next_download(self):
        self.download(self.part(450, 1000))
        self.assertIsNone(downloads._DL["progress"])


# ---------------------------------------------------------------- fallos
NOTHING = "❌ No se ha descargado nada"
STOPPED_STATUS = "⚠ Detenido tras 5 fallos seguidos"
STOPPED = ("Se ha detenido tras 5 fallos seguidos, sin intentar lo que quedaba. Puede ser algo común a todo (la "
           "conexión, una verificación de la web o el disco lleno) o varios vídeos no disponibles seguidos.")
RED = "\x1b[0;31mERROR:\x1b[0m "                  # como llega de yt-dlp cuando la consola admite colores


class FailureTests(Base):
    """yt-dlp con «ignoreerrors» no lanza nada: da cada error al «logger» y sigue (visto el 2026-11-30)."""

    def entry(self, opts, index, total, title=None, **info):
        """El aviso de antes de consultar una canción de una lista."""
        data = {"id": f"id{index}", "title": title or f"tema{index}", "playlist_id": "PL1",
                "playlist_autonumber": index, "n_entries": total, **info}
        opts["match_filter"](data, incomplete=True)

    def error(self, opts, reason="Private video"):
        opts["logger"].error(RED + reason)

    def finish(self, opts, name):
        self.touch(name + ".mp3")
        opts["postprocessor_hooks"][0]({"postprocessor": "MoveFiles", "status": "finished",
                                        "info_dict": {"title": name, "filepath": name + ".mp3"}})

    def run_list(self, results, url=SOUNDCLOUD):
        """Una lista en la que cada canción termina (True) o falla (False)."""
        self.reached = []

        def script(opts):
            for index, ok in enumerate(results, 1):
                self.entry(opts, index, len(results))
                self.reached.append(index)
                if ok:
                    self.finish(opts, f"tema{index}")
                else:
                    self.error(opts)

        self.script = script
        tab = self.tab()
        self.start(tab, url)
        self.assert_idle(tab)
        return tab

    def status(self, tab):
        return tab._progress_bar.value, tab._progress_text.value

    def test_a_failed_song_does_not_cut_the_list(self):
        tab = self.run_list([True, False, True])
        failed = "✗ 2 de 3 · tema2: Private video"
        self.assertEqual(self.files(), ["tema1.mp3", "tema3.mp3"])
        self.assertEqual(self.lines(tab), ["✓ tema1", failed, "✓ tema3", "Se han descargado 2 canciones.",
                                           "Lo que ha fallado (1):", failed])
        self.assertEqual(self.status(tab), (1.0, "⚠ Terminado con 1 fallo"))
        self.assertEqual(self.done, [self.out])

    def test_several_failures_are_counted_and_repeated_at_the_end(self):
        tab = self.run_list([False, True, False])
        self.assertEqual(self.status(tab), (1.0, "⚠ Terminado con 2 fallos"))
        self.assertEqual(self.lines(tab)[-4:], ["Se ha descargado 1 canción.", "Lo que ha fallado (2):",
                                                "✗ 1 de 3 · tema1: Private video",
                                                "✗ 3 de 3 · tema3: Private video"])

    def test_an_error_without_any_song_is_never_shown_as_completed(self):
        self.script = lambda opts: self.error(opts, "[youtube] abc: Private video")
        tab = self.tab()
        self.start(tab, YOUTUBE)
        self.assertEqual(self.lines(tab), ["❌ Error: [youtube] abc: Private video"])
        self.assertEqual(self.status(tab), (0, NOTHING))
        self.assertEqual(self.done, [])
        self.assert_idle(tab)

    def test_what_yt_dlp_sends_as_error_but_is_not_one_is_ignored(self):
        def script(opts):
            for message in ("\r", "", "Deprecated Feature: algo", "[debug] traza"):
                opts["logger"].error(message)
            opts["logger"].warning("un aviso")
            opts["logger"].debug("[download]  50%")

        self.script = script
        tab = self.tab()
        self.start(tab, YOUTUBE)
        self.assertEqual(self.lines(tab), ["✨ Descarga completada con éxito.\n"])
        self.assertEqual(self.status(tab), (1.0, "✔ Completado"))

    def test_a_reason_in_several_lines_is_shown_in_one(self):
        self.script = lambda opts: opts["logger"].error("ERROR:  primera\n  segunda ")
        tab = self.tab()
        self.start(tab, YOUTUBE)
        self.assertEqual(self.lines(tab), ["❌ Error: primera segunda"])

    def test_five_failures_in_a_row_stop_the_list(self):
        tab = self.run_list([False] * 8)
        self.assertEqual(self.reached, [1, 2, 3, 4, 5])
        self.assertEqual(self.lines(tab)[-2:], ["✗ 5 de 8 · tema5: Private video", STOPPED])
        self.assertEqual(len(self.lines(tab)), 6)
        self.assertEqual(self.status(tab), (0, STOPPED_STATUS))
        self.assertEqual(self.done, [])

    def test_stopping_after_some_songs_keeps_and_announces_them(self):
        tab = self.run_list([True] + [False] * 5 + [True])
        self.assertEqual((self.files(), self.done), (["tema1.mp3"], [self.out]))
        self.assertEqual(self.status(tab), (1.0, STOPPED_STATUS))
        self.assertIn(STOPPED, self.lines(tab))
        self.assertIn("Lo que ha fallado (5):", self.lines(tab))

    def test_a_finished_song_restarts_the_count(self):
        tab = self.run_list([False] * 4 + [True] + [False] * 4)
        self.assertEqual(len(self.reached), 9)
        self.assertNotIn(STOPPED, self.lines(tab))
        self.assertEqual(self.status(tab), (1.0, "⚠ Terminado con 8 fallos"))

    def test_if_the_fifth_failure_is_the_last_song_nothing_was_left_to_stop(self):
        tab = self.run_list([False] * 5)
        self.assertNotIn(STOPPED, self.lines(tab))
        self.assertEqual(self.status(tab), (0, NOTHING))

    def test_without_knowing_the_songs_five_failures_also_stop(self):
        reached = []

        def script(opts):
            for index in range(8):
                reached.append(index)
                self.error(opts, "sin datos")

        self.script = script
        tab = self.tab()
        self.start(tab, SOUNDCLOUD)
        self.assertEqual(len(reached), 5)
        self.assertEqual(self.lines(tab), ["❌ Error: sin datos"] * 5 + [STOPPED])

    def test_a_failure_is_not_given_the_name_of_an_earlier_song(self):
        def script(opts):
            self.entry(opts, 1, 3)
            self.finish(opts, "tema1")
            self.error(opts, "sin aviso previo")         # de la segunda no ha habido aviso
            self.entry(opts, 3, 3)
            self.error(opts, "otro")
            self.error(opts, "uno más")

        self.script = script
        tab = self.tab()
        self.start(tab, SOUNDCLOUD)
        self.assertEqual(self.lines(tab)[:4], ["✓ tema1", "❌ Error: sin aviso previo",
                                               "✗ 3 de 3 · tema3: otro", "❌ Error: uno más"])

    def test_without_a_title_the_failure_is_named_by_its_id(self):
        def script(opts):
            opts["match_filter"]({"id": "abc123", "playlist_autonumber": 2, "n_entries": 4}, incomplete=True)
            self.error(opts)

        self.script = script
        tab = self.tab()
        self.start(tab, SOUNDCLOUD)
        self.assertEqual(self.lines(tab), ["✗ 2 de 4 · abc123: Private video"])

    def test_after_a_failed_song_it_says_it_is_preparing_the_next_one(self):
        seen = []

        def script(opts):
            self.entry(opts, 1, 2)
            self.error(opts)
            seen.append((self.current._progress_bar.value, self.current._progress_text.value))

        self.script = script
        self.start(self.tab(), SOUNDCLOUD)
        self.assertEqual(seen, [(None, "Preparando la siguiente canción…")])

    def test_an_unexpected_exception_after_some_songs_still_announces_them(self):
        def script(opts):
            self.finish(opts, "tema1")

        self.script, self.failure = script, RuntimeError("fallo inventado")
        tab = self.tab()
        self.start(tab, SOUNDCLOUD)
        self.assertEqual(self.done, [self.out])
        self.assertEqual(self.status(tab), (1.0, "⚠ Terminado con 1 fallo"))
        self.assertEqual(self.lines(tab)[-1], "❌ Error: fallo inventado")

    def test_an_error_that_arrives_after_pressing_cancel_counts_as_cancelled(self):
        def script(opts):
            self.press_cancel()
            self.error(opts, "la red se ha cortado")
            self.fail("la lista no se ha detenido")

        self.script = script
        tab = self.tab()
        self.start(tab, SOUNDCLOUD)
        self.assertEqual(self.lines(tab), ["⏹ Descarga cancelada."])

    def test_cancelling_later_does_not_remove_what_a_failed_song_left(self):
        def script(opts):
            self.entry(opts, 1, 2)
            self.touch("tema1.webm.part")
            opts["progress_hooks"][0]({"status": "downloading",
                                       "filename": os.path.join(self.out, "tema1.webm")})
            self.error(opts, "conexión cortada")
            self.song(opts, "tema2", press="downloading")

        self.script = script
        self.start(self.tab(), SOUNDCLOUD)
        self.assertEqual(self.files(), ["tema1.webm.part"])

    def test_a_new_view_gets_the_failures_and_the_summary(self):
        def script(opts):
            self.entry(opts, 1, 2)
            self.error(opts)
            self.entry(opts, 2, 2)
            self.finish(opts, "tema2")

        self.script, self.run_now = script, False
        old = self.tab()
        self.start(old, SOUNDCLOUD)
        old.close()
        new = self.tab()
        new.attach()
        self.jobs.pop()()
        self.assertEqual(self.lines(old), [])
        self.assertEqual(self.lines(new)[0], "✗ 1 de 2 · tema1: Private video")
        self.assertEqual(new._progress_text.value, "⚠ Terminado con 1 fallo")


# ---------------------------------------------------------------- carpeta de salida
class OutputFolderTests(Base):
    def setUp(self):
        super().setUp()
        self.asked = []
        self.cfg["library_dir"] = self.out
        self.other = os.path.join(tempfile.mkdtemp(dir=TMP), "otra")
        patcher = mock.patch.object(downloads.ds, "save_data")
        self.save = patcher.start()
        self.addCleanup(patcher.stop)

    def choosing_tab(self):
        return self.tab(pick_folder=lambda title, on_chosen: self.asked.append((title, on_chosen)))

    def test_without_a_folder_picker_there_is_no_button(self):
        self.assertFalse(self.tab()._folder_btn.visible)

    def test_the_button_asks_for_a_folder_and_changes_nothing_yet(self):
        tab = self.choosing_tab()
        self.assertTrue(tab._folder_btn.visible)
        tab._folder_btn.on_click(None)
        self.assertEqual([title for title, _ in self.asked], ["Carpeta de salida de las descargas"])
        self.assertEqual(self.cfg["output_dir"], self.out)
        self.save.assert_not_called()

    def test_choosing_saves_shows_it_and_leaves_the_library_folder_alone(self):
        tab = self.choosing_tab()
        tab._folder_btn.on_click(None)
        self.asked[0][1](self.other)
        self.assertEqual((self.cfg["output_dir"], self.cfg["library_dir"]), (self.other, self.out))
        self.assertEqual(tab._out_label.value, f"Guardando en: {self.other}")
        self.save.assert_called_once_with()
        self.start(tab, YOUTUBE)
        self.assertEqual(self.options[0]["outtmpl"], os.path.join(self.other, "%(title)s.%(ext)s"))
        self.assertEqual(self.done, [self.other])

    def test_changing_it_during_a_download_applies_to_the_next_one(self):
        self.run_now = False
        tab = self.choosing_tab()
        self.start(tab, YOUTUBE)
        tab._folder_btn.on_click(None)
        self.asked[0][1](self.other)
        self.jobs.pop()()
        self.assertEqual(self.done, [self.out])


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
        allowed = {"applog", "data_store", "i18n", "spotify_match", "ui_helpers"}
        self.assertEqual(reached - allowed, set())
        self.assertIn("spotify_match", reached, "la revisión no ve los imports: ¿ha dejado de funcionar?")


if __name__ == "__main__":
    unittest.main(verbosity=2)
