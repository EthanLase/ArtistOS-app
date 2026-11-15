"""Pruebas del Hub con Flet simulado: solo lista proyectos y «Abrir» lleva a ControlRoom › Producer.

Usa los módulos reales de la app sobre modules/fake_flet.py, en una carpeta temporal: nunca lee
ni escribe el artist_os_data.json real. Que pasen NO significa que la interfaz funcione en Flet real.
"""
import json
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
ds.MUSIC_DIR = os.path.join(TMP, "Proyectos")
from modules import controlroom as cr  # noqa: E402
from modules import hub  # noqa: E402


def sample_data():
    return {"projects": [
        {"id": "proj_a", "name": "Álbum A", "module": "LyriCraft", "status": "Mezcla", "target_date": "2027-03-01",
         "tracks": [{"title": "Intro"}], "subfolders": [{"name": "Demos", "tracks": [{"title": "Demo"}]}]},
        {"id": "proj_b", "name": "Single B", "module": "LyriCraft", "status": "", "tracks": [], "subfolders": []},
    ]}


class Page:
    def __init__(self):
        self.overlay, self.opened, self.routes = [], [], []
        self.data = {"cleanups": []}
        self.width, self.height = 1000, 800
        self.route = self.platform = self.on_resized = None

    def update(self):
        pass

    def open(self, ctl):
        self.opened.append(ctl)

    def close(self, ctl):
        pass

    def go(self, route):
        self.routes.append(route)


def walk(ctl):
    if not isinstance(ctl, fake_flet.Ctl):
        return
    yield ctl
    for attr in ("content", "title", "leading", "label"):
        yield from walk(ctl.__dict__.get(attr))
    for attr in ("controls", "actions"):
        for child in ctl.__dict__.get(attr) or []:
            yield from walk(child)


class HubTest(unittest.TestCase):
    def setUp(self):
        ds._cache = None
        ds.STATE.clear()
        ds.STATE["project_id"] = None
        self.write(sample_data())

    def write(self, data):
        os.makedirs(os.path.dirname(ds.DATA_FILE), exist_ok=True)
        with open(ds.DATA_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f)
        ds._cache = None

    def build(self):
        self.page = Page()
        self.view = hub.build_hub_view(self.page)
        self.projects_col = self.view.controls[0].content.controls[6].content
        return self.view

    def cards(self):
        """{nombre: (botón Abrir, textos de la segunda fila)}"""
        out = {}
        for card in self.projects_col.controls:
            first, second = card.content.content.controls
            name, open_btn = first.controls
            chip, count, summary = second.controls
            out[name.value] = (open_btn, [chip.label.value, count.value, summary.value])
        return out

    def test_lista_los_proyectos_con_controlroom_y_estado_fecha(self):
        self.build()
        cards = self.cards()
        self.assertEqual(list(cards), ["Álbum A", "Single B"])
        self.assertEqual(cards["Álbum A"][1], ["ControlRoom", "2 Temas", "Mezcla · 2027-03-01"])
        self.assertEqual(cards["Single B"][1], ["ControlRoom", "0 Temas", "Activo"])
        self.assertEqual(cards["Álbum A"][0].args[0], "Abrir")

    def test_no_se_puede_crear_ni_borrar_desde_el_hub(self):
        self.build()
        kinds = [type(c).__name__ for c in walk(self.view)]
        self.assertNotIn("TextField", kinds)
        icons = [c.icon for c in walk(self.view) if type(c).__name__ == "IconButton"]
        self.assertNotIn(ft.Icons.DELETE_OUTLINE, icons)
        texts = [c.args[0] for c in walk(self.view) if type(c).__name__ == "ElevatedButton" and c.args]
        self.assertEqual(texts, ["Abrir", "Abrir"])
        self.assertFalse(hasattr(hub, "OPENABLE"))

    def test_abrir_lleva_a_producer_con_el_album_y_sin_escribir_el_json(self):
        ds.STATE["controlroom_tab"] = cr.TAB_LYRICRAFT  # la última vez se usó LyriCraft
        with open(ds.DATA_FILE, encoding="utf-8") as f:
            before = f.read()
        saves = []
        original, ds.save_data = ds.save_data, lambda *a, **k: saves.append(1)
        try:
            self.build()
            self.cards()["Single B"][0].on_click(None)
        finally:
            ds.save_data = original
        self.assertEqual(self.page.routes, ["/controlroom"])  # aunque "module" siga siendo "LyriCraft"
        self.assertEqual(ds.STATE["project_id"], "proj_b")
        self.assertEqual(ds.STATE["controlroom_tab"], cr.TAB_PRODUCER)
        self.assertEqual(saves, [])
        with open(ds.DATA_FILE, encoding="utf-8") as f:
            self.assertEqual(f.read(), before)

    def test_controlroom_abre_en_producer_con_ese_album_desplegado(self):
        self.build()
        self.cards()["Single B"][0].on_click(None)
        page = Page()
        page.route = "/controlroom"
        view = cr.build_controlroom_view(page, fake_flet.Ctl())
        tabs = view.controls[0].content
        self.assertEqual(tabs.selected_index, cr.TAB_PRODUCER)
        tree = tabs.tabs[0].content.content.content.controls[2]
        expanded = {c.title.controls[0].value: c.initially_expanded for c in tree.controls}
        self.assertEqual(expanded, {"Álbum A": False, "Single B": True})

    def test_sin_proyectos_explica_donde_crearlos(self):
        self.write({"projects": []})
        self.build()
        self.assertEqual([c.value for c in self.projects_col.controls], ["Crea tu primer proyecto en ControlRoom"])

    def test_las_tarjetas_de_modulo_siguen_llevando_a_cada_modulo(self):
        self.build()
        modules_row = self.view.controls[0].content.controls[3]
        for gd in modules_row.controls:
            gd.on_tap(None)
        self.assertEqual(self.page.routes, ["/controlroom", "/laselecta", "/stagepass", "/balance", "/roster"])


if __name__ == "__main__":
    unittest.main()
