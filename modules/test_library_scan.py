"""Pruebas de las carpetas y el escaneo del catálogo (modules/library_scan.py y la parte de carpetas y fichas
de modules/catalog.py).

Todo en carpetas temporales, con archivos fabricados aquí: nunca el catálogo real ni música real. Las
pruebas de etiquetas reales necesitan mutagen y se saltan si no está (el CI de pruebas no lo instala).
"""
import os
import shutil
import sys
import tempfile
import threading
import unittest
import uuid
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)
TMP = tempfile.mkdtemp()
os.environ["FLET_APP_STORAGE_DATA"] = os.path.join(TMP, "store")

from modules import catalog  # noqa: E402
from modules import data_store as ds  # noqa: E402
from modules import fingerprint as fp  # noqa: E402
from modules import library_scan as scan  # noqa: E402
from modules import test_fingerprint as samples  # noqa: E402

try:
    from mutagen.id3 import ID3, TALB, TBPM, TCON, TIT2, TKEY, TPE1
    HAVE_MUTAGEN = True
except ImportError:
    HAVE_MUTAGEN = False


def flac(seed, title="uno"):
    return samples.flac(samples.noise(seed), title)


class ScanCase(unittest.TestCase):
    def setUp(self):
        self.data = tempfile.mkdtemp(dir=TMP)
        patcher = mock.patch.object(ds, "BASE_DIR", self.data)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(catalog.close_all)
        catalog.close_all()
        self.music = tempfile.mkdtemp(dir=TMP)            # «la música del usuario»
        self.seed = 100

    def put(self, rel, data=None):
        path = os.path.join(self.music, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if data is None:
            self.seed += 1
            data = flac(self.seed)
        with open(path, "wb") as f:
            f.write(data)
        return path

    def folder(self, rel=""):
        path = os.path.join(self.music, rel)
        os.makedirs(path, exist_ok=True)
        return catalog.add_folder(path)["id"]

    def by_name(self):
        return {os.path.basename(t["path"]): t for t in catalog.tracks()}

    def snapshot(self):
        out = {}
        for root, _dirs, names in os.walk(self.music):
            for n in names:
                p = os.path.join(root, n)
                with open(p, "rb") as f:
                    out[p] = (f.read(), os.stat(p).st_mtime_ns)
        return out


# ------------------------------------------------------------------ carpetas

class FolderTests(ScanCase):
    def test_add_and_list(self):
        added = catalog.add_folder(self.music)
        self.assertEqual(added["absorbed"], [])
        [folder] = catalog.folders()
        self.assertEqual((folder["id"], folder["path"], folder["missing"]), (added["id"], added["path"], False))
        self.assertIsNone(folder["scanned_at"])

    def test_a_folder_that_does_not_exist(self):
        with self.assertRaises(catalog.FolderError) as cm:
            catalog.add_folder(os.path.join(self.music, "no_existe"))
        self.assertEqual(cm.exception.reason, "not_found")
        with self.assertRaises(catalog.FolderError):
            catalog.add_folder(self.put("tema.flac"))           # un archivo no es una carpeta
        self.assertEqual(catalog.folders(), [])

    def test_the_same_folder_twice(self):
        catalog.add_folder(self.music)
        for again in (self.music + os.sep, os.path.join(self.music, "x", "..")):
            with self.assertRaises(catalog.FolderError) as cm:
                catalog.add_folder(again if os.path.isdir(again) else self.music)
            self.assertEqual(cm.exception.reason, "already_added")
        self.assertEqual(len(catalog.folders()), 1)

    @unittest.skipUnless(os.name == "nt", "solo Windows ignora las mayúsculas en las rutas")
    def test_the_same_folder_with_other_case_on_windows(self):
        catalog.add_folder(self.music)
        with self.assertRaises(catalog.FolderError) as cm:
            catalog.add_folder(self.music.upper())
        self.assertEqual(cm.exception.reason, "already_added")

    def test_a_folder_inside_another_is_refused(self):
        outer = self.folder()
        with self.assertRaises(catalog.FolderError) as cm:
            catalog.add_folder(os.path.join(self.music, "Beats"))
        self.assertEqual(cm.exception.reason, "not_found")       # todavía no existe
        os.makedirs(os.path.join(self.music, "Beats"))
        with self.assertRaises(catalog.FolderError) as cm:
            catalog.add_folder(os.path.join(self.music, "Beats"))
        self.assertEqual((cm.exception.reason, cm.exception.other), ("inside_other", catalog.folders()[0]["path"]))
        self.assertEqual([f["id"] for f in catalog.folders()], [outer])

    def test_a_similar_name_is_not_inside(self):
        """`Música2` no está dentro de `Música`."""
        os.makedirs(os.path.join(self.music, "Musica"))
        os.makedirs(os.path.join(self.music, "Musica2"))
        catalog.add_folder(os.path.join(self.music, "Musica"))
        catalog.add_folder(os.path.join(self.music, "Musica2"))
        self.assertEqual(len(catalog.folders()), 2)

    def test_a_parent_folder_absorbs_the_ones_inside_keeping_their_tracks(self):
        self.put("Beats/uno.flac")
        self.put("Temas/dos.flac")
        self.put("suelto.flac")
        beats, temas = self.folder("Beats"), self.folder("Temas")
        scan.scan()
        before = self.by_name()
        catalog.edit_track(before["uno.flac"]["id"], title="Escrito a mano")
        added = catalog.add_folder(self.music)
        self.assertEqual(added["absorbed"], sorted([os.path.join(self.music, "Beats"),
                                                    os.path.join(self.music, "Temas")]))
        self.assertEqual([f["id"] for f in catalog.folders()], [added["id"]])
        after = self.by_name()
        for name in ("uno.flac", "dos.flac"):
            self.assertEqual(after[name]["id"], before[name]["id"])
            self.assertEqual(after[name]["folder_id"], added["id"])
        self.assertEqual(after["uno.flac"]["title"], "Escrito a mano")
        result = scan.scan()
        self.assertEqual((result["added"], result["unchanged"], result["missing"]), (1, 2, 0))
        self.assertNotIn(beats, [f["id"] for f in catalog.folders()])
        self.assertNotIn(temas, [f["id"] for f in catalog.folders()])

    def test_removing_a_folder_says_what_is_lost_and_does_not_touch_the_files(self):
        for i in range(3):
            self.put(f"tema{i}.flac")
        folder = self.folder()
        scan.scan()
        files = self.snapshot()
        catalog.edit_track(catalog.tracks()[0]["id"], genre="Trap")
        self.assertEqual(catalog.removal_impact(folder), {"tracks": 3, "manual": 1})
        self.assertEqual(catalog.remove_folder(folder), {"tracks": 3, "manual": 1})
        self.assertEqual((catalog.folders(), catalog.tracks()), ([], []))
        self.assertEqual(self.snapshot(), files)
        with self.assertRaises(catalog.FolderError) as cm:
            catalog.remove_folder(folder)
        self.assertEqual(cm.exception.reason, "unknown")

    def test_nothing_is_written_in_a_catalog_from_a_newer_app(self):
        catalog.connection()
        with mock.patch.object(catalog, "is_read_only", return_value=True):
            with self.assertRaises(catalog.FolderError) as cm:
                catalog.add_folder(self.music)
        self.assertEqual(cm.exception.reason, "read_only")


# ------------------------------------------------------------------ escaneo

class FirstScanTests(ScanCase):
    def test_one_track_per_audio_file_including_subfolders(self):
        self.put("Artista Uno - Tema Uno.wav", samples.wav(samples.noise(2)))
        self.put("sub/carpeta/dos.FLAC")
        self.put("tres.wav", samples.wav(samples.noise(1)))
        self.put("portada.jpg", b"no es audio")
        self.put("notas.txt", b"tampoco")
        folder = self.folder()
        result = scan.scan()
        self.assertEqual((result["total"], result["added"], result["missing"], result["cancelled"]), (3, 3, 0, False))
        tracks = self.by_name()
        self.assertEqual(sorted(tracks), ["Artista Uno - Tema Uno.wav", "dos.FLAC", "tres.wav"])
        first = tracks["Artista Uno - Tema Uno.wav"]
        self.assertEqual((first["artist"], first["title"]), ("Artista Uno", "Tema Uno"))
        for t in tracks.values():
            uuid.UUID(t["id"])
            self.assertEqual(t["folder_id"], folder)
            self.assertRegex(t["fingerprint"], r"^[0-9a-f]{64}$")
            self.assertEqual(t["fp_version"], fp.METHOD_VERSION)
            self.assertEqual(t["size"], os.path.getsize(t["path"]))
            self.assertFalse(t["missing"])
            self.assertEqual(t["manual_fields"], [])
        self.assertIsNotNone(catalog.folders()[0]["scanned_at"])

    def test_a_file_without_fingerprint_still_gets_its_track(self):
        self.put("roto.flac", b"no soy un flac")
        self.folder()
        result = scan.scan()
        self.assertEqual((result["added"], result["no_fingerprint"]), (1, 1))
        [track] = catalog.tracks()
        self.assertIsNone(track["fingerprint"])
        self.assertEqual(track["fp_version"], fp.METHOD_VERSION)

    def test_an_empty_catalog_or_folder(self):
        self.assertEqual(scan.scan()["total"], 0)
        self.folder()
        result = scan.scan()
        self.assertEqual((result["total"], result["added"], result["missing"]), (0, 0, 0))

    def test_progress_goes_from_zero_to_total(self):
        for i in range(5):
            self.put(f"t{i}.flac")
        self.folder()
        seen = []
        scan.scan(progress=lambda done, total, path: seen.append((done, total, path)))
        self.assertEqual([s[:2] for s in seen], [(i, 5) for i in range(6)])
        self.assertIsNone(seen[0][2])
        self.assertTrue(all(s[2].endswith(".flac") for s in seen[1:]))

    def test_a_failing_progress_callback_does_not_stop_the_scan(self):
        self.put("a.flac")
        self.folder()
        with self.assertLogs("artistos.library_scan", "WARNING"):
            result = scan.scan(progress=lambda *a: 1 / 0)
        self.assertEqual(result["added"], 1)

    def test_large_scans_are_saved_in_batches(self):
        for i in range(7):
            self.put(f"t{i}.flac")
        self.folder()
        with mock.patch.object(scan, "BATCH", 3), \
                mock.patch.object(catalog, "save_scanned", wraps=catalog.save_scanned) as save:
            scan.scan()
        self.assertEqual(save.call_count, 3)
        self.assertEqual(len(catalog.tracks()), 7)


class RescanTests(ScanCase):
    def setUp(self):
        super().setUp()
        for i in range(4):
            self.put(f"t{i}.flac")
        self.folder_id = self.folder()
        scan.scan()
        self.first = self.by_name()

    def test_rescanning_does_not_duplicate_nor_reread(self):
        with mock.patch.object(fp, "fingerprint", wraps=fp.fingerprint) as calls:
            result = scan.scan()
        self.assertEqual(calls.call_count, 0)
        self.assertEqual((result["unchanged"], result["added"], result["updated"], result["missing"]), (4, 0, 0, 0))
        self.assertEqual(self.by_name(), self.first)

    def test_a_changed_file_keeps_its_track(self):
        path = self.first["t1.flac"]["path"]
        self.put("t1.flac", flac(999))
        os.utime(path, ns=(10**15, 10**15))
        result = scan.scan()
        self.assertEqual((result["updated"], result["unchanged"]), (1, 3))
        after = self.by_name()["t1.flac"]
        self.assertEqual(after["id"], self.first["t1.flac"]["id"])
        self.assertNotEqual(after["fingerprint"], self.first["t1.flac"]["fingerprint"])
        self.assertEqual(after["mtime_ns"], 10**15)
        self.assertGreaterEqual(after["changed_at"], self.first["t1.flac"]["changed_at"])

    def test_a_touched_but_identical_file_is_not_a_change(self):
        os.utime(self.first["t2.flac"]["path"], ns=(10**15, 10**15))
        result = scan.scan()
        self.assertEqual(result["updated"], 0)           # solo cambió la fecha: misma ficha y mismos datos
        after = self.by_name()["t2.flac"]
        self.assertEqual(after["changed_at"], self.first["t2.flac"]["changed_at"])
        self.assertEqual(after["mtime_ns"], 10**15)       # pero la fecha nueva se guarda
        with mock.patch.object(fp, "fingerprint", wraps=fp.fingerprint) as calls:
            scan.scan()
        self.assertEqual(calls.call_count, 0)

    def test_what_disappears_is_not_found_and_comes_back(self):
        moved = os.path.join(TMP, f"fuera-{uuid.uuid4()}.flac")
        shutil.move(self.first["t0.flac"]["path"], moved)
        result = scan.scan()
        self.assertEqual((result["missing"], result["unchanged"]), (1, 3))
        tracks = self.by_name()
        self.assertEqual(len(tracks), 4)                  # nunca se borra la ficha
        self.assertTrue(tracks["t0.flac"]["missing"])
        self.assertEqual(scan.scan()["missing"], 0)       # no se cuenta dos veces
        shutil.move(moved, self.first["t0.flac"]["path"])
        result = scan.scan()
        self.assertEqual(result["found"], 1)
        back = self.by_name()["t0.flac"]
        self.assertFalse(back["missing"])
        self.assertEqual(back["id"], self.first["t0.flac"]["id"])

    def test_a_whole_folder_that_is_not_there(self):
        """Como un disco desconectado: todo queda «no encontrado», nada se borra, y vuelve al conectarlo."""
        away = self.music + "-desconectado"
        os.rename(self.music, away)
        try:
            result = scan.scan()
        finally:
            os.rename(away, self.music)
        self.assertEqual((result["missing_folders"], result["missing"]), (1, 4))
        self.assertTrue(catalog.folders()[0]["missing"])
        self.assertTrue(all(t["missing"] for t in catalog.tracks()))
        self.assertEqual(len(catalog.tracks()), 4)
        result = scan.scan()
        self.assertEqual((result["found"], result["missing"]), (4, 0))
        self.assertFalse(catalog.folders()[0]["missing"])
        self.assertEqual({n: t["id"] for n, t in self.by_name().items()},
                         {n: t["id"] for n, t in self.first.items()})

    def test_only_the_chosen_folders(self):
        other = tempfile.mkdtemp(dir=TMP)
        with open(os.path.join(other, "otro.flac"), "wb") as f:
            f.write(flac(5))
        other_id = catalog.add_folder(other)["id"]
        os.remove(self.first["t0.flac"]["path"])
        result = scan.scan(folder_ids=[other_id])
        self.assertEqual((result["added"], result["missing"]), (1, 0))
        self.assertFalse(self.by_name()["t0.flac"]["missing"])

    def test_a_new_fingerprint_method_recomputes(self):
        with mock.patch.object(fp, "METHOD_VERSION", fp.METHOD_VERSION + 1):
            result = scan.scan()
            self.assertEqual(result["unchanged"], 0)
            self.assertTrue(all(t["fp_version"] == fp.METHOD_VERSION for t in catalog.tracks()))
        self.assertEqual({t["id"] for t in catalog.tracks()}, {t["id"] for t in self.first.values()})

    def test_what_was_written_by_hand_is_not_overwritten(self):
        track = self.first["t1.flac"]
        catalog.edit_track(track["id"], title="Mi título", bpm=94)
        self.put("t1.flac", samples.flac(samples.noise(777), "otro"))
        os.utime(track["path"], ns=(2 * 10**15, 2 * 10**15))
        with mock.patch.object(scan, "read_tags", return_value={
                "title": "Del archivo", "artist": "Nuevo", "album": "", "genre": "Drill", "bpm": 140,
                "musical_key": "Am", "duration": 3.0}):
            scan.scan()
        after = catalog.get_track(track["id"])
        self.assertEqual((after["title"], after["bpm"]), ("Mi título", 94))
        self.assertEqual((after["artist"], after["genre"], after["musical_key"]), ("Nuevo", "Drill", "Am"))
        self.assertEqual(after["manual_fields"], ["bpm", "title"])
        self.assertNotEqual(after["fingerprint"], track["fingerprint"])

    def test_edit_track_only_accepts_tag_fields(self):
        with self.assertRaises(ValueError):
            catalog.edit_track(self.first["t0.flac"]["id"], path="C:/otra")
        with self.assertRaises(KeyError):
            catalog.edit_track("no-existe", title="x")


class RelocateTests(ScanCase):
    """Tarea 9: los archivos movidos o renombrados recuperan su ficha por la huella, nunca por el nombre."""

    def setUp(self):
        super().setUp()
        for i in range(4):
            self.put(f"t{i}.flac")                        # semillas 101 a 104
        self.folder_id = self.folder()
        scan.scan()
        self.first = self.by_name()

    def assertRelocated(self, result, old, new_name):
        self.assertEqual((result["relocated"], result["added"], result["missing"], result["doubts"]), (1, 0, 0, 0))
        tracks = self.by_name()
        self.assertEqual(len(tracks), 4)
        if os.path.basename(old["path"]) != new_name:
            self.assertNotIn(os.path.basename(old["path"]), tracks)
        now = tracks[new_name]
        self.assertEqual(now["id"], old["id"])
        self.assertFalse(now["missing"])
        self.assertEqual(now["added_at"], old["added_at"])
        return now

    def test_a_renamed_file_keeps_its_track(self):
        old = self.first["t3.flac"]
        os.rename(old["path"], os.path.join(self.music, "renombrado.flac"))
        now = self.assertRelocated(scan.scan(), old, "renombrado.flac")
        self.assertEqual(now["path"], os.path.join(self.music, "renombrado.flac"))
        self.assertEqual(scan.scan()["relocated"], 0)    # el siguiente escaneo no ve nada raro

    def test_a_file_moved_to_a_subfolder(self):
        old = self.first["t1.flac"]
        os.makedirs(os.path.join(self.music, "sub"))
        shutil.move(old["path"], os.path.join(self.music, "sub", "t1.flac"))
        now = self.assertRelocated(scan.scan(), old, "t1.flac")
        self.assertEqual(now["path"], os.path.join(self.music, "sub", "t1.flac"))

    def test_a_file_moved_to_another_folder_of_the_catalog(self):
        other = tempfile.mkdtemp(dir=TMP)
        other_id = catalog.add_folder(other)["id"]
        old = self.first["t0.flac"]
        shutil.move(old["path"], os.path.join(other, "t0.flac"))
        now = self.assertRelocated(scan.scan(), old, "t0.flac")
        self.assertEqual(now["folder_id"], other_id)
        self.assertEqual(len(catalog.tracks(self.folder_id)), 3)

    def test_moved_with_edited_tags_takes_the_new_tags_but_keeps_what_was_written_by_hand(self):
        old = self.first["t2.flac"]
        catalog.edit_track(old["id"], genre="Boom bap")
        os.remove(old["path"])
        path = self.put("otro sitio.flac", flac(103, title="dos"))   # el mismo audio con otra etiqueta
        now = self.assertRelocated(scan.scan(), old, "otro sitio.flac")
        # Sin mutagen (como en el CI) el título sale del nombre del archivo: en los dos casos, del archivo nuevo.
        self.assertEqual(now["title"], "dos" if HAVE_MUTAGEN else "otro sitio")
        self.assertEqual(now["title"], scan.read_tags(path)["title"])
        self.assertEqual(now["genre"], "Boom bap")
        self.assertEqual(now["manual_fields"], ["genre"])
        self.assertEqual(now["fingerprint"], old["fingerprint"])

    def test_two_copies_are_a_doubt_and_nothing_is_chosen(self):
        old = self.first["t0.flac"]
        shutil.copy(old["path"], os.path.join(self.music, "copia 1.flac"))
        shutil.move(old["path"], os.path.join(self.music, "copia 2.flac"))
        result = scan.scan()
        self.assertEqual((result["relocated"], result["added"], result["missing"], result["doubts"]), (0, 2, 1, 1))
        [doubt] = catalog.relocation_doubts()
        self.assertEqual(doubt["fingerprint"], old["fingerprint"])
        self.assertEqual([t["id"] for t in doubt["missing"]], [old["id"]])
        self.assertEqual(sorted(os.path.basename(t["path"]) for t in doubt["present"]), ["copia 1.flac", "copia 2.flac"])
        self.assertEqual(scan.scan()["doubts"], 1)        # la duda sigue hasta que se decida
        chosen = self.by_name()["copia 2.flac"]
        catalog.relink(old["id"], chosen["id"])
        tracks = self.by_name()
        self.assertEqual(tracks["copia 2.flac"]["id"], old["id"])
        self.assertIn("copia 1.flac", tracks)
        self.assertIsNone(catalog.get_track(chosen["id"]))
        self.assertEqual(catalog.relocation_doubts(), [])

    def test_two_lost_tracks_with_the_same_audio_are_a_doubt(self):
        a = self.put("a.flac", flac(500))
        b = self.put("b.flac", flac(500))
        scan.scan()
        os.remove(a)
        os.rename(b, os.path.join(self.music, "c.flac"))
        result = scan.scan()
        self.assertEqual((result["relocated"], result["doubts"]), (0, 1))
        [doubt] = catalog.relocation_doubts()
        self.assertEqual((len(doubt["missing"]), len(doubt["present"])), (2, 1))

    def test_a_lost_track_with_an_old_copy_still_present_is_a_doubt(self):
        a = self.put("a.flac", flac(500))
        self.put("b.flac", flac(500))
        scan.scan()
        os.remove(a)
        result = scan.scan()
        self.assertEqual((result["relocated"], result["missing"], result["doubts"]), (0, 1, 1))
        self.assertIn("b.flac", self.by_name())          # la otra ficha no se toca

    def test_a_converted_file_is_not_matched(self):
        old = self.first["t0.flac"]
        os.remove(old["path"])
        self.put("t0.wav", samples.wav(samples.noise(101)))
        result = scan.scan()
        self.assertEqual((result["relocated"], result["added"], result["missing"], result["doubts"]), (0, 1, 1, 0))
        self.assertTrue(self.by_name()["t0.flac"]["missing"])

    def test_the_same_name_with_other_audio_is_not_matched(self):
        """No se busca por el nombre, como hace ds.resolve_path."""
        old = self.first["t1.flac"]
        os.makedirs(os.path.join(self.music, "sub"))
        os.remove(old["path"])
        self.put(os.path.join("sub", "t1.flac"), flac(777))
        result = scan.scan()
        self.assertEqual((result["relocated"], result["added"], result["missing"]), (0, 1, 1))

    def test_without_fingerprint_there_is_no_match(self):
        old = self.first["t1.flac"]
        os.rename(old["path"], os.path.join(self.music, "renombrado.flac"))
        with mock.patch.object(fp, "fingerprint", side_effect=fp.FingerprintError("x")):
            result = scan.scan()
        self.assertEqual((result["relocated"], result["added"], result["missing"], result["doubts"]), (0, 1, 1, 0))

    def test_another_method_version_is_not_matched(self):
        old = self.first["t1.flac"]
        os.rename(old["path"], os.path.join(self.music, "renombrado.flac"))
        with mock.patch.object(fp, "METHOD_VERSION", fp.METHOD_VERSION + 1):
            result = scan.scan()
        self.assertEqual(result["relocated"], 0)

    def test_a_copy_from_a_disconnected_disk_is_not_a_move(self):
        disk = tempfile.mkdtemp(dir=TMP)
        with open(os.path.join(disk, "del disco.flac"), "wb") as f:
            f.write(flac(600))
        catalog.add_folder(disk)
        scan.scan()
        shutil.copy(os.path.join(disk, "del disco.flac"), os.path.join(self.music, "copiado.flac"))
        away = disk + "-desconectado"
        os.rename(disk, away)
        try:
            result = scan.scan()
            self.assertEqual((result["relocated"], result["added"], result["doubts"]), (0, 1, 1))
        finally:
            os.rename(away, disk)
        result = scan.scan()                             # al volver el disco, las dos fichas siguen
        self.assertEqual((result["found"], result["doubts"]), (1, 0))
        self.assertEqual({"del disco.flac", "copiado.flac"} <= set(self.by_name()), True)

    def test_after_a_cancelled_scan_it_is_a_doubt_not_a_loss(self):
        """Cancelado, la antigua no se da por perdida; en el siguiente escaneo la nueva ya no es nueva."""
        old = self.first["t3.flac"]
        os.rename(old["path"], os.path.join(self.music, "renombrado.flac"))   # se escanea la primera
        cancel = threading.Event()

        def progress(done, total, path):
            if done >= 1:
                cancel.set()
        result = scan.scan(progress=progress, cancel=cancel)
        self.assertEqual((result["cancelled"], result["relocated"], result["missing"]), (True, 0, 0))
        result = scan.scan()
        self.assertEqual((result["relocated"], result["missing"], result["doubts"]), (0, 1, 1))
        catalog.relink(old["id"], self.by_name()["renombrado.flac"]["id"])
        self.assertEqual(self.by_name()["renombrado.flac"]["id"], old["id"])

    def test_link_file_by_hand_with_a_converted_file(self):
        old = self.first["t0.flac"]
        catalog.edit_track(old["id"], title="A mano")
        os.remove(old["path"])
        wav = self.put("t0.wav", samples.wav(samples.noise(101)))
        scan.scan()
        scan.link_file(old["id"], wav)
        tracks = self.by_name()
        self.assertEqual(len(tracks), 4)
        now = tracks["t0.wav"]
        self.assertEqual((now["id"], now["title"], now["missing"]), (old["id"], "A mano", False))
        self.assertNotEqual(now["fingerprint"], old["fingerprint"])
        self.assertEqual(scan.scan()["relocated"], 0)

    def test_link_file_with_a_file_that_has_no_track_yet(self):
        old = self.first["t0.flac"]
        os.remove(old["path"])
        scan.scan()
        wav = self.put("nuevo.wav", samples.wav(samples.noise(101)))
        scan.link_file(old["id"], wav)
        self.assertEqual(self.by_name()["nuevo.wav"]["id"], old["id"])
        self.assertEqual(scan.scan()["added"], 0)

    def test_link_errors(self):
        old = self.first["t0.flac"]
        present = self.first["t1.flac"]
        os.remove(old["path"])
        scan.scan()
        outside = os.path.join(TMP, f"fuera-{uuid.uuid4()}.flac")
        with open(outside, "wb") as f:
            f.write(flac(101))
        cases = [(lambda: scan.link_file(old["id"], outside + "x"), "not_found"),
                 (lambda: scan.link_file(old["id"], self.music), "not_found"),
                 (lambda: scan.link_file(old["id"], outside), "outside_folders"),
                 (lambda: scan.link_file(present["id"], present["path"]), "not_missing"),
                 (lambda: scan.link_file("no existe", present["path"]), "unknown"),
                 (lambda: catalog.relink(old["id"], old["id"]), "same"),
                 (lambda: catalog.relink(present["id"], old["id"]), "not_missing"),
                 (lambda: catalog.relink(old["id"], "no existe"), "unknown")]
        before = self.by_name()
        for call, reason in cases:
            with self.subTest(reason=reason), self.assertRaises(catalog.LinkError) as err:
                call()
            self.assertEqual(err.exception.reason, reason)
        self.assertEqual(self.by_name(), before)          # ningún error deja nada a medias

    def test_no_music_file_is_modified(self):
        catalog.edit_track(self.first["t2.flac"]["id"], title="A mano")
        os.rename(self.first["t2.flac"]["path"], os.path.join(self.music, "renombrado.flac"))
        before = self.snapshot()
        scan.scan()
        self.assertEqual(self.snapshot(), before)


class CancelTests(ScanCase):
    def test_cancelling_keeps_what_was_done_and_marks_nothing_missing(self):
        for i in range(3):
            self.put(f"viejo{i}.flac")
        self.folder()
        scan.scan()
        os.remove(os.path.join(self.music, "viejo0.flac"))
        for i in range(6):
            self.put(f"nuevo{i}.flac")
        cancel = threading.Event()

        def progress(done, total, path):
            if done == 3:
                cancel.set()

        result = scan.scan(progress=progress, cancel=cancel)
        self.assertTrue(result["cancelled"])
        self.assertEqual(result["missing"], 0)
        tracks = self.by_name()
        self.assertFalse(tracks["viejo0.flac"]["missing"])     # no se vio entera: no se da por perdido
        self.assertEqual(sum(n.startswith("nuevo") for n in tracks), 3)   # lo hecho antes de cancelar queda
        self.assertIsNotNone(catalog.folders()[0]["scanned_at"])
        result = scan.scan()
        self.assertEqual((result["added"], result["missing"]), (3, 1))

    def test_cancelled_before_starting(self):
        self.put("a.flac")
        self.folder()
        cancel = threading.Event()
        cancel.set()
        result = scan.scan(cancel=cancel)
        self.assertTrue(result["cancelled"])
        self.assertEqual(catalog.tracks(), [])

    def test_an_unreadable_subfolder_marks_nothing_missing(self):
        self.put("a.flac")
        self.put("sub/b.flac")
        self.folder()
        scan.scan()
        os.remove(os.path.join(self.music, "a.flac"))
        real_walk = os.walk

        def walk(top, onerror=None, **kw):
            onerror(PermissionError(13, "Acceso denegado", os.path.join(top, "sub")))
            yield from real_walk(top, onerror=onerror, **kw)

        with mock.patch.object(scan.os, "walk", walk), self.assertLogs("artistos.library_scan", "WARNING"):
            result = scan.scan()
        self.assertEqual((result["incomplete_folders"], result["missing"]), (1, 0))
        self.assertFalse(self.by_name()["a.flac"]["missing"])


class AccessTests(ScanCase):
    def setUp(self):
        super().setUp()
        self.put("a.flac")
        self.put("b.webm", samples.webm(3))
        self.folder()
        scan.scan()

    def test_without_permission_nothing_is_touched(self):
        os.remove(os.path.join(self.music, "a.flac"))
        self.put("nuevo.flac")
        before = catalog.tracks()
        with mock.patch.object(scan.os, "walk", side_effect=AssertionError("no debe leer")):
            result = scan.scan(access=scan.NONE)
        self.assertTrue(result["no_access"])
        self.assertEqual(catalog.tracks(), before)

    def test_with_audio_only_the_webm_files_are_not_lost(self):
        os.remove(os.path.join(self.music, "b.webm"))          # como Android sin el permiso de vídeo
        os.remove(os.path.join(self.music, "a.flac"))
        result = scan.scan(access=scan.AUDIO_ONLY)
        self.assertEqual(result["missing"], 1)
        tracks = self.by_name()
        self.assertTrue(tracks["a.flac"]["missing"])
        self.assertFalse(tracks["b.webm"]["missing"])
        self.assertEqual(scan.scan()["missing"], 1)             # con todos los permisos, sí falta

    def test_the_values_are_those_of_media_access(self):
        import fake_flet
        fake_flet.install()
        from modules import media_access
        self.assertEqual((scan.ALL, scan.AUDIO_ONLY, scan.NONE),
                         (media_access.ALL, media_access.AUDIO_ONLY, media_access.NONE))


class ThreadTests(ScanCase):
    def test_only_one_scan_at_a_time(self):
        self.put("a.flac")
        self.folder()
        with scan._busy:
            self.assertTrue(scan.is_running())
            with self.assertRaises(scan.ScanBusy):
                scan.scan()
            done = []
            scan.start(on_done=lambda summary, error: done.append((summary, error))).join(5)
        self.assertIsNone(done[0][0])
        self.assertIsInstance(done[0][1], scan.ScanBusy)
        self.assertFalse(scan.is_running())

    def test_start_runs_in_a_thread_with_its_own_connection(self):
        for i in range(3):
            self.put(f"t{i}.flac")
        self.folder()
        done, threads = [], set()

        def progress(*_a):
            threads.add(threading.current_thread().name)

        scan.start(progress=progress, on_done=lambda s, e: done.append((s, e))).join(10)
        summary, error = done[0]
        self.assertIsNone(error)
        self.assertEqual(summary["added"], 3)
        self.assertEqual(threads, {"library-scan"})
        self.assertEqual(len(catalog.tracks()), 3)                # lo ve otro hilo

    def test_an_error_reaches_on_done(self):
        self.folder()
        done = []
        with mock.patch.object(catalog, "folders", side_effect=RuntimeError("roto")), \
                self.assertLogs("artistos.library_scan", "WARNING"):
            scan.start(on_done=lambda s, e: done.append((s, e))).join(5)
        self.assertIsInstance(done[0][1], RuntimeError)
        self.assertFalse(scan.is_running())


class ReadOnlyFilesTests(ScanCase):
    def test_no_file_is_modified(self):
        self.put("a.flac")
        self.put("b.mp3", samples.id3v2("x") + samples.mp3_frames(2))
        self.put("c.wav", samples.wav(samples.noise(3)))
        self.put("d.m4a", samples.m4a(samples.noise(4)))
        self.put("e.ogg", samples.ogg(samples.vorbis_packets(5)))
        self.put("f.opus", samples.ogg(samples.opus_packets(6)))
        self.put("g.webm", samples.webm(7))
        self.put("h.aac", samples.noise(8))
        self.put("roto.flac", b"roto")
        for path in self.snapshot():
            os.utime(path, ns=(10**18, 10**18))
        before = self.snapshot()
        folder = self.folder()
        scan.scan()
        catalog.edit_track(catalog.tracks()[0]["id"], title="A mano")
        scan.scan()
        catalog.remove_folder(folder)
        self.assertEqual(self.snapshot(), before)


@unittest.skipUnless(HAVE_MUTAGEN, "mutagen no está instalado")
class TagTests(ScanCase):
    def test_the_tags_of_an_mp3(self):
        path = self.put("archivo - nombre.mp3", samples.mp3_frames(9, 40))
        tags = ID3()
        for frame in (TIT2(encoding=3, text=["Título"]), TPE1(encoding=3, text=["Artista"]),
                      TALB(encoding=3, text=["Álbum"]), TCON(encoding=3, text=["Trap"]),
                      TBPM(encoding=3, text=["92.5"]), TKEY(encoding=3, text=["Am"])):
            tags.add(frame)
        tags.save(path, v2_version=3)
        self.assertEqual(scan.read_tags(path), {"title": "Título", "artist": "Artista", "album": "Álbum",
                                                "genre": "Trap", "bpm": 92, "musical_key": "Am",
                                                "duration": unittest.mock.ANY})
        self.assertGreater(scan.read_tags(path)["duration"], 0)

    def test_the_old_unknown_word_is_left_empty(self):
        path = self.put("x.mp3", samples.mp3_frames(10))
        tags = ID3()
        tags.add(TPE1(encoding=3, text=["Desconocido"]))
        tags.save(path)
        self.assertEqual(scan.read_tags(path)["artist"], "")

    def test_without_tags_the_name_is_used(self):
        path = self.put("Alguien - Algo.flac")
        tags = scan.read_tags(path)
        self.assertEqual((tags["artist"], tags["title"]), ("Alguien", "uno"))  # el FLAC lleva TITLE=uno
        path = self.put("Sin guion.wav", samples.wav(samples.noise(11)))
        self.assertEqual(scan.read_tags(path)["title"], "Sin guion")


class NoMutagenTests(ScanCase):
    def test_without_mutagen_the_name_is_enough(self):
        path = self.put("Alguien - Algo.flac")
        with mock.patch.object(scan, "HAVE_MUTAGEN", False):
            tags = scan.read_tags(path)
        self.assertEqual(tags, {"title": "Algo", "artist": "Alguien", "album": "", "genre": "", "bpm": None,
                                "musical_key": "", "duration": 0.0})


if __name__ == "__main__":
    unittest.main()
