"""
Pruebas de las fuentes de samples en pantalla (tarea 17 de LaSelecta): `modules/library_samples.py`, la sección
«Samples» de la ficha y el filtro por permiso, con Flet simulado.

    python -m unittest -v modules.test_library_samples

El catálogo va en una carpeta temporal con fichas inventadas (sin archivos de audio): nunca el catálogo ni el
`artist_os_data.json` reales. Flet simulado no es Flet: esto no comprueba cómo se ve ni el paso de un diálogo a otro.
"""
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)
TMP = tempfile.mkdtemp()
os.environ["FLET_APP_STORAGE_DATA"] = os.path.join(TMP, "store")

import fake_flet  # noqa: E402
ft = fake_flet.install()

from modules import data_store as ds  # noqa: E402
ds.BUNDLED_FILE = ds.DATA_FILE  # sin siembra: las pruebas no leen el artist_os_data.json real
from modules import catalog  # noqa: E402
from modules import library_list as ll  # noqa: E402
from modules import library_samples as ls  # noqa: E402
from modules import library_sheet  # noqa: E402


class Theme(dict):
    def __missing__(self, key):
        return key


class FakePage(fake_flet.Ctl):
    def __init__(self):
        super().__init__(width=1280)
        self.opened, self.closed, self.launched = [], [], []

    def open(self, ctl):
        self.opened.append(ctl)

    def close(self, ctl):
        self.closed.append(ctl)

    def launch_url(self, url):
        self.launched.append(url)


def walk(control):
    yield control
    content = getattr(control, "content", None)
    for child in list(getattr(control, "controls", None) or []) + ([content] if content is not None else []):
        if isinstance(child, fake_flet.Ctl):
            yield from walk(child)


def texts(control):
    return [c.value for c in walk(control) if isinstance(getattr(c, "value", None), str)]


def by_label(dlg):
    return {c.label: c for c in walk(dlg.content) if isinstance(getattr(c, "label", None), str)}


def by_tooltip(dlg, tooltip):
    return [c for c in walk(dlg.content) if getattr(c, "tooltip", None) == tooltip]


def button(dlg, text):
    """Un TextButton del contenido o una acción (Cancelar / el botón principal) por su texto."""
    for c in list(walk(dlg.content)) + list(dlg.actions or []):
        if (c.args and c.args[0] == text) or getattr(c, "text", None) == text:
            return c
    raise AssertionError(f"No hay botón «{text}»")


def ok(dlg):
    dlg.actions[1].on_click(None)


def cancel(dlg):
    dlg.actions[0].on_click(None)


def _rec(path, title):
    return {"path": path, "size": 100, "mtime_ns": 1, "fingerprint": None, "fp_version": 1, "title": title,
            "artist": "", "album": "", "genre": "", "bpm": None, "musical_key": "", "duration": 0.0}


class Case(unittest.TestCase):
    def setUp(self):
        self.data = tempfile.mkdtemp(dir=TMP)
        patcher = mock.patch.object(ds, "BASE_DIR", self.data)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(catalog.close_all)
        catalog.close_all()
        music = tempfile.mkdtemp(dir=TMP)
        folder = catalog.add_folder(music)["id"]
        res = catalog.save_scanned(folder, new=[_rec(os.path.join(music, f"{n}.mp3"), n) for n in ("uno", "dos")])
        self.ids = dict(zip(("uno", "dos"), res["new_ids"]))
        self.page, self.snacks, self.changes = FakePage(), [], 0
        for module in (ls, library_sheet):
            p = mock.patch.object(module, "snack", side_effect=lambda page, msg, *a, **k: self.snacks.append(msg))
            p.start()
            self.addCleanup(p.stop)
        self.dialogs = ls.SampleDialogs(self.page, Theme(), on_changed=self.changed)

    def changed(self):
        self.changes += 1

    def track(self, name):
        return {"id": self.ids[name], "title": name}

    def last(self):
        return self.page.opened[-1]


