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
        contacts_col = view.controls[0].content.controls[2]
        juan_card = contacts_col.controls[0]
        delete_btn = juan_card.content.content.controls[2].controls[3]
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


if __name__ == "__main__":
    unittest.main()
