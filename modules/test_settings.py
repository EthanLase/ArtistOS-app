"""Pruebas de los Ajustes y de la vuelta a la pantalla de la que venías, con Flet simulado.

Usa los módulos reales (settings, ui_helpers, data_store, theme_manager) sobre modules/fake_flet.py, en una
carpeta temporal: nunca lee ni escribe el artist_os_data.json real. Que pasen NO prueba cómo se ve en Flet real.
"""
import os
import sys
import tempfile
import unittest
from unittest import mock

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


class TemaTest(SettingsBase):
    """Identidad visual de los tres modos: Sesión (Oscuro), Cursor (Clásico) y Cinta (Vintage)."""
    MODULES = ("HUB", "LyriCraft", "LaSelecta", "StagePass", "Balance", "Roster")
    MODES = ("Oscuro", "Clasico", "Vintage")
    BRAND = {"Oscuro": "#19C2C9", "Clasico": "#6D4AFF", "Vintage": "#6B2D5C"}

    def set_mode(self, mode):
        ds.get_data()["theme_mode"] = mode

    def test_los_modos_validos_y_la_caida_a_oscuro(self):
        from modules.theme_manager import VALID_MODES, get_theme_mode, set_theme_mode
        self.assertEqual(VALID_MODES, self.MODES)
        set_theme_mode("Vintage")
        self.assertEqual(get_theme_mode(), "Vintage")
        for retirado in ("Sesion", "Inventado", None, 5):                   # «Sesion» fue una prueba, ya es Oscuro
            self.set_mode(retirado)
            self.assertEqual(get_theme_mode(), "Oscuro")

    def test_todos_los_modos_y_modulos_dan_las_mismas_claves(self):
        self.set_mode("Oscuro")
        claves = set(get_theme_colors("HUB"))
        for mode in self.MODES:
            self.set_mode(mode)
            for module in self.MODULES:
                with self.subTest(mode=mode, module=module):
                    self.assertEqual(set(get_theme_colors(module)), claves)

    def test_cada_modo_tiene_su_marca_y_las_esquinas_de_sesion_en_todos(self):
        for mode in self.MODES:
            self.set_mode(mode)
            for module in self.MODULES:
                theme = get_theme_colors(module)
                self.assertEqual((theme["brand"], theme["radius"]), (self.BRAND[mode], 4))
            self.assertEqual(get_theme_colors("HUB")["accent"], self.BRAND[mode])

    def test_claro_solo_en_clasico_y_vintage(self):
        from modules.theme_manager import LIGHT_MODES
        self.assertEqual(LIGHT_MODES, ("Clasico", "Vintage"))
        for mode, light in (("Oscuro", False), ("Clasico", True), ("Vintage", True)):
            self.set_mode(mode)
            self.assertEqual(get_theme_colors("LaSelecta")["light"], light)

    def test_el_hub_es_neutro_y_los_modulos_se_tiñen_cada_uno_de_lo_suyo(self):
        base = {"Oscuro": "#0e1013", "Clasico": "#ffffff", "Vintage": "#ede3cf"}
        for mode in self.MODES:
            self.set_mode(mode)
            hub = get_theme_colors("HUB")
            self.assertEqual(hub["bg_main"], base[mode])
            fondos = {m: get_theme_colors(m)["bg_main"] for m in self.MODULES[1:]}
            self.assertEqual(len(set(fondos.values())), 5, mode)
            self.assertTrue(all(f != hub["bg_main"] for f in fondos.values()), mode)
            for module in self.MODULES:
                theme = get_theme_colors(module)
                for key in ("bg_main", "surface_bg", "card_bg", "appbar_bg", "dropdown_bg", "border_color"):
                    self.assertRegex(theme[key], r"^#[0-9a-f]{6}$")
        self.set_mode("Oscuro")
        r, g, b = (int(get_theme_colors("LaSelecta")["bg_main"][i:i + 2], 16) for i in (1, 3, 5))
        self.assertTrue(r > b)                                                # naranja: más rojo que azul

    def test_el_texto_se_lee_sobre_el_fondo_en_todos_los_modos(self):
        def lum(c):
            def ch(v):
                v = v / 255
                return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
            r, g, b = (ch(int(c[i:i + 2], 16)) for i in (1, 3, 5))
            return 0.2126 * r + 0.7152 * g + 0.0722 * b

        def contraste(a, b):
            la, lb = sorted((lum(a), lum(b)), reverse=True)
            return (la + 0.05) / (lb + 0.05)
        for mode in self.MODES:
            self.set_mode(mode)
            for module in self.MODULES:
                theme = get_theme_colors(module)
                for fondo in ("bg_main", "surface_bg", "card_bg"):
                    with self.subTest(mode=mode, module=module, fondo=fondo):
                        self.assertGreater(contraste(theme["text_primary"], theme[fondo]), 7)
                        self.assertGreater(contraste(theme["text_secondary"], theme[fondo]), 3.5)
                with self.subTest(mode=mode, module=module, boton=True):      # texto blanco de los botones
                    self.assertGreater(contraste(theme["on_button"], theme["button_bg"]), 4.5)

    def test_cada_modo_trae_su_tipografia_y_hay_archivo_para_cada_una(self):
        from modules.theme_manager import FONT_FILES, FONTS
        esperado = {"Oscuro": ("IBM Plex Sans Condensed", "IBM Plex Sans"), "Clasico": ("Space Grotesk", "Inter"),
                    "Vintage": ("Fraunces", "DM Mono")}
        for mode, (head, body) in esperado.items():
            self.set_mode(mode)
            theme = get_theme_colors("LaSelecta")
            self.assertEqual((theme["font_head"], theme["font_body"]), (head, body))
            self.assertEqual((FONTS[mode]["head"], FONTS[mode]["body"]), (head, body))
            self.assertIn(head, FONT_FILES)
            self.assertIn(body, FONT_FILES)

    def test_solo_se_registran_las_fuentes_que_existen(self):
        import tempfile
        from modules.theme_manager import FONT_FILES, available_fonts
        self.assertEqual(available_fonts(os.path.join(TMP, "no_existe")), FONT_FILES)   # app empaquetada: todas
        assets = tempfile.mkdtemp(dir=TMP)
        self.assertEqual(available_fonts(assets), {})                                    # carpeta sin fuentes
        os.makedirs(os.path.join(assets, "fonts"))
        archivo = FONT_FILES["Fraunces"]
        with open(os.path.join(assets, archivo), "wb") as f:
            f.write(b"x")
        self.assertEqual(available_fonts(assets), {"Fraunces": archivo})

    def test_los_archivos_de_fuente_del_repositorio_existen_y_tienen_licencia(self):
        from modules.theme_manager import FONT_FILES, available_fonts
        assets = os.path.join(os.path.dirname(HERE), "assets")
        self.assertEqual(available_fonts(assets), FONT_FILES)
        for path in FONT_FILES.values():
            self.assertTrue(path.endswith(".ttf") and "[" not in path, path)      # sin corchetes: van en una URL
        self.assertGreaterEqual(len(os.listdir(os.path.join(assets, "fonts", "licenses"))), 6)

    def test_la_mezcla_de_colores(self):
        from modules.theme_manager import _mix
        self.assertEqual(_mix("#000000", "#ffffff", 0), "#000000")
        self.assertEqual(_mix("#000000", "#ffffff", 1), "#ffffff")
        self.assertEqual(_mix("#102030", "#ffffff", 0.0), "#102030")

    def test_el_reproductor_lleva_la_marca_aunque_estes_en_un_modulo(self):
        from modules.theme_manager import get_player_colors
        for mode in ("Oscuro", "Clasico"):
            self.set_mode(mode)
            self.assertEqual(get_player_colors("LaSelecta"), get_theme_colors("HUB"))
        self.set_mode("Vintage")                                              # Cinta: barra rellena de ciruela
        barra = get_player_colors("LaSelecta")
        self.assertEqual((barra["surface_bg"], barra["accent"]), ("#6B2D5C", "#f7f1e3"))
        self.assertEqual(barra["text_primary"], "#f7f1e3")

    def test_botones_y_campos_usan_las_esquinas_del_tema(self):
        for mode in self.MODES:
            self.set_mode(mode)
            theme = get_theme_colors("LaSelecta")
            self.assertIsNotNone(ui.btn(theme, "Ok").style)
            self.assertEqual(ui.btn(theme, "Ok", style="propio").style, "propio")   # no pisa un style propio
            self.assertEqual(ui.field(theme, "x").border_radius, 4)
            self.assertEqual(ui.radius(theme, 8), 4)
        self.assertEqual(ui.radius({}, 8), 8)                                  # un tema sin esquinas: la de siempre
        self.assertIsNone(ui.btn({"button_bg": "#000"}, "Ok").style)

    def test_ajustes_ofrece_los_tres_modos_y_elegir_uno_vuelve_a_la_pantalla_de_origen(self):
        page, view = self.open_settings_from("/laselecta")
        valores = [c.value for c in walk(view) if type(c).__name__ == "Radio"]
        self.assertEqual(valores, list(self.MODES))
        self.choose_theme(view, "Vintage")
        self.assertEqual(ds.get_data()["theme_mode"], "Vintage")
        self.assertEqual(page.routes, ["/laselecta"])


