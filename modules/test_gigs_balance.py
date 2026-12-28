"""Pruebas de StagePass y Balance con Flet simulado: próximos y pasados, edición de un bolo y qué suma en las cuentas.

Usa los módulos reales de la app sobre modules/fake_flet.py, en una carpeta temporal: nunca lee ni escribe el
artist_os_data.json real. Que pasen NO significa que la interfaz funcione en Flet real.
"""
import datetime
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
from modules import balance, stagepass  # noqa: E402
from modules.ui_helpers import fmt_date  # noqa: E402

TODAY = datetime.date.today()


def day(n):
    return (TODAY + datetime.timedelta(days=n)).isoformat()


def sample_data():
    def evt(key, title, n, cache, status):
        return {"id": key, "title": title, "date": day(n), "venue": "Sala", "cache": cache, "status": status,
                "contacts_linked": []}

    def fin(key, *amounts):
        return {"id": f"f_{key}", "event_id": key, "title": f"Finanzas: {key}", "income": 0,
                "expenses": [{"concept": f"Gasto {i}", "amount": a} for i, a in enumerate(amounts)]}
    return {
        "schema_version": ds.SCHEMA_VERSION,
        "contacts": [{"id": "c1", "name": "Ana", "role": "Técnica"}],
        "events": [evt("ok", "Festival", 20, 1200.0, "Confirmado"), evt("old", "Sala vieja", -30, 450.0, "Confirmado"),
                   evt("maybe", "Aniversario", 5, 600.0, "Pendiente"), evt("no", "Teloneros", 40, 800.0, "Cancelado")],
        "finances": [fin("ok", 140, 135.5), fin("old", 150), fin("maybe", 88), fin("no", 30)],
    }


class Page:
    def __init__(self, width=1280):
        self.opened, self.closed = [], []
        self.data = {"cleanups": []}
        self.width = width

    def update(self):
        pass

    def open(self, ctl):
        self.opened.append(ctl)

    def close(self, ctl):
        self.closed.append(ctl)


def walk(ctl):
    if not isinstance(ctl, fake_flet.Ctl):
        return
    yield ctl
    yield from walk(ctl.__dict__.get("content"))
    for child in ctl.__dict__.get("controls") or []:
        yield from walk(child)


def texts(ctl):
    return [c.value for c in walk(ctl) if type(c).__name__ == "Text"]


class Base(unittest.TestCase):
    def setUp(self):
        self.write(sample_data())

    def write(self, data):
        ds._cache = None
        os.makedirs(os.path.dirname(ds.DATA_FILE), exist_ok=True)
        with open(ds.DATA_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f)

    def on_disk(self):
        with open(ds.DATA_FILE, encoding="utf-8") as f:
            return json.load(f)


class SplitEventsTest(unittest.TestCase):
    def test_hoy_y_lo_que_no_tiene_fecha_valida_son_proximos(self):
        today = datetime.date(2027, 1, 10)
        events = [{"id": i, "date": d} for i, d in enumerate(
            ("2027-01-09", "2027-01-10", "2027-02-01", "", None, "mañana", "2026-05-01"))]
        upcoming, past = ds.split_events(events, today)
        self.assertEqual([e["id"] for e in past], [0, 6])                 # el más reciente primero
        self.assertEqual({e["id"] for e in upcoming}, {1, 2, 3, 4, 5})
        self.assertLess([e["id"] for e in upcoming].index(1), [e["id"] for e in upcoming].index(2))


class BalanceTest(Base):
    def test_solo_suman_los_confirmados(self):
        t = ds.balance_totals()
        self.assertEqual((t["income"], t["expenses"], t["net"], t["confirmed"]), (1650.0, 425.5, 1224.5, 2))
        self.assertEqual((t["pending_income"], t["pending"]), (600.0, 1))

    def test_un_expediente_sin_bolo_cuenta_como_confirmado(self):
        data = sample_data()
        data["finances"].append({"id": "f_x", "event_id": "borrado", "income": 100, "expenses": []})
        self.write(data)
        self.assertEqual(ds.balance_totals()["income"], 1750.0)

    def test_sin_bolos_todo_es_cero(self):
        self.write({"schema_version": ds.SCHEMA_VERSION})
        t = ds.balance_totals()
        self.assertEqual((t["income"], t["net"], t["pending"]), (0.0, 0.0, 0))

    def test_la_pantalla_separa_lo_pendiente_y_no_enseña_dinero_de_un_cancelado(self):
        for width in (1280, 390):
            with self.subTest(width=width):
                view = balance.build_balance_view(Page(width), None)
                shown = texts(view.controls[0])
                for value in ("1.650,00 €", "425,50 €", "1.224,50 €", "600,00 €", "2 bolos confirmados", "1 bolo pendiente"):
                    self.assertIn(value, shown)
                self.assertNotIn("800,00 €", shown)
                self.assertIn("—", shown)

    def test_pulsar_un_bolo_enseña_y_esconde_sus_gastos(self):
        view = balance.build_balance_view(Page(), None)
        list_box = view.controls[0].content.controls[1]

        def press(title):
            row = next(c for c in walk(list_box) if c.tooltip == "Ver los gastos" and title in texts(c))
            row.on_click(None)
        press("Festival")
        self.assertIn("135,50 €", texts(list_box))
        press("Festival")
        self.assertNotIn("135,50 €", texts(list_box))


