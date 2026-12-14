"""Pantalla de carga del arranque (tarea 4 del backlog del móvil) con Flet simulado.

Comprueba el orden: «Cargando…» se envía a la pantalla antes de importar las pantallas de los módulos, y el overlay
ya está completo en ese primer update(). En una carpeta temporal: nunca lee ni escribe el artist_os_data.json real.
Que pase NO significa que se vea en Flet real ni dice cuánto tarda.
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
ft.ThemeMode = fake_flet._Names()  # enum que fake_flet no trae

from modules import data_store as ds  # noqa: E402
ds.BUNDLED_FILE = ds.DATA_FILE  # sin siembra
import main  # noqa: E402

VIEW_MODULES = ("modules.hub", "modules.controlroom", "modules.laselecta", "modules.stagepass", "modules.balance",
                "modules.roster", "modules.settings", "modules.sync_ui")
LOADED_BY_IMPORT = [m for m in VIEW_MODULES if m in sys.modules]   # justo después de importar main


class Page:
    def __init__(self):
        self.overlay, self.controls, self.views = [], [], []
        self.data = None
        self.platform = self.route = self.on_resized = None
        self.width, self.height = 1000, 800
        self.snapshots = []          # en cada update(): (pantallas ya importadas, controles, tamaño del overlay)
        self.went_to = []

    def add(self, *controls):
        self.controls.extend(controls)

    def update(self):
        loaded = [m for m in VIEW_MODULES if m in sys.modules]
        self.snapshots.append((loaded, list(self.controls), len(self.overlay)))

    def go(self, route):
        self.went_to.append(route)


def texts(ctl):
    """Todos los Text de un árbol de controles simulados."""
    found = [ctl.value] if isinstance(ctl, ft.Text) else []
    for child in ([ctl.content] if ctl.content is not None else []) + list(ctl.controls or []):
        found += texts(child)
    return found


class LoadingScreenTest(unittest.TestCase):
    def test_importar_main_no_importa_las_pantallas(self):
        self.assertEqual(LOADED_BY_IMPORT, [])

    def test_cargando_sale_antes_de_importar_las_pantallas(self):
        page = Page()
        main.main(page)
        loaded, controls, overlay = page.snapshots[0]
        self.assertEqual(loaded, [], "las pantallas se importaron antes de enseñar «Cargando…»")
        self.assertIn("Cargando…", [t for c in controls for t in texts(c)])
        self.assertEqual(overlay, len(page.overlay), "se añadió algo al overlay después del primer update()")
        # Después ya están todas, y main sigue yendo al Hub como antes
        self.assertEqual([m for m in VIEW_MODULES if m not in sys.modules], [])
        self.assertEqual(page.went_to, ["/"])
        self.assertIsNotNone(page.on_route_change)

    def test_las_rutas_cargan_las_pantallas_si_hace_falta(self):
        self.assertEqual(set(main.load_views()), {"hub", "controlroom", "laselecta", "stagepass", "balance",
                                                  "roster", "settings", "sync"})
        self.assertIs(main.load_views(), main.load_views())


if __name__ == "__main__":
    unittest.main()
