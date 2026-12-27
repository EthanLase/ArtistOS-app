"""Pruebas de modules/native_audio.py (el control del audio nativo de Android, ADR 0024) con fake_flet."""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import fake_flet  # noqa: E402
ft = fake_flet.install()
ft.PagePlatform = type("PagePlatform", (), {"ANDROID": "android", "WINDOWS": "windows"})
from modules import native_audio  # noqa: E402


class Page:
    def __init__(self, platform):
        self.platform, self.data, self.overlay = platform, {}, []


class Recorder(native_audio.NativeAudio):
    def __init__(self, on_event=None):
        self.calls = []
        super().__init__(on_event)

    def invoke_method(self, method, arguments=None, **kw):
        self.calls.append((method, arguments))


class InstallTests(unittest.TestCase):
    def test_only_on_android_and_only_once(self):
        page = Page(ft.PagePlatform.ANDROID)
        first = native_audio.install(page)
        self.assertIsNotNone(first)
        self.assertIs(native_audio.install(page), first)
        self.assertEqual(page.overlay, [first])
        self.assertIs(native_audio.get(page), first)

    def test_nothing_on_the_pc(self):
        page = Page(ft.PagePlatform.WINDOWS)
        self.assertIsNone(native_audio.install(page))
        self.assertEqual(page.overlay, [])
        self.assertIsNone(native_audio.get(page))


class CallTests(unittest.TestCase):
    def test_queue_goes_as_json_with_text_arguments(self):
        a = Recorder()
        a.set_queue([{"path": "/m/a.mp3", "title": "A", "artist": "X", "art": "/c/1.img"}, {"path": "/m/b.mp3"}], 1,
                    autoplay=True)
        method, args = a.calls[-1]
        self.assertEqual(method, "set_queue")
        self.assertTrue(all(isinstance(v, str) for v in args.values()))   # Flet 0.25 manda Map<String, String>
        self.assertEqual(json.loads(args["items"]), [
            {"path": "/m/a.mp3", "title": "A", "artist": "X", "album": None, "art": "/c/1.img"},
            {"path": "/m/b.mp3", "title": "", "artist": None, "album": None, "art": None}])
        self.assertEqual((args["index"], args["autoplay"]), ("1", "true"))

    def test_simple_calls(self):
        a = Recorder()
        a.seek(1234.6); a.set_loop("one"); a.set_volume(0.5); a.stop(); a.skip_to(3)
        self.assertEqual(a.calls, [("seek", {"position": "1234"}), ("loop", {"mode": "one"}),
                                   ("volume", {"value": "0.500"}), ("stop", {}), ("skip_to", {"index": "3"})])

    def test_metronome(self):
        a = Recorder()
        a.metronome_start("/datos/m-120.wav"); a.metronome_stop()
        self.assertEqual(a.calls, [("metronome_start", {"path": "/datos/m-120.wav"}), ("metronome_stop", {})])

    def test_keep_awake(self):
        a = Recorder()
        a.keep_awake(True); a.keep_awake(False)
        self.assertEqual(a.calls, [("keep_awake", {"on": "true"}), ("keep_awake", {"on": "false"})])

    def test_keep_awake_of_the_page_does_nothing_on_the_pc(self):
        native_audio.keep_awake(Page(ft.PagePlatform.WINDOWS), True)      # sin control: no falla
        page = Page(ft.PagePlatform.ANDROID)
        page.data["native_audio"] = a = Recorder()
        native_audio.keep_awake(page, True)
        self.assertEqual(a.calls, [("keep_awake", {"on": "true"})])

    def test_a_failing_call_does_not_raise(self):
        a = Recorder()
        a.invoke_method = lambda *x, **k: (_ for _ in ()).throw(RuntimeError("sin conexión"))
        with self.assertLogs("artistos.native_audio", level="WARNING"):
            a.play()

    def test_events_reach_the_handler_and_its_errors_are_logged(self):
        seen = []
        a = Recorder(on_event=lambda name, data: seen.append((name, data)))
        a.handlers["index_changed"](type("E", (), {"data": "2"})())
        self.assertEqual(seen, [("index_changed", "2")])
        a.on_event = lambda name, data: 1 / 0
        with self.assertLogs("artistos.native_audio", level="WARNING"):
            a.handlers["state_changed"](type("E", (), {"data": "playing"})())


if __name__ == "__main__":
    unittest.main()
