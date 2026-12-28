"""Pruebas de la navegación fija (modules/shell.py) con Flet simulado: barra lateral en PC, inferior en el móvil.

En una carpeta temporal: nunca lee ni escribe el artist_os_data.json real. Que pasen NO significa que la interfaz
funcione en Flet real.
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

from modules import data_store as ds  # noqa: E402
ds.BUNDLED_FILE = ds.DATA_FILE  # sin siembra
import main  # noqa: E402
from modules import shell  # noqa: E402
from modules.theme_manager import get_theme_colors  # noqa: E402
from modules.ui_helpers import build_appbar, content_width  # noqa: E402


class Page:
    def __init__(self, width=1280, route="/stagepass"):
        self.width, self.route = width, route
        self.data = {"cleanups": []}
        self.on_resized = None
        self.routes, self.updates, self.views = [], 0, []

    def update(self):
        self.updates += 1

    def go(self, route):
        self.routes.append(route)


def walk(ctl):
    if not isinstance(ctl, fake_flet.Ctl):
        return
    yield ctl
    yield from walk(ctl.__dict__.get("content"))
    for child in ctl.__dict__.get("controls") or []:
        yield from walk(child)


def items(bar):
    """[(texto, control que se pulsa)] de una de las dos barras."""
    return [(next(c.value for c in walk(box) if type(c).__name__ == "Text"), box)
            for box in walk(bar) if box.on_click]


class ShellTest(unittest.TestCase):
    def setUp(self):
        ds._cache = None
        ds.STATE.clear()

    def build(self, width=1280, route="/stagepass", handler=None):
        self.page = Page(width, route)
        self.page.on_resized = handler
        made = []

        def actions():
            made.append(ft.IconButton("ADD"))
            return [made[-1]]
        self.body = ft.Container()
        self.view = ft.View(controls=[self.body], appbar=build_appbar(
            self.page, get_theme_colors("StagePass"), "StagePass", subtitle="Bolos", actions=actions))
        shell.decorate_view(self.page, self.view, route)
        self.made = made
        self.side, content = self.view.controls[0].controls
        self.header = content.controls[0]
        self.content = content
        return self.view

    def state(self):
        """(barra lateral, cabecera, barra superior, barra inferior): cuáles se ven."""
        return tuple(bool(c.visible) for c in (self.side, self.header, self.view.appbar, self.view.bottom_appbar))

    def test_en_pc_barra_lateral_y_cabecera_y_en_el_movil_las_otras_dos(self):
        self.build(1280)
        self.assertEqual(self.state(), (True, True, False, False))
        self.build(390)
        self.assertEqual(self.state(), (False, False, True, True))
        self.assertIs(self.content.controls[-1], self.body)

    def test_las_acciones_no_comparten_controles_entre_las_dos_cabeceras(self):
        self.build()
        self.assertEqual(len(self.made), 2)
        self.assertIsNot(self.made[0], self.made[1])

    def test_cambiar_de_ancho_cambia_de_navegacion_y_avisa_al_modulo(self):
        seen = []
        self.build(1280, handler=lambda e: seen.append(self.page.width))
        self.page.width = 1200
        self.page.on_resized(None)
        self.assertEqual((self.page.updates, seen), (0, [1200]))            # mismo aspecto: no se repinta nada
        self.page.width = 500
        self.page.on_resized(None)
        self.assertEqual((self.state(), self.page.updates, seen), ((False, False, True, True), 1, [1200, 500]))

    def test_un_fallo_del_modulo_al_cambiar_de_tamano_no_rompe_la_navegacion(self):
        def broken(e):
            raise ValueError("fallo de prueba")
        self.build(1280, handler=broken)
        self.page.width = 500
        self.page.on_resized(None)
        self.assertEqual(self.state(), (False, False, True, True))

    def test_cada_entrada_lleva_a_su_ruta_y_la_actual_no_recarga(self):
        for width, bar in ((1280, lambda: self.side), (390, lambda: self.view.bottom_appbar)):
            with self.subTest(width=width):
                self.build(width)
                for _name, box in items(bar())[:6]:
                    box.on_click(None)
                self.assertEqual(self.page.routes, ["/", "/controlroom", "/laselecta", "/balance", "/roster"])

    def test_todas_las_rutas_existen(self):
        for route, _module, _icon in shell.MODULES:
            self.assertTrue(route == "/" or route in main.ROUTES, route)

    def test_ajustes_recuerda_de_donde_vienes(self):
        self.build()
        dict(items(self.side))["Ajustes"].on_click(None)
        self.assertEqual((self.page.routes, ds.STATE["settings_return"]), (["/settings"], "/stagepass"))

    def test_estando_en_ajustes_no_se_pisa_la_pantalla_de_vuelta(self):
        ds.STATE["settings_return"] = "/roster"
        self.build(route="/settings")
        dict(items(self.side))["Ajustes"].on_click(None)
        self.assertEqual((self.page.routes, ds.STATE["settings_return"]), ([], "/roster"))

    def test_la_ruta_antigua_de_lyricraft_marca_controlroom(self):
        self.build(route="/lyricraft")
        self.assertIsNotNone(dict(items(self.side))["ControlRoom"].bgcolor)
        self.assertIsNone(dict(items(self.side))["Inicio"].bgcolor)

    def test_solo_letra_oculta_la_navegacion_y_vuelve(self):
        for width, back in ((1280, (True, True, False, False)), (390, (False, False, True, True))):
            with self.subTest(width=width):
                self.build(width)
                shell.set_nav_visible(self.page, False)
                self.assertEqual(self.state(), (False,) * 4)
                shell.set_nav_visible(self.page, True)
                self.assertEqual(self.state(), back)

    def test_sin_appbar_no_hay_cabecera(self):
        page, body = Page(route="/"), ft.Container()
        view = ft.View(controls=[body])
        shell.decorate_view(page, view, "/")
        self.assertEqual(view.controls[0].controls[1].controls, [body])
        page.width = 390
        page.on_resized(None)                                # no falla sin barra superior

    def test_ocultar_sin_navegacion_montada_no_hace_nada(self):
        shell.set_nav_visible(Page(), False)

    def test_el_ancho_del_contenido_descuenta_la_barra_lateral(self):
        self.assertEqual([content_width(Page(w)) for w in (1280, 390, None)], [1072, 390, None])

    def show(self, page, route):
        """Abre una pantalla sin esperar al temporizador; devuelve (vista, función que retira la vieja)."""
        view = ft.View()
        with mock.patch.object(shell.threading, "Timer") as timer:
            shell.show_view(page, view, route)
        _delay, fn, args = timer.call_args.args
        return view, lambda: fn(*args)

    def test_la_pantalla_vieja_sigue_debajo_hasta_que_se_retira(self):
        page = Page()
        first, retire = self.show(page, "/")
        self.assertEqual((page.views, page.updates), ([first], 1))
        retire()
        self.assertEqual(page.views, [first])                 # en Inicio, atrás cierra la app: no hay nada debajo
        module, retire = self.show(page, "/roster")
        self.assertEqual(page.views, [first, module])
        retire()
        self.assertEqual((len(page.views), page.views[0].route, page.views[1]), (2, "/", module))
        home, retire = self.show(page, "/")
        self.assertEqual(page.views, [module, home])
        retire()
        self.assertEqual(page.views, [home])

    def test_navegar_deprisa_no_retira_la_pantalla_nueva_ni_acumula(self):
        page = Page()
        _first, retire_first = self.show(page, "/")
        second, retire_second = self.show(page, "/roster")
        third, retire_third = self.show(page, "/balance")
        updates = page.updates
        retire_first()
        retire_second()
        self.assertEqual((page.views, page.updates), ([second, third], updates))
        retire_third()
        self.assertEqual((len(page.views), page.views[-1]), (2, third))

    def test_la_misma_ruta_dos_veces_no_repite_identificador(self):
        page = Page()
        self.show(page, "/settings")
        self.show(page, "/settings")
        self.assertEqual(len({v.route for v in page.views}), 2)

    def test_si_la_ventana_ya_se_ha_cerrado_no_falla(self):
        page = Page()
        _view, retire = self.show(page, "/roster")
        page.update = mock.Mock(side_effect=RuntimeError("cerrada"))
        retire()

    def test_atras_vuelve_a_inicio_y_en_inicio_no_hace_nada(self):
        with mock.patch.object(main, "show_loading"), mock.patch.object(main, "install_snack"), \
                mock.patch.object(main.native_audio, "install"), mock.patch.object(main.media_access, "install"):
            page = Page(route="/roster")
            page.overlay = []
            main.main(page)
        page.routes.clear()
        page.on_view_pop(None)
        page.route = "/"
        page.on_view_pop(None)
        self.assertEqual(page.routes, ["/"])
        page.route, ds.STATE["settings_return"] = "/settings", "/balance"
        page.on_view_pop(None)
        self.assertEqual(page.routes, ["/", "/balance"])


if __name__ == "__main__":
    unittest.main()
