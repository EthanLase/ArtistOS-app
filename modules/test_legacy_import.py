"""Pruebas de la importación única del JSON al catálogo (modules/legacy_import.py y su parte de modules/catalog.py).

Con un JSON inventado y archivos fabricados en carpetas temporales: nunca el artist_os_data.json real, ni el
catálogo real, ni música real.
"""
import copy
import json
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

from modules import catalog  # noqa: E402
from modules import data_store as ds  # noqa: E402
from modules import legacy_import  # noqa: E402
from modules import library_scan as scan  # noqa: E402
from modules import test_fingerprint as samples  # noqa: E402


class ImportCase(unittest.TestCase):
    def setUp(self):
        self.data = tempfile.mkdtemp(dir=TMP)
        self.projects = os.path.join(self.data, "Proyectos")        # MUSIC_DIR: donde se guardan rutas relativas
        self.music = tempfile.mkdtemp(dir=TMP)                       # otra carpeta de música del usuario
        for name, value in (("BASE_DIR", self.data), ("MUSIC_DIR", self.projects)):
            patcher = mock.patch.object(ds, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(catalog.close_all)
        catalog.close_all()
        self.seed = 500

    def put(self, folder, rel):
        path = os.path.join(folder, *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        self.seed += 1
        with open(path, "wb") as f:
            f.write(samples.flac(samples.noise(self.seed), "uno"))
        return path

    def add_and_scan(self, folder):
        catalog.add_folder(folder)
        return scan.scan()

    def track_at(self, path):
        key = catalog.path_key(path)
        return next(t for t in catalog.tracks() if catalog.path_key(t["path"]) == key)

    def entries(self, playlist_id):
        return catalog.playlist_entries(playlist_id)

    def count(self, table):
        return catalog.connection().execute(f"SELECT count(*) FROM {table}").fetchone()[0]


def entry(path, **kw):
    base = {"path": path, "title": "Tema", "artist": "MC", "album": "", "genre": "Trap", "duration": 180.0,
            "bpm": "92", "key": "Am"}
    base.update(kw)
    return base


# ------------------------------------------------------------------ rutas

class PathTests(ImportCase):
    def test_relative_absolute_and_inherited_paths(self):
        rel = self.put(self.projects, "Álbum/beat «ñ».flac")
        absolute = self.put(self.music, "suelto.flac")
        inherited = self.put(self.projects, "Viejo/tema.flac")
        cfg = {"playlists": [{"id": "pl_a", "name": "Bolo", "tracks": [
            entry("Álbum/beat «ñ».flac"),
            entry(absolute.replace("\\", "/")),
            entry("C:/Users/otra_persona/Documents/ArtistOS/Proyectos/Viejo/tema.flac"),
        ]}]}
        summary = legacy_import.run(cfg)
        self.assertEqual((summary["playlists"], summary["entries"], summary["missing_files"]), (1, 3, 0))
        paths = [catalog.path_key(e["path"]) for e in self.entries("pl_a")]
        self.assertEqual(paths, [catalog.path_key(p) for p in (rel, absolute, inherited)])

    def test_a_missing_file_comes_in_without_a_track_and_keeps_its_path(self):
        gone = "D:/Música que ya no está/tema.mp3"
        summary = legacy_import.run({"playlists": [{"id": "pl_a", "name": "Bolo", "tracks": [entry(gone)]}]})
        self.assertEqual((summary["entries"], summary["missing_files"], summary["linked_entries"]), (1, 1, 0))
        [e] = self.entries("pl_a")
        self.assertIsNone(e["track_id"])
        self.assertEqual(os.path.normcase(os.path.normpath(e["path"])),
                         os.path.normcase(os.path.normpath(os.path.abspath(gone))))
        self.assertEqual((e["title"], e["bpm"], e["musical_key"], e["duration"]), ("Tema", 92, "Am", 180.0))

    def test_another_file_with_the_same_name_is_never_taken(self):
        """ADR 0020: la búsqueda por nombre de resolve_path no se usa."""
        self.put(self.projects, "Otro álbum/tema.flac")
        summary = legacy_import.run({"playlists": [{"id": "pl_a", "name": "Bolo", "tracks": [
            entry("C:/Users/otra_persona/Música/tema.flac")]}]})
        self.assertEqual(summary["missing_files"], 1)
        [e] = self.entries("pl_a")
        self.assertNotIn("Otro álbum", e["path"])


# ------------------------------------------------------------------ datos

class DataTests(ImportCase):
    def test_unknown_artist_and_album_become_empty(self):
        legacy_import.run({"playlists": [{"id": "pl_a", "name": "Bolo", "tracks": [
            entry("x.flac", artist="Desconocido", album="Desconocido"), entry("y.flac", artist="Desconocida")]}]})
        first, second = self.entries("pl_a")
        self.assertEqual((first["artist"], first["album"]), ("", ""))
        self.assertEqual(second["artist"], "Desconocida")       # solo la palabra exacta que guardaba la 0.6.0

    def test_order_names_and_ids_are_kept(self):
        cfg = {"playlists": [{"id": "pl_b", "name": "Segunda", "tracks": [entry("b.flac"), entry("a.flac")]},
                             {"id": "pl_a", "name": "", "tracks": []}]}
        legacy_import.run(cfg)
        self.assertEqual(catalog.playlists(), [{"id": "pl_b", "name": "Segunda", "entries": 2},
                                               {"id": "pl_a", "name": "Tracklist", "entries": 0}])
        self.assertEqual([os.path.basename(e["path"]) for e in self.entries("pl_b")], ["b.flac", "a.flac"])

    def test_odd_values_do_not_stop_the_import(self):
        cfg = {"playlists": [
            "no soy una lista",
            {"id": "pl_a", "name": "Rara", "tracks": [
                {"title": "sin ruta"}, entry(""), entry("ok.flac", bpm="128.6", duration="no", key=None),
                entry("cero.flac", bpm="0", duration=-3), "texto"]},
            {"id": "pl_b", "name": "Sin temas", "tracks": None}],
            "analysis": {"bien.flac": {"bpm": 90}, "vacio.flac": {}, "": {"bpm": 1}, "raro.flac": "128"}}
        summary = legacy_import.run(cfg)
        self.assertEqual((summary["playlists"], summary["entries"], summary["analysis"]), (2, 2, 1))
        self.assertEqual(summary["skipped"], 1 + 3 + 3)
        ok, zero = self.entries("pl_a")
        self.assertEqual((ok["bpm"], ok["duration"], ok["musical_key"]), (129, 0.0, ""))
        self.assertEqual((zero["bpm"], zero["duration"]), (None, 0.0))

    def test_an_empty_or_missing_section(self):
        for cfg in ({}, {"playlists": "nada", "analysis": []}):
            catalog.close_all()
            with mock.patch.object(ds, "BASE_DIR", tempfile.mkdtemp(dir=TMP)):
                summary = legacy_import.run(cfg)
                self.assertEqual((summary["playlists"], summary["entries"], summary["analysis"]), (0, 0, 0))
                self.assertIsNotNone(catalog.legacy_import_done())
                catalog.close_all()

    def test_the_same_id_twice_gets_a_new_one(self):
        legacy_import.run({"playlists": [{"id": "pl_a", "name": "Uno", "tracks": []},
                                         {"id": "pl_a", "name": "Dos", "tracks": [entry("x.flac")]}]})
        first, second = catalog.playlists()
        self.assertEqual((first["id"], first["name"]), ("pl_a", "Uno"))
        self.assertNotEqual(second["id"], "pl_a")
        self.assertEqual(second["entries"], 1)


# ------------------------------------------------------------------ una sola vez y sin tocar el JSON

class OnceTests(ImportCase):
    def cfg(self):
        return {"playlists": [{"id": "pl_a", "name": "Bolo", "tracks": [entry("a.flac"), entry("b.flac")]}],
                "analysis": {"a.flac": {"bpm": 92, "key": "Am", "duration": 180.0}}}

    def test_repeating_does_not_duplicate(self):
        self.assertIsNotNone(legacy_import.run(self.cfg()))
        self.assertIsNone(legacy_import.run(self.cfg()))
        catalog.close_all()
        self.assertIsNone(legacy_import.run(self.cfg()))             # tampoco al volver a abrir
        self.assertEqual((self.count("playlists"), self.count("playlist_entries"), self.count("legacy_analysis")),
                         (1, 2, 1))
        done = catalog.legacy_import_done()
        self.assertEqual((done["playlists"], done["entries"]), (1, 2))
        self.assertIn("at", done)

    def test_the_settings_are_not_modified(self):
        cfg = self.cfg()
        before = copy.deepcopy(cfg)
        legacy_import.run(cfg)
        self.assertEqual(cfg, before)

    def test_the_json_file_stays_byte_for_byte_and_keeps_its_version(self):
        data_file = os.path.join(self.data, "artist_os_data.json")
        content = {"schema_version": ds.SCHEMA_VERSION, "projects": [], "laselecta": self.cfg()}
        raw = json.dumps(content, ensure_ascii=False, indent=2).encode("utf-8")
        with open(data_file, "wb") as f:
            f.write(raw)
        with mock.patch.multiple(ds, DATA_FILE=data_file, BUNDLED_FILE=data_file, _cache=None, _baseline=None):
            summary = legacy_import.run()
            self.assertEqual((summary["playlists"], summary["entries"], summary["analysis"]), (1, 2, 1))
            self.assertEqual(ds.get_data()["schema_version"], ds.SCHEMA_VERSION)
        with open(data_file, "rb") as f:
            self.assertEqual(f.read(), raw)

    def test_a_failure_halfway_leaves_nothing(self):
        with mock.patch.object(catalog, "_link_pending", side_effect=RuntimeError("a medias")):
            with self.assertRaises(RuntimeError):
                legacy_import.run(self.cfg())
        self.assertIsNone(catalog.legacy_import_done())
        self.assertEqual((self.count("playlists"), self.count("playlist_entries")), (0, 0))
        self.assertIsNotNone(legacy_import.run(self.cfg()))           # y se puede volver a intentar

    def test_a_catalog_from_a_newer_app_is_not_touched(self):
        catalog.connection().execute(f"PRAGMA user_version = {catalog.SCHEMA_VERSION + 1}")
        catalog.close_all()
        with self.assertLogs("artistos.catalog", "WARNING"):
            self.assertIsNone(legacy_import.run(self.cfg()))
        self.assertIsNone(catalog.legacy_import_done())


# ------------------------------------------------------------------ enlace con las fichas

class LinkTests(ImportCase):
    def test_files_already_scanned_are_linked_at_once(self):
        a = self.put(self.music, "a.flac")
        self.add_and_scan(self.music)
        summary = legacy_import.run({"playlists": [{"id": "pl_a", "name": "Bolo", "tracks": [
            entry(a), entry(os.path.join(self.music, "no_está.flac"))]}]})
        self.assertEqual(summary["linked_entries"], 1)
        first, second = self.entries("pl_a")
        self.assertEqual(first["track_id"], self.track_at(a)["id"])
        self.assertIsNone(second["track_id"])

    def test_files_scanned_later_are_linked_by_the_scan(self):
        a = self.put(self.music, "a.flac")
        legacy_import.run({"playlists": [{"id": "pl_a", "name": "Bolo", "tracks": [entry(a)]},
                                         {"id": "pl_b", "name": "Otro", "tracks": [entry(a)]}]})
        result = self.add_and_scan(self.music)
        self.assertEqual(result["linked_entries"], 2)
        track_id = self.track_at(a)["id"]
        self.assertEqual([e["track_id"] for p in ("pl_a", "pl_b") for e in self.entries(p)], [track_id, track_id])
        self.assertEqual(scan.scan()["linked_entries"], 0)          # ya enlazadas: el reescaneo no hace nada

    def test_analysis_fills_only_what_the_track_lacks_and_survives_a_rescan(self):
        a = self.put(self.music, "a.flac")
        b = self.put(self.music, "b.flac")
        self.add_and_scan(self.music)
        catalog.edit_track(self.track_at(b)["id"], bpm=100)      # ya tiene BPM: no se pisa
        legacy_import.run({"analysis": {a: {"bpm": "92", "key": "Am", "duration": 180.0},
                                        b: {"bpm": 140, "key": "Gm"}}})
        ta, tb = self.track_at(a), self.track_at(b)
        self.assertEqual((ta["bpm"], ta["musical_key"]), (92, "Am"))
        self.assertEqual(set(ta["manual_fields"]), {"bpm", "musical_key"})
        self.assertEqual((tb["bpm"], tb["musical_key"]), (100, "Gm"))
        self.assertEqual(self.count("legacy_analysis"), 0)
        with open(a, "ab") as f:                                   # el archivo cambia: se vuelve a leer
            f.write(b"\x00")
        scan.scan()
        self.assertEqual((self.track_at(a)["bpm"], self.track_at(a)["musical_key"]), (92, "Am"))

    def test_analysis_waits_for_its_track(self):
        a = self.put(self.music, "a.flac")
        summary = legacy_import.run({"analysis": {a: {"bpm": 92, "key": "Am"}}})
        self.assertEqual((summary["analysis"], summary["linked_analysis"]), (1, 0))
        self.assertEqual(self.count("legacy_analysis"), 1)
        result = self.add_and_scan(self.music)
        self.assertEqual(result["legacy_analysis"], 1)
        self.assertEqual(self.track_at(a)["bpm"], 92)
        self.assertEqual(self.count("legacy_analysis"), 0)

    def test_an_entry_survives_removing_its_folder_and_comes_back(self):
        a = self.put(self.music, "a.flac")
        self.add_and_scan(self.music)
        legacy_import.run({"playlists": [{"id": "pl_a", "name": "Bolo", "tracks": [entry(a)]}]})
        catalog.remove_folder(catalog.folders()[0]["id"])
        [e] = self.entries("pl_a")
        self.assertIsNone(e["track_id"])
        self.assertEqual(self.add_and_scan(self.music)["linked_entries"], 1)
        self.assertEqual(self.entries("pl_a")[0]["track_id"], self.track_at(a)["id"])

    def test_a_moved_file_keeps_its_entries(self):
        a = self.put(self.music, "a.flac")
        self.add_and_scan(self.music)
        legacy_import.run({"playlists": [{"id": "pl_a", "name": "Bolo", "tracks": [entry(a)]}]})
        track_id = self.track_at(a)["id"]
        moved = os.path.join(self.music, "sub", "renombrado.flac")
        os.makedirs(os.path.dirname(moved))
        os.replace(a, moved)
        self.assertEqual(scan.scan()["relocated"], 1)
        self.assertEqual(self.entries("pl_a")[0]["track_id"], track_id)
        self.assertEqual(catalog.path_key(catalog.get_track(track_id)["path"]), catalog.path_key(moved))

    def test_linking_by_hand_moves_the_entries_of_the_deleted_track(self):
        """Si una entrada ya apuntaba a la ficha del archivo nuevo, pasa a la que se conserva."""
        a = self.put(self.music, "a.flac")
        self.add_and_scan(self.music)
        old_id = self.track_at(a)["id"]
        os.remove(a)
        b = self.put(self.music, "b.flac")                       # otro audio: no se relocaliza solo
        scan.scan()
        new_id = self.track_at(b)["id"]
        legacy_import.run({"playlists": [{"id": "pl_a", "name": "Bolo", "tracks": [entry(a), entry(b)]}]})
        self.assertEqual([e["track_id"] for e in self.entries("pl_a")], [old_id, new_id])   # «no encontrada» y nueva
        catalog.relink(old_id, new_id)
        self.assertEqual([e["track_id"] for e in self.entries("pl_a")], [old_id, old_id])


if __name__ == "__main__":
    unittest.main()