class HelperTests(unittest.TestCase):
    def test_every_permission_state_has_a_text(self):
        for key in ("",) + catalog.PERMISSION_STATES:
            self.assertNotEqual(ls.permission_label(key), key)
        self.assertEqual(ls.permission_label("raro"), "raro")

    def test_source_label(self):
        self.assertEqual(ls.source_label({"title": "Disco", "artist": "Grupo"}), "Disco — Grupo")
        self.assertEqual(ls.source_label({"title": "", "artist": "Grupo"}), "Grupo")
        self.assertEqual(ls.source_label({}), "—")

    def test_search_ignores_case_and_accents_and_needs_every_word(self):
        sources = [{"title": "Canción Pingüino", "artist": "Ñu", "obtained_from": "Vinilo"},
                   {"title": "Pack Soul", "artist": "", "obtained_from": "Splice"}]
        self.assertEqual(ls.filter_sources(sources, ""), sources)
        self.assertEqual(ls.filter_sources(sources, "pinguino VINILO"), sources[:1])
        self.assertEqual(ls.filter_sources(sources, "splice"), sources[1:])
        self.assertEqual(ls.filter_sources(sources, "soul vinilo"), [])

    def test_the_filter_matches_any_marked_state_and_skips_tracks_without_samples(self):
        tracks = [{"title": "a", "permissions": {"pending"}}, {"title": "b", "permissions": {"granted", ""}},
                  {"title": "c", "permissions": set()}, {"title": "d"}]
        self.assertEqual([t["title"] for t in ll.apply(tracks, ll.Query(permissions={"pending"}))], ["a"])
        self.assertEqual([t["title"] for t in ll.apply(tracks, ll.Query(permissions={"", "pending"}))], ["a", "b"])
        self.assertEqual(len(ll.apply(tracks, ll.Query())), 4)
        self.assertEqual(ll.active_filters(ll.Query(permissions={"denied"})), 1)


class TrackSampleTests(Case):
    def test_adding_a_sample_with_a_new_source_keeps_what_was_typed(self):
        back = []
        dlg = self.dialogs.use_dialog(self.track("uno"), None, back=lambda: back.append(1))
        f = by_label(dlg)
        f["Fragmento"].value = "0:12–0:20"
        f["Permiso"].value = "pending"
        button(dlg, "Nueva fuente…").on_click(None)
        form = self.last()
        self.assertIn(dlg, self.page.closed)
        g = by_label(form)
        g["Obra o pack"].value, g["Artista"].value = "Disco Z", "Grupo"
        ok(form)
        again = self.last()
        self.assertIsNot(again, dlg)
        f = by_label(again)
        self.assertEqual((f["Fragmento"].value, f["Permiso"].value), ("0:12–0:20", "pending"))
        [source] = catalog.sample_sources()
        self.assertEqual(f["Fuente"].value, str(source["id"]))
        ok(again)
        [use] = catalog.track_samples(self.ids["uno"])
        self.assertEqual((use["source"]["title"], use["fragment"], use["permission"]), ("Disco Z", "0:12–0:20",
                                                                                       "pending"))
        self.assertEqual(back, [1])

    def test_a_use_needs_a_source(self):
        dlg = self.dialogs.use_dialog(self.track("uno"))
        ok(dlg)
        self.assertEqual(self.snacks, ["Elige una fuente o crea una nueva."])
        self.assertEqual(catalog.track_permissions(), {})
        self.assertNotIn(dlg, self.page.closed)

    def test_the_same_source_with_different_permissions_in_two_tracks(self):
        sid = catalog.add_source(title="Disco Z")
        for name, state in (("uno", "granted"), ("dos", "denied")):
            dlg = self.dialogs.use_dialog(self.track(name))
            f = by_label(dlg)
            f["Fuente"].value, f["Permiso"].value = str(sid), state
            ok(dlg)
        self.assertEqual(catalog.track_permissions(), {self.ids["uno"]: {"granted"}, self.ids["dos"]: {"denied"}})

    def test_searching_keeps_the_chosen_source(self):
        a, b = catalog.add_source(title="Alfa"), catalog.add_source(title="Beta")
        dlg = self.dialogs.use_dialog(self.track("uno"))
        f = by_label(dlg)
        self.assertEqual(len(f["Fuente"].options), 2)
        f["Fuente"].value = str(a)
        f["Buscar fuente"].value = "beta"
        f["Buscar fuente"].on_change(None)
        self.assertEqual([o[2]["key"] for o in f["Fuente"].options], [str(a), str(b)])
        self.assertEqual(f["Fuente"].value, str(a))

    def test_the_track_dialog_lists_edits_and_removes(self):
        sid = catalog.add_source(title="Disco Z", artist="Grupo")
        catalog.add_sample_use(self.ids["uno"], sid, fragment="intro", permission="pending",
                               proof="https://example.com/correo")
        closed = []
        dlg = self.dialogs.for_track(self.track("uno"), on_close=lambda: closed.append(1))
        self.assertIn("Disco Z — Grupo", texts(dlg.content))
        self.assertIn("Pendiente · intro", texts(dlg.content))
        by_tooltip(dlg, "Abrir el enlace del justificante")[0].on_click(None)
        self.assertEqual(self.page.launched, ["https://example.com/correo"])
        by_tooltip(dlg, "Editar sample")[0].on_click(None)
        edit = self.last()
        by_label(edit)["Permiso"].value = "granted"
        ok(edit)
        listed = self.last()                                     # vuelve a los samples de la pista
        self.assertIn("Concedido · intro", texts(listed.content))
        by_tooltip(listed, "Quitar sample")[0].on_click(None)
        self.last().actions[1].on_click(None)
        self.assertEqual(catalog.track_samples(self.ids["uno"]), [])
        self.assertIn("Esta pista todavía no tiene samples.", texts(self.last().content))
        cancel(self.last())
        self.assertEqual(closed, [1])

    def test_a_note_as_proof_is_not_opened(self):
        self.assertFalse(self.dialogs.open_proof("correo del 3 de mayo"))
        self.assertFalse(self.dialogs.open_proof("file:///C:/Windows/system32/calc.exe"))
        self.assertEqual(self.page.launched, [])
        self.assertTrue(self.dialogs.open_proof(" https://example.com/x "))
        self.assertEqual(self.page.launched, ["https://example.com/x"])


