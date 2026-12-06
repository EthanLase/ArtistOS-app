"""
Pruebas de «Usar un beat en un tema» (tarea 15 de LaSelecta, ADR 0016): `modules/beat_use.py` y su pantalla en
`modules/library_sheet.py`, con Flet simulado.

    python -m unittest -v modules.test_beat_use

Lo que se comprueba: la copia va a la carpeta del tema y el original no se toca; `beat_origin` se anota, se ve en
la ficha («Usado en») y sobrevive a guardar, exportar, importar y fusionar con otro dispositivo; un id que no está
en el catálogo no falla ni se borra; `SCHEMA_VERSION` sigue igual; la pantalla solo lo ofrece en los beats y avisa
antes de sustituir el beat de un tema. Que cargar otro beat desde LyriCraft vacíe el origen está en
`test_controlroom`.

Todo en carpetas temporales con archivos fabricados aquí: nunca música real ni el `artist_os_data.json` real.
Que pasen NO prueba la pantalla en Flet real.
"""
import hashlib
import json
import os
import sys
import tempfile
import types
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
ft.dropdown = types.SimpleNamespace(Option=lambda key=None, text=None, **kw: fake_flet.Ctl(key=key, text=text, **kw))

from modules import data_store as ds  # noqa: E402
ds.BUNDLED_FILE = ds.DATA_FILE  # sin siembra: las pruebas no leen el artist_os_data.json real
from modules import beat_use  # noqa: E402
from modules import catalog  # noqa: E402
from modules import library_scan  # noqa: E402
from modules import library_sheet  # noqa: E402
from modules import sync_files  # noqa: E402
from modules import sync_merge  # noqa: E402
from modules import test_fingerprint as samples  # noqa: E402


