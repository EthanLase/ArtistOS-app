"""Pruebas de los Ajustes y de la vuelta a la pantalla de la que venías, con Flet simulado.

Usa los módulos reales (settings, ui_helpers, data_store, theme_manager) sobre modules/fake_flet.py, en una
carpeta temporal: nunca lee ni escribe el artist_os_data.json real. Que pasen NO prueba cómo se ve en Flet real.
"""
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
TMP = tempfile.mkdtemp()
os.environ["FLET_APP_STORAGE_DATA"] = os.path.join(TMP, "store")

import fake_flet  # noqa: E402
ft = fake_flet.install()
ft.PagePlatform = ft.FilePickerFileType = fake_flet._Names()  # enums que fake_flet no trae

from modules import data_store as ds  # noqa: E402
ds.BUNDLED_FILE = ds.DATA_FILE  # sin siembra
from modules import settings, ui_helpers as ui  # noqa: E402
from modules.theme_manager import get_theme_colors  # noqa: E402


class Page:
    def __init__(self, route="/"):
        self.route, self.routes = route, []
        self.data = {"cleanups": []}
        self.width, self.height, self.platform = 360, 800, "ANDROID"

    def go(self, route):
        self.routes.append(route)
        self.route = route


def walk(ctl):
    if not isinstance(ctl, fake_flet.Ctl):
        return
    yield ctl
    for attr in ("content", "title", "leading", "label"):
        yield from walk(ctl.__dict__.get(attr))
    for attr in ("controls", "actions"):
        for child in ctl.__dict__.get(attr) or []:
            yield from walk(child)


class SettingsBase(unittest.TestCase):
    def setUp(self):
        ds._cache = None
        if os.path.exists(ds.DATA_FILE):
            os.remove(ds.DATA_FILE)
        ds.STATE.clear()
        ds.STATE["project_id"] = None

    def open_settings_from(self, route):
        """Un módulo en `route` pulsa el engranaje de su barra superior; devuelve la página y la vista de Ajustes."""
        page = Page(route)
        bar = ui.build_appbar(page, get_theme_colors("HUB"), "Módulo")
        gear = [c for c in bar.actions if c.tooltip == "Ajustes y Estilos"][0]
        gear.on_click(None)
        self.assertEqual(page.routes, ["/settings"])
        page.routes.clear()
        return page, settings.build_settings_view(page)

    def back(self, view):
        view.appbar.leading.on_click(None)

    def choose_theme(self, view, mode="Clasico"):
        group = [c for c in walk(view) if type(c).__name__ == "RadioGroup"][0]
        group.value = mode
        group.on_change(None)


class VueltaTest(SettingsBase):
    def test_desde_un_modulo_el_engranaje_recuerda_de_donde_vienes(self):
        for route in ("/controlroom", "/laselecta", "/stagepass", "/balance", "/roster"):
            with self.subTest(route=route):
                self.open_settings_from(route)
                self.assertEqual(ds.STATE["settings_return"], route)

    def test_el_boton_atras_vuelve_a_la_pantalla_de_origen_y_pide_restaurarla(self):
        page, view = self.open_settings_from("/laselecta")
        self.back(view)
        self.assertEqual(page.routes, ["/laselecta"])
        self.assertEqual(ds.STATE["restore_view"], "/laselecta")

    def test_cambiar_el_tema_tambien_vuelve_a_la_pantalla_de_origen(self):
        page, view = self.open_settings_from("/controlroom")
        self.choose_theme(view, "Clasico")
        self.assertEqual(ds.get_data()["theme_mode"], "Clasico")        # el tema se guarda
        self.assertEqual(page.routes, ["/controlroom"])
        self.assertEqual(ds.STATE["restore_view"], "/controlroom")

    def test_desde_el_hub_se_vuelve_al_hub_sin_marca_de_restauracion(self):
        page, view = self.open_settings_from("/")
        self.choose_theme(view, "Vintage")
        self.assertEqual(page.routes, ["/"])
        self.assertNotIn("restore_view", ds.STATE)
        page, view = self.open_settings_from("/")
        self.back(view)
        self.assertEqual(page.routes, ["/"])

    def test_sin_saber_de_donde_vienes_se_vuelve_al_hub(self):
        page = Page("/settings")
        view = settings.build_settings_view(page)
        self.back(view)
        self.assertEqual(page.routes, ["/"])

    def test_rutas_de_vuelta_no_validas_caen_en_el_hub(self):
        for bad in (None, "", 5, ["/stagepass"], "stagepass", "//evil.com", "http://evil.com", "/settings"):
            with self.subTest(bad=bad):
                ds.STATE["settings_return"] = bad
                self.assertEqual(ui.settings_return_route(), "/")
                page = Page("/settings")
                ui.return_from_settings(page)
                self.assertEqual(page.routes, ["/"])
                self.assertNotIn("restore_view", ds.STATE)

    def test_abrir_ajustes_sin_ruta_de_pagina_usa_el_hub(self):
        page = Page(None)
        ui.open_settings(page)
        self.assertEqual((ds.STATE["settings_return"], page.routes), ("/", ["/settings"]))

    def test_la_barra_normal_sigue_volviendo_al_hub(self):
        page = Page("/stagepass")
        bar = ui.build_appbar(page, get_theme_colors("HUB"), "Módulo")
        self.assertEqual(bar.leading.tooltip, "Volver al Hub")
        bar.leading.on_click(None)
        self.assertEqual(page.routes, ["/"])

    def test_la_barra_con_on_back_usa_esa_funcion(self):
        calls = []
        bar = ui.build_appbar(Page(), get_theme_colors("HUB"), "Ajustes", show_settings=False,
                              on_back=lambda: calls.append("atrás"))
        self.assertEqual((bar.leading.tooltip, bar.actions), ("Volver", []))
        bar.leading.on_click(None)
        self.assertEqual(calls, ["atrás"])

    def test_dos_visitas_seguidas_no_se_mezclan(self):
        page, view = self.open_settings_from("/laselecta")
        self.back(view)
        ds.STATE.pop("restore_view")                                      # lo consume y borra main.py
        page, view = self.open_settings_from("/roster")
        self.back(view)
        self.assertEqual((page.routes, ds.STATE["restore_view"]), (["/roster"], "/roster"))


if __name__ == "__main__":
    unittest.main()