class DatosTest(SettingsBase):
    """«Dónde están tus datos» (tarea 10 de LaSelecta). No prueba que el explorador se abra de verdad."""

    def view(self, platform):
        page = Page("/settings")
        page.platform = platform
        page.opened = []
        page.open = page.opened.append
        return page, settings.build_settings_view(page)

    def textos(self, view):
        return "\n".join(str(c.value) for c in walk(view.controls[0]) if type(c).__name__ == "Text")

    def boton_abrir(self, view):
        return [c for c in walk(view.controls[0])
                if type(c).__name__ == "ElevatedButton" and c.args and c.args[0] == "Abrir la carpeta"]

    def test_las_rutas_son_las_de_la_app(self):
        places = settings.data_places()
        self.assertEqual((places["folder"], places["json"]), (ds.BASE_DIR, ds.DATA_FILE))
        self.assertEqual(places["catalog"], os.path.join(ds.BASE_DIR, "artist_os_catalog.db"))

    def test_en_el_pc_se_ven_las_rutas_y_el_boton_abre_la_carpeta(self):
        _page, view = self.view("WINDOWS")
        texto = self.textos(view)
        for parte in (ds.BASE_DIR, "artist_os_data.json", "artist_os_catalog.db"):
            self.assertIn(parte, texto)
        [boton] = self.boton_abrir(view)
        with mock.patch.object(settings, "open_with_system") as abrir:
            boton.on_click(None)
        abrir.assert_called_once_with(ds.BASE_DIR)

    def test_en_android_se_ven_las_rutas_sin_el_boton(self):
        _page, view = self.view("ANDROID")
        self.assertIn(ds.BASE_DIR, self.textos(view))
        self.assertEqual(self.boton_abrir(view), [])

    def test_en_windows_una_carpeta_se_abre_con_el_explorador(self):
        """os.startfile con una carpeta no abrió nada en el PC del autor: las carpetas van por explorer."""
        carpeta = tempfile.mkdtemp(dir=TMP)
        archivo = os.path.join(carpeta, "nota.txt")
        open(archivo, "w").close()
        with mock.patch.object(ui.sys, "platform", "win32"), mock.patch.object(ui.subprocess, "Popen") as popen, \
                mock.patch.object(ui.os, "startfile", create=True) as startfile:
            ui.open_with_system(carpeta)
            popen.assert_called_once_with(["explorer", os.path.normpath(carpeta)])
            startfile.assert_not_called()
            ui.open_with_system(archivo)                                  # un archivo, con su programa
            startfile.assert_called_once_with(archivo)

    def test_si_no_se_puede_abrir_la_carpeta_se_dice(self):
        page, _view = self.view("WINDOWS")
        with mock.patch.object(settings, "open_with_system", side_effect=OSError("sin explorador")), \
                self.assertLogs("artistos.settings", "WARNING"):
            settings.open_data_folder(page)
        [aviso] = page.opened
        self.assertIn("sin explorador", aviso.content.value)

    def test_una_carpeta_en_la_nube_lleva_aviso(self):
        with mock.patch.object(settings.catalog, "cloud_service", return_value="OneDrive"):
            _page, view = self.view("WINDOWS")
        self.assertIn("OneDrive", self.textos(view))
        with mock.patch.object(settings.catalog, "cloud_service", return_value=None):
            _page, view = self.view("WINDOWS")
        self.assertNotIn("sincroniza", self.textos(view))

    def test_enseñar_donde_esta_el_catalogo_no_lo_crea(self):
        self.view("WINDOWS")
        self.assertFalse(os.path.exists(os.path.join(ds.BASE_DIR, "artist_os_catalog.db")))


if __name__ == "__main__":
    unittest.main()