def digest(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def sample_projects():
    return [
        {"id": "proj_a", "name": "Álbum A", "folder": "Album_A",
         "tracks": [{"id": "t_intro", "title": "Intro", "folder": "Intro", "beat_path": "", "lyrics": ""},
                    {"id": "t_outro", "title": "Outro", "lyrics": ""}],
         "subfolders": [{"id": "fold_d", "name": "Demos",
                         "tracks": [{"id": "t_demo", "title": "Demo 1", "folder": "Demo_1", "lyrics": ""}]}]},
        {"id": "proj_b", "name": "Single B", "folder": "Single_B", "tracks": [], "subfolders": []},
    ]


class Case(unittest.TestCase):
    """Datos y catálogo propios en cada prueba."""

    def setUp(self):
        base = tempfile.mkdtemp(dir=TMP)
        for name, value in (("BASE_DIR", base), ("MUSIC_DIR", os.path.join(base, "Proyectos")),
                            ("DATA_FILE", os.path.join(base, "artist_os_data.json")), ("_cache", None)):
            patcher = mock.patch.object(ds, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        ds.BUNDLED_FILE = ds.DATA_FILE
        self.addCleanup(catalog.close_all)
        catalog.close_all()
        ds.get_data()["projects"] = sample_projects()
        self.music = tempfile.mkdtemp(dir=TMP)                 # «la biblioteca del usuario», fabricada aquí
        self.seed = 0

    def put(self, name, folder=None):
        path = os.path.join(folder or self.music, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        self.seed += 1
        with open(path, "wb") as f:
            f.write(samples.flac(samples.noise(self.seed), name))
        return path

    def song(self, song_id, data=None):
        return beat_use.find_song((data or ds.get_data())["projects"], song_id)[1]

    def on_disk(self):
        with open(ds.DATA_FILE, encoding="utf-8") as f:
            return json.load(f)


# ------------------------------------------------------------------ la lógica, sin pantalla

class UseBeatTests(Case):
    def test_copies_into_the_song_folder_and_records_the_origin(self):
        src = self.put("Base trap.flac")
        before = digest(src)
        song = beat_use.use_beat(ds.get_data(), "t_intro", {"id": "trk_1", "path": src})
        copy = os.path.join(ds.MUSIC_DIR, "Album_A", "Intro", "Base trap.flac")
        self.assertEqual(song["beat_path"], "Album_A/Intro/Base trap.flac")
        self.assertEqual(song["beat_origin"], "trk_1")
        self.assertEqual(digest(copy), before)
        self.assertEqual(digest(src), before)                                 # el original no se toca
        self.assertEqual(ds.resolve_path(song["beat_path"]), copy)

    def test_a_song_in_a_subfolder_and_one_without_folder_yet(self):
        src = self.put("b.flac")
        beat_use.use_beat(ds.get_data(), "t_demo", {"id": "trk_1", "path": src})
        self.assertEqual(self.song("t_demo")["beat_path"], "Album_A/Demo_1/b.flac")   # como ControlRoomState.paths
        beat_use.use_beat(ds.get_data(), "t_outro", {"id": "trk_1", "path": src})
        self.assertEqual(self.song("t_outro")["folder"], "Outro")
        self.assertEqual(self.song("t_outro")["beat_path"], "Album_A/Outro/b.flac")

    def test_always_copies_even_from_inside_proyectos(self):
        """Un beat que ya está en otro tema se copia igualmente: cada tema guarda el suyo."""
        src = self.put("b.flac")
        beat_use.use_beat(ds.get_data(), "t_intro", {"id": "trk_1", "path": src})
        inside = ds.resolve_path(self.song("t_intro")["beat_path"])
        beat_use.use_beat(ds.get_data(), "t_demo", {"id": "trk_1", "path": inside})
        self.assertEqual(self.song("t_demo")["beat_path"], "Album_A/Demo_1/b.flac")
        self.assertTrue(os.path.isfile(inside))

    def test_never_overwrites_a_different_file_with_the_same_name(self):
        folder = os.path.join(ds.MUSIC_DIR, "Album_A", "Intro")
        other = self.put("b.flac", folder)
        other_digest = digest(other)
        src = self.put("b.flac")
        beat_use.use_beat(ds.get_data(), "t_intro", {"id": "trk_1", "path": src})
        self.assertEqual(self.song("t_intro")["beat_path"], "Album_A/Intro/b (2).flac")
        self.assertEqual(digest(other), other_digest)
        beat_use.use_beat(ds.get_data(), "t_intro", {"id": "trk_1", "path": src})     # otra vez: reutiliza
        self.assertEqual(self.song("t_intro")["beat_path"], "Album_A/Intro/b (2).flac")
        self.assertEqual(sorted(os.listdir(folder)), ["b (2).flac", "b.flac"])

    def test_a_missing_original_or_song_changes_nothing(self):
        before = json.dumps(ds.get_data()["projects"], sort_keys=True)
        with self.assertRaises(FileNotFoundError):
            beat_use.use_beat(ds.get_data(), "t_intro", {"id": "trk_1", "path": os.path.join(self.music, "no.mp3")})
        with self.assertRaises(KeyError):
            beat_use.use_beat(ds.get_data(), "t_borrado", {"id": "trk_1", "path": self.put("b.flac")})
        self.assertEqual(json.dumps(ds.get_data()["projects"], sort_keys=True), before)

    def test_a_failed_copy_leaves_no_half_file(self):
        src = self.put("b.flac")
        with mock.patch.object(beat_use.shutil, "copy2", side_effect=OSError("disco lleno")):
            with self.assertRaises(OSError):
                beat_use.use_beat(ds.get_data(), "t_intro", {"id": "trk_1", "path": src})
        self.assertEqual(os.listdir(os.path.join(ds.MUSIC_DIR, "Album_A", "Intro")), [])
        self.assertEqual(self.song("t_intro")["beat_path"], "")
        self.assertNotIn("beat_origin", self.song("t_intro"))

    def test_songs_and_songs_using(self):
        self.assertEqual(beat_use.songs(ds.get_data()["projects"]),
                         [("t_intro", "Álbum A › Intro"), ("t_outro", "Álbum A › Outro"),
                          ("t_demo", "Álbum A › Demos › Demo 1")])
        self.song("t_intro")["beat_origin"] = "trk_1"
        self.song("t_demo")["beat_origin"] = "trk_1"
        self.song("t_outro")["beat_origin"] = "trk_otro"
        self.assertEqual(beat_use.songs_using(ds.get_data()["projects"], "trk_1"),
                         ["Álbum A › Intro", "Álbum A › Demos › Demo 1"])
        self.assertEqual(beat_use.songs_using(ds.get_data()["projects"], ""), [])
        self.assertEqual(beat_use.songs_using([{"tracks": [None, {"beat_origin": 5}]}, "basura"], "5"), [])


class OriginKeepsTests(Case):
    def test_schema_does_not_change_and_loading_does_not_add_the_key(self):
        self.assertEqual(ds.SCHEMA_VERSION, 2)
        ds.save_data()
        ds._cache = None
        for proj in ds.get_data()["projects"]:
            for song in proj["tracks"] + [t for s in proj["subfolders"] for t in s["tracks"]]:
                self.assertNotIn("beat_origin", song)
                self.assertEqual(beat_use.origin_of(song), "")

    def test_an_unknown_id_does_not_fail_and_is_not_removed(self):
        """Una ficha del otro dispositivo, o ya borrada del catálogo: se ignora y se conserva."""
        self.song("t_intro").update(beat_path="Album_A/Intro/b.flac", beat_origin="trk_de_otro_equipo")
        ds.save_data()
        ds._cache = None
        self.assertEqual(self.song("t_intro")["beat_origin"], "trk_de_otro_equipo")
        self.assertIsNone(catalog.get_track("trk_de_otro_equipo"))
        self.assertEqual(beat_use.songs_using(ds.get_data()["projects"], "trk_1"), [])
        ds.save_data()
        self.assertEqual(self.on_disk()["projects"][0]["tracks"][0]["beat_origin"], "trk_de_otro_equipo")

    def test_it_survives_export_and_import(self):
        self.song("t_demo").update(beat_path="Album_A/Demo_1/b.flac", beat_origin="trk_1")
        ds.save_data()
        out = os.path.join(TMP, "export.json")
        ds.export_shared(out)
        self.song("t_demo")["beat_origin"] = ""
        with open(out, encoding="utf-8") as f:
            ds.import_shared(json.load(f))
        self.assertEqual(self.song("t_demo")["beat_origin"], "trk_1")

    def test_it_survives_syncing_with_the_other_device(self):
        """El móvil usa un beat en un tema: al fusionar, el PC recibe la ruta, el origen y la copia que viajará."""
        ds.save_data()
        base_data = ds.shared_data()
        local = ds.shared_data()
        remote = json.loads(json.dumps(base_data))
        song = self.song("t_intro", remote)
        song.update(beat_path="Album_A/Intro/b.flac", beat_origin="trk_del_movil", updated_at="2031-01-01T00:00:00Z")
        base = {k: r.hash for k, r in sync_merge._index(base_data).items()}
        result = sync_merge.merge(local, remote, base=base)
        self.assertEqual(result.conflicts, [])
        merged = self.song("t_intro", result.merged)
        self.assertEqual((merged["beat_path"], merged["beat_origin"]), ("Album_A/Intro/b.flac", "trk_del_movil"))
        rels, _skipped = sync_files.referenced(result.merged)
        self.assertIn("Album_A/Intro/b.flac", rels)                          # la copia viaja con «Copiar beats»


# ------------------------------------------------------------------ la pantalla, con Flet simulado

class Theme(dict):
    def __missing__(self, key):
        return key


class FakePage(fake_flet.Ctl):
    def __init__(self):
        super().__init__(width=1280)
        self.opened, self.closed = [], []

    def open(self, ctl):
        self.opened.append(ctl)

    def close(self, ctl):
        self.closed.append(ctl)


def texts(dlg):
    return [c.value for c in dlg.content.controls if isinstance(getattr(c, "value", None), str)]


class SheetTests(Case):
    def setUp(self):
        super().setUp()
        self.page, self.snacks = FakePage(), []
        p = mock.patch.object(library_sheet, "snack", side_effect=lambda page, msg: self.snacks.append(msg))
        p.start()
        self.addCleanup(p.stop)
        self.sheet = library_sheet.SheetDialogs(self.page, Theme(), run=lambda fn: fn())
        self.src = self.put("Base trap.flac")
        self.folder_id = catalog.add_folder(self.music)["id"]
        self.assertFalse(library_scan.scan()["cancelled"])
        [self.rec] = catalog.tracks()

    def make_beat(self):
        catalog.set_folder_type(self.folder_id, catalog.builtin_type_id("beat"))
        self.rec = catalog.get_track(self.rec["id"])
        return dict(self.rec, tags=set())

    def labels(self, dlg):
        return [b.args[0] for b in dlg.actions if b.args]

    def test_only_beats_offer_it(self):
        self.assertFalse(library_sheet.is_beat(self.rec))
        dlg = self.sheet.open(dict(self.rec, tags=set()))
        self.assertNotIn("Guardar y usar en un tema…", self.labels(dlg))
        beat = self.make_beat()
        self.assertTrue(library_sheet.is_beat(beat))
        dlg = self.sheet.open(beat)
        self.assertIn("Guardar y usar en un tema…", self.labels(dlg))

    def test_using_it_from_the_sheet_copies_and_the_sheet_shows_where(self):
        beat = self.make_beat()
        self.assertIn("Usado en: —", texts(self.sheet.open(beat)))
        sheet = self.sheet.open(beat)
        next(b for b in sheet.actions if b.args and b.args[0] == "Guardar y usar en un tema…").on_click(None)
        dlg = self.page.opened[-1]
        picker = dlg.content.controls[0]
        self.assertEqual([o.key for o in picker.options], ["t_intro", "t_outro", "t_demo"])
        picker.value = "t_demo"
        picker.on_change(None)
        self.assertFalse(dlg.content.controls[1].visible)                     # no tenía beat: nada que avisar
        next(b for b in dlg.actions if b.args and b.args[0] == "Usar").on_click(None)
        self.assertIn(dlg, self.page.closed)
        self.assertEqual(self.snacks[-1], "Beat copiado en «Demo 1».")
        saved = beat_use.find_song(self.on_disk()["projects"], "t_demo")[1]
        self.assertEqual((saved["beat_path"], saved["beat_origin"]), ("Album_A/Demo_1/Base trap.flac", beat["id"]))
        self.assertIn("Usado en: Álbum A › Demos › Demo 1", texts(self.sheet.open(beat)))

    def test_it_warns_before_replacing_a_beat_and_asks_for_a_song(self):
        self.song("t_intro")["beat_path"] = "Album_A/Intro/viejo.mp3"
        dlg = self.sheet.use_in_song(self.make_beat())
        picker, warning = dlg.content.controls[:2]
        ok = next(b for b in dlg.actions if b.args and b.args[0] == "Usar")
        ok.on_click(None)                                                     # sin elegir: no se cierra
        self.assertEqual(warning.value, "Elige un tema.")
        self.assertNotIn(dlg, self.page.closed)
        picker.value = "t_intro"
        picker.on_change(None)
        self.assertTrue(warning.visible)
        self.assertIn("viejo.mp3", warning.value)
        ok.on_click(None)
        self.assertEqual(self.song("t_intro")["beat_path"], "Album_A/Intro/Base trap.flac")

    def test_no_songs_or_missing_file_or_gone_song_only_warn(self):
        beat = self.make_beat()
        ds.get_data()["projects"] = []
        self.assertIsNone(self.sheet.use_in_song(beat))
        self.assertIn("Todavía no hay temas", self.snacks[-1])
        ds.get_data()["projects"] = sample_projects()
        self.assertIsNone(self.sheet.use_in_song(dict(beat, missing=True)))
        self.assertEqual(self.snacks[-1], "No se encuentra el archivo de esta ficha.")
        dlg = self.sheet.use_in_song(beat)
        dlg.content.controls[0].value = "t_intro"
        ds.get_data()["projects"][0]["tracks"].pop(0)                         # borrado mientras se elegía
        next(b for b in dlg.actions if b.args and b.args[0] == "Usar").on_click(None)
        self.assertEqual(self.snacks[-1], "Ese tema ya no existe.")

    def test_a_copy_that_fails_is_reported(self):
        dlg = self.sheet.use_in_song(self.make_beat())
        dlg.content.controls[0].value = "t_intro"
        with mock.patch.object(beat_use.shutil, "copy2", side_effect=OSError("disco lleno")):
            next(b for b in dlg.actions if b.args and b.args[0] == "Usar").on_click(None)
        self.assertEqual(self.snacks[-1], "No se pudo copiar el beat: disco lleno")
        self.assertNotIn("beat_origin", self.song("t_intro"))


if __name__ == "__main__":
    unittest.main()