class StagePassTest(Base):
    def build(self, width=1280):
        self.page = Page(width)
        self.view = stagepass.build_stagepass_view(self.page, None)
        self.tabs_box, self.events_col = self.view.controls[0].content.controls

    def titles(self):
        known = ("Festival", "Sala vieja", "Aniversario", "Teloneros", "Nuevo nombre")
        return [t for card in self.events_col.controls for t in texts(card) if t in known]

    def show_past(self):
        options = [c for c in walk(self.tabs_box) if c.on_click]
        options[1].on_click(None)

    def edit(self, index=0):
        buttons = [c for c in walk(self.events_col.controls[index]) if type(c).__name__ == "IconButton"]
        buttons[0].on_click(None)
        dlg = self.page.opened[-1]
        _gap, self.title, row, self.venue, self.cache = dlg.content.controls[:5]
        self.date, self.status = row.controls
        self.save = lambda: dlg.actions[1].on_click(None)
        return dlg

    def test_los_pasados_no_salen_entre_los_proximos(self):
        self.build()
        self.assertEqual(self.titles(), ["Aniversario", "Festival", "Teloneros"])
        self.assertEqual([t for t in texts(self.tabs_box)], ["Próximos (3)", "Pasados (1)"])
        self.show_past()
        self.assertEqual(self.titles(), ["Sala vieja"])

    def test_se_puede_corregir_el_nombre_la_fecha_y_la_sala(self):
        self.build()
        dlg = self.edit()
        self.assertEqual((self.title.value, self.date.value, self.cache.value), ("Aniversario", day(5), "600"))
        self.title.value, self.date.value, self.venue.value = " Nuevo nombre ", day(-1), ""
        self.cache.value, self.status.value = "650,5", "Confirmado"
        self.save()
        self.assertEqual(self.page.closed, [dlg])
        data = self.on_disk()
        evt = next(e for e in data["events"] if e["id"] == "maybe")
        self.assertEqual((evt["title"], evt["date"], evt["venue"], evt["cache"], evt["status"]),
                         ("Nuevo nombre", day(-1), "Por confirmar", 650.5, "Confirmado"))
        fin = next(f for f in data["finances"] if f["event_id"] == "maybe")
        self.assertEqual((fin["title"], fin["income"]), ("Finanzas: Nuevo nombre", 650.5))
        self.assertEqual(self.titles(), ["Festival", "Teloneros"])                 # ya es un bolo pasado

    def test_datos_no_validos_no_se_guardan_y_se_marcan(self):
        self.build()
        for field, value in (("title", "  "), ("date", "23/01/2027"), ("cache", "-5"), ("cache", "nan"), ("cache", "inf")):
            with self.subTest(field=field, value=value):
                self.edit()
                control = getattr(self, field)
                control.value = value
                self.save()
                self.assertTrue(control.error_text)
                self.assertEqual(self.page.closed, [])
                self.assertEqual(self.on_disk()["events"], sample_data()["events"])

    def test_un_bolo_cancelado_no_enseña_cache_ni_neto(self):
        for width in (1280, 390):
            with self.subTest(width=width):
                self.build(width)
                shown = texts(self.events_col.controls[2])
                self.assertIn("Cancelado", shown)
                self.assertEqual(shown.count("—"), 2)

    def test_al_estrechar_la_ventana_se_repinta(self):
        self.build(1280)
        before = self.events_col.controls
        self.page.width = 390
        self.page.on_resized(None)
        self.assertIsNot(self.events_col.controls, before)
        self.assertEqual(self.titles(), ["Aniversario", "Festival", "Teloneros"])

    def test_sin_bolos_dice_como_empezar(self):
        self.write({"schema_version": ds.SCHEMA_VERSION})
        self.build()
        self.assertIn("Nuevo bolo", " ".join(texts(self.events_col)))


class FormatTest(unittest.TestCase):
    def test_fechas(self):
        self.assertEqual([fmt_date(x) for x in ("2027-01-23", "2026-12-01", "pronto", "", None)],
                         ["23 ene 2027", "1 dic 2026", "pronto", "", ""])


if __name__ == "__main__":
    unittest.main()