class ManageTests(Case):
    def test_search_and_where_used(self):
        sid = catalog.add_source(title="Disco Z", obtained_from="Vinilo")
        catalog.add_source(title="Pack Soul", obtained_from="Splice")
        catalog.add_sample_use(self.ids["uno"], sid, fragment="intro", permission="granted")
        dlg = self.dialogs.manage()
        self.assertIn("Vinilo · en 1 pista", texts(dlg.content))
        search = by_label(dlg)["Buscar fuente"]
        search.value = "splice"
        search.on_change(None)
        self.assertNotIn("Disco Z", texts(dlg.content))
        search.value = "nada"
        search.on_change(None)
        self.assertIn("Ninguna fuente coincide con la búsqueda.", texts(dlg.content))
        search.value = ""
        search.on_change(None)
        by_tooltip(dlg, "Dónde se usa")[0].on_click(None)
        self.assertIn("uno · Concedido · intro", texts(self.last().content))

    def test_deleting_a_source_in_use_warns_with_the_count(self):
        sid = catalog.add_source(title="Disco Z")
        catalog.add_sample_use(self.ids["uno"], sid)
        catalog.add_sample_use(self.ids["dos"], sid)
        dlg = self.dialogs.manage()
        by_tooltip(dlg, "Borrar la fuente")[0].on_click(None)
        confirm = self.last()
        self.assertIn("Se usa 2 veces", confirm.content.value)
        cancel(confirm)                                          # cancelar no borra y vuelve a la lista
        self.assertEqual(len(catalog.sample_sources()), 1)
        self.assertIn("Disco Z", texts(self.last().content))
        by_tooltip(self.last(), "Borrar la fuente")[0].on_click(None)
        self.last().actions[1].on_click(None)
        self.assertEqual((catalog.sample_sources(), catalog.track_permissions()), ([], {}))
        self.assertIn("Todavía no hay fuentes: pulsa «Nueva fuente…».", texts(self.last().content))

    def test_a_source_without_title_or_artist_is_not_saved(self):
        dlg = self.dialogs.source_form()
        by_label(dlg)["De dónde salió"].value = "Splice"
        ok(dlg)
        self.assertEqual(self.snacks, ["La fuente necesita al menos el título o el artista."])
        self.assertEqual(catalog.sample_sources(), [])

    def test_editing_a_source(self):
        sid = catalog.add_source(title="Disco Z")
        dlg = self.dialogs.manage()
        by_tooltip(dlg, "Editar")[0].on_click(None)
        form = self.last()
        by_label(form)["Condiciones"].value = "Solo con crédito"
        ok(form)
        self.assertEqual(catalog.sample_sources()[0]["conditions"], "Solo con crédito")
        self.assertEqual(catalog.sample_sources()[0]["id"], sid)
        self.assertGreater(self.changes, 0)


class SheetTests(Case):
    def test_the_sheet_lists_the_samples_and_opens_them_after_saving(self):
        sid = catalog.add_source(title="Disco Z")
        catalog.add_sample_use(self.ids["uno"], sid, permission="not_needed")
        sheet = library_sheet.SheetDialogs(self.page, Theme(), run=lambda fn: fn())
        dlg = sheet.open({"id": self.ids["uno"]})
        self.assertIn("Disco Z · No hace falta", texts(dlg.content))
        by_label(dlg)["Género"].value = "Boom bap"
        button(dlg, "Guardar y editar samples…").on_click(None)
        self.assertEqual(catalog.get_track(self.ids["uno"])["genre"], "Boom bap")
        listed = self.last()
        self.assertIn("Samples de «uno»", listed.title.value)
        cancel(listed)                                           # al cerrar vuelve la ficha
        self.assertIn("Disco Z · No hace falta", texts(self.last().content))

    def test_a_track_without_samples_says_so(self):
        sheet = library_sheet.SheetDialogs(self.page, Theme(), run=lambda fn: fn())
        self.assertIn("Ninguno", texts(sheet.open({"id": self.ids["dos"]}).content))


if __name__ == "__main__":
    unittest.main()
