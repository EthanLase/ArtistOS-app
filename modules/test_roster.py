"""Pruebas de Roster con Flet simulado: al borrar un contacto no quedan vínculos huérfanos.

Usa los módulos reales de la app sobre modules/fake_flet.py, en una carpeta temporal: nunca lee
ni escribe el artist_os_data.json real.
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

from modules import data_store as ds  # noqa: E402
ds.BUNDLED_FILE = ds.DATA_FILE  # sin siembra
from modules import roster  # noqa: E402


def sample_data():
    return {
        "contacts": [{"id": "c_juan", "name": "Juan", "role": "Beatmaker"},
                     {"id": "c_ana", "name": "Ana", "role": "Diseñadora"}],
        "events": [{"id": "e1", "title": "Bolo", "contacts_linked": ["c_juan", "c_ana"]},
                   {"id": "e2", "title": "Otro", "contacts_linked": ["c_ana"]}],
        "projects": [
            {"id": "p1", "name": "Álbum", "team": [{"contact_id": "c_juan", "role": "Mezcla"},
                                                   {"contact_id": "c_ana", "role": "Portada"}]},
            {"id": "p2", "name": "Single", "team": [{"contact_id": "c_juan", "role": "Productor"}]},
            {"id": "p3", "name": "Sin equipo"},
        ],
    }


class Page:
    def __init__(self):
        self.opened = []
        self.data = {"cleanups": []}
        self.width = 1000

    def update(self):
        pass

    def open(self, ctl):
        self.opened.append(ctl)

    def close(self, ctl):
        pass


def rows(view):
    """{nombre: fila} de los contactos en pantalla, en su orden."""
    contacts_col = view.controls[0].content.controls[1]
    if len(contacts_col.controls) < 2:
        return {}
    boxes = contacts_col.controls[1].content.controls
    return {box.content.controls[1].controls[0].value: box.content for box in boxes}


class UnlinkContactTest(unittest.TestCase):
    def test_quita_el_contacto_de_bolos_y_equipos_y_deja_el_resto(self):
        data = sample_data()
        roster.unlink_contact(data, "c_juan")
        self.assertEqual([e["contacts_linked"] for e in data["events"]], [["c_ana"], ["c_ana"]])
        self.assertEqual(data["projects"][0]["team"], [{"contact_id": "c_ana", "role": "Portada"}])
        self.assertEqual(data["projects"][1]["team"], [])
        self.assertNotIn("team", data["projects"][2])

    def test_tolera_equipos_mal_formados(self):
        data = {"events": [], "projects": [{"team": "texto"}, {"team": ["basura", {"contact_id": "c_juan"}]}]}
        roster.unlink_contact(data, "c_juan")
        self.assertEqual(data["projects"][0]["team"], "texto")
        self.assertEqual(data["projects"][1]["team"], ["basura"])


class DeleteContactTest(unittest.TestCase):
    def setUp(self):
        ds._cache = None
        os.makedirs(os.path.dirname(ds.DATA_FILE), exist_ok=True)
        with open(ds.DATA_FILE, "w", encoding="utf-8") as f:
            json.dump(sample_data(), f)

    def test_borrar_desde_la_vista_desvincula_bolos_y_proyectos(self):
        page = Page()
        view = roster.build_roster_view(page, fake_flet.Ctl())
        delete_btn = rows(view)["Juan"].controls[-1].controls[3]
        self.assertEqual(delete_btn.tooltip, "Eliminar")
        delete_btn.on_click(None)
        dlg = page.opened[-1]
        self.assertIn("de los proyectos", dlg.content.value)
        dlg.actions[1].on_click(None)  # «Eliminar»

        with open(ds.DATA_FILE, encoding="utf-8") as f:
            disk = json.load(f)
        self.assertEqual([c["id"] for c in disk["contacts"]], ["c_ana"])
        self.assertEqual([e["contacts_linked"] for e in disk["events"]], [["c_ana"], ["c_ana"]])
        self.assertEqual(disk["projects"][0]["team"], [{"contact_id": "c_ana", "role": "Portada"}])
        self.assertEqual(disk["projects"][1]["team"], [])

    def build(self, width=1280):
        self.page = Page()
        self.page.width = width
        self.view = roster.build_roster_view(self.page, fake_flet.Ctl())
        return rows(self.view)

    def test_salen_por_orden_alfabetico_y_se_buscan_por_nombre_o_rol_sin_acentos(self):
        self.assertEqual(list(self.build()), ["Ana", "Juan"])
        search = self.view.controls[0].content.controls[0]
        for text, expected in (("disenadora", ["Ana"]), ("JUAN beat", ["Juan"]), ("nadie", []), ("", ["Ana", "Juan"])):
            with self.subTest(text=text):
                search.value = text
                search.on_change(None)
                self.assertEqual(list(rows(self.view)), expected)

    def test_un_dato_en_blanco_no_se_enseña_como_na_ni_deja_boton(self):
        data = sample_data()
        data["contacts"][0].update(phone="+34 600", email="N/A")
        ds._cache = None
        with open(ds.DATA_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f)
        row = self.build()["Juan"]
        self.assertEqual([c.value for c in row.controls[2:4]], ["+34 600", "Sin correo"])
        self.assertEqual([b.tooltip for b in row.controls[-1].controls], ["Llamar", None, "Editar", "Eliminar"])
        opened = []
        self.page.launch_url = opened.append
        row.controls[-1].controls[0].on_click(None)
        self.assertEqual(opened, ["tel:+34600"])

    def test_en_el_movil_la_fila_no_lleva_columnas(self):
        self.assertEqual(len(self.build(390)["Juan"].controls), 3)

    def test_iniciales(self):
        self.assertEqual([roster.initials(n) for n in ("Marta Ríos Gil", "leo", "", None)], ["MR", "L", "?", "?"])


if __name__ == "__main__":
    unittest.main()
