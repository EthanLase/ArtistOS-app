"""Pruebas del permiso de Android para leer la música (modules/media_access.py), con Flet simulado."""
import os
import sys
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import fake_flet  # noqa: E402
ft = fake_flet.install()
ft.PermissionType = types.SimpleNamespace(AUDIO="AUDIO", VIDEOS="VIDEOS")

from modules import media_access as ma  # noqa: E402


class Handler:
    """Un PermissionHandler simulado: estado de cada permiso y lo que contesta el usuario al pedirlo."""

    def __init__(self, audio="denied", video="denied", answer=None, fails=False):
        self.state = {"AUDIO": audio, "VIDEOS": video}
        self.answer = answer or {}
        self.fails = fails
        self.asked, self.settings_opened = [], 0

    def check_permission(self, kind):
        if self.fails:
            raise TimeoutError("sin respuesta")
        return types.SimpleNamespace(value=self.state[kind])      # como el Enum real

    def request_permission(self, kind, wait_timeout=None):
        self.asked.append(kind)
        self.state[kind] = self.answer.get(kind, self.state[kind])
        return types.SimpleNamespace(value=self.state[kind])

    def open_app_settings(self):
        self.settings_opened += 1


def page(platform="android", handler=None):
    data = {} if handler is None else {"media_permissions": handler}
    return types.SimpleNamespace(platform=platform, data=data, overlay=[])


class LevelTests(unittest.TestCase):
    def test_levels(self):
        self.assertEqual(ma.level(False, False), ma.NONE)
        self.assertEqual(ma.level(False, True), ma.NONE)       # sin audio no sirve de nada el vídeo
        self.assertEqual(ma.level(True, False), ma.AUDIO_ONLY)
        self.assertEqual(ma.level(True, True), ma.ALL)


class InstallTests(unittest.TestCase):
    def test_only_android_gets_a_handler_and_only_once(self):
        android = page()
        ma.install(android)
        ma.install(android)
        self.assertEqual(len(android.overlay), 1)
        self.assertIs(android.data["media_permissions"], android.overlay[0])
        for name in ("windows", "linux", "macos", "ios", None):
            other = page(platform=name)
            ma.install(other)
            self.assertEqual(other.overlay, [])
            self.assertEqual(other.data, {})

    def test_the_real_enum_value_is_recognised(self):
        self.assertTrue(ma.is_android(page(platform=types.SimpleNamespace(value="android"))))
        self.assertFalse(ma.is_android(page(platform=types.SimpleNamespace(value="windows"))))


class CheckTests(unittest.TestCase):
    def test_without_a_handler_everything_can_be_read(self):
        self.assertEqual(ma.check(page(platform="windows")), ma.ALL)
        self.assertEqual(ma.check(page()), ma.ALL)            # Android sin install: no se bloquea nada

    def test_the_three_states(self):
        self.assertEqual(ma.check(page(handler=Handler())), ma.NONE)
        self.assertEqual(ma.check(page(handler=Handler(audio="granted"))), ma.AUDIO_ONLY)
        self.assertEqual(ma.check(page(handler=Handler(audio="granted", video="granted"))), ma.ALL)
        self.assertEqual(ma.check(page(handler=Handler(audio="limited", video="granted"))), ma.ALL)

    def test_checking_never_asks(self):
        handler = Handler()
        ma.check(page(handler=handler))
        self.assertEqual(handler.asked, [])

    def test_asking_requests_what_is_missing(self):
        handler = Handler(answer={"AUDIO": "granted", "VIDEOS": "granted"})
        self.assertEqual(ma.check(page(handler=handler), ask=True), ma.ALL)
        self.assertEqual(handler.asked, ["AUDIO", "VIDEOS"])

    def test_asking_does_not_ask_again_for_what_is_granted(self):
        handler = Handler(audio="granted", answer={"VIDEOS": "denied"})
        self.assertEqual(ma.check(page(handler=handler), ask=True), ma.AUDIO_ONLY)
        self.assertEqual(handler.asked, ["VIDEOS"])

    def test_video_is_not_asked_if_audio_is_refused(self):
        handler = Handler(answer={"AUDIO": "denied"})
        self.assertEqual(ma.check(page(handler=handler), ask=True), ma.NONE)
        self.assertEqual(handler.asked, ["AUDIO"])
        self.assertEqual(handler.settings_opened, 0)          # solo se abren los ajustes si ya no hay diálogo

    def test_permanently_denied_opens_the_app_settings(self):
        handler = Handler(audio="permanentlyDenied")
        self.assertEqual(ma.check(page(handler=handler), ask=True), ma.NONE)
        self.assertEqual(handler.asked, [])
        self.assertEqual(handler.settings_opened, 1)

    def test_a_failure_counts_as_not_granted(self):
        self.assertEqual(ma.check(page(handler=Handler(fails=True))), ma.NONE)

    def test_a_timeout_when_asking_counts_as_not_granted(self):
        handler = Handler()
        handler.request_permission = lambda kind, wait_timeout=None: None      # Flet devuelve None si vence
        self.assertEqual(ma.check(page(handler=handler), ask=True), ma.NONE)


if __name__ == "__main__":
    unittest.main()
