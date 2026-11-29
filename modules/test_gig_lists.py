"""Pruebas de las listas que Gig Sync deja en el destino. Discos inventados en carpetas temporales."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
TMP = tempfile.mkdtemp()
os.environ["FLET_APP_STORAGE_DATA"] = os.path.join(TMP, "store")

from modules import data_store as ds  # noqa: E402
ds.BUNDLED_FILE = ds.DATA_FILE  # sin siembra: las pruebas no leen el artist_os_data.json real
from modules import gig_lists as gl, serato  # noqa: E402

CRATE = "ArtistOS - Set.crate"


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(dir=TMP)
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.root = os.path.join(self.dir, "disco")            # hace de raíz del USB
        self.dest = os.path.join(self.root, "Música")
        os.makedirs(self.dest)
        self.crates = os.path.join(self.root, "_Serato_", "Subcrates")
        self.lists = os.path.join(self.dest, gl.LISTS_DIR)
        self.backups = os.path.join(self.root, "_Serato_", serato.BACKUPS_DIR)

    def tracks(self, *names):
        return [{"path": os.path.join(self.dest, name), "title": os.path.splitext(name)[0],
                 "artist": "Ana", "duration": 61.9} for name in names]

    def write(self, *names, list_id="pl", name="Set"):
        return gl.write(self.dest, self.root, list_id, name, self.tracks(*names))

    @staticmethod
    def summary(outcome):
        return [(r.kind, r.status, r.name, r.renamed) for r in outcome.lists]

    @staticmethod
    def read(*path):
        with open(os.path.join(*path), "rb") as f:
            return f.read()

    @staticmethod
    def save(data, *path):
        os.makedirs(os.path.dirname(os.path.join(*path)), exist_ok=True)
        with open(os.path.join(*path), "wb") as f:
            f.write(data)

    def in_crate(self, name=CRATE):
        return [p.rsplit("/", 1)[-1] for p in serato.read_paths(self.read(self.crates, name))]

    def m3u8(self, name="Set.m3u8"):
        return self.read(self.lists, name).decode("utf-8").split("\n")

    def files(self, folder):
        return sorted(os.listdir(folder)) if os.path.isdir(folder) else []


class WhereTests(unittest.TestCase):
    def test_solo_en_un_disco_con_letra_que_no_sea_el_del_sistema(self):
        system = {"C:"}
        self.assertEqual(gl.disk_root("D:\\Musica\\set", system), ("D:" + os.sep, ""))
        self.assertEqual(gl.disk_root("d:\\", system), ("D:" + os.sep, ""))
        self.assertEqual(gl.disk_root("C:\\Users\\x\\usb", system), ("", gl.SYSTEM_DISK))
        self.assertEqual(gl.disk_root("c:/otra", system), ("", gl.SYSTEM_DISK))
        self.assertEqual(gl.disk_root("\\\\servidor\\musica", system), ("", gl.NETWORK))
        self.assertEqual(gl.disk_root("/media/usb", system), ("", gl.NOT_WINDOWS))

    def test_el_disco_del_sistema_y_el_de_la_carpeta_personal(self):
        with mock.patch.dict(os.environ, {"SystemDrive": "c:"}), \
                mock.patch.object(gl.os.path, "expanduser", return_value="E:\\perfil"):
            self.assertEqual(gl.disk_root("C:\\x")[1], gl.SYSTEM_DISK)
            self.assertEqual(gl.disk_root("E:\\x")[1], gl.SYSTEM_DISK)
            self.assertEqual(gl.disk_root("F:\\x")[1], "")


class WriteTests(Base):
    def test_crea_las_dos_en_el_orden_de_la_tracklist(self):
        outcome = self.write("b.mp3", "a.mp3")
        self.assertEqual(self.summary(outcome), [(gl.SERATO, gl.NEW, "ArtistOS - Set", False),
                                                 (gl.M3U8, gl.NEW, "Set", False)])
        self.assertTrue(outcome.record_saved)
        expected = [serato.crate_path(t["path"]) for t in self.tracks("b.mp3", "a.mp3")]
        self.assertEqual(serato.read_paths(self.read(self.crates, CRATE)), expected)
        self.assertEqual(self.m3u8(), ["#EXTM3U", "#EXTINF:61,Ana - b", "../b.mp3",
                                       "#EXTINF:61,Ana - a", "../a.mp3", ""])
        self.assertEqual(self.files(self.lists), ["Set.m3u8", gl.RECORD_NAME])
        self.assertEqual(self.files(self.crates), [CRATE])
        self.assertEqual(self.files(self.backups), [])

    def test_el_registro_no_guarda_rutas(self):
        self.write("a.mp3")
        record = self.read(self.lists, gl.RECORD_NAME).decode("utf-8")
        self.assertNotIn("a.mp3", record)
        self.assertNotIn("Música", record)

    def test_lo_que_ya_esta_igual_no_se_vuelve_a_escribir(self):
        self.write("a.mp3", "b.mp3")
        with mock.patch.object(gl, "_write_atomic", side_effect=AssertionError("no debe escribir")):
            outcome = self.write("a.mp3", "b.mp3")
        self.assertEqual([r.status for r in outcome.lists], [gl.UNCHANGED, gl.UNCHANGED])

    def test_actualiza_las_suyas_y_copia_antes_la_de_serato(self):
        self.write("a.mp3", "b.mp3")
        before = self.read(self.crates, CRATE)
        outcome = self.write("b.mp3", "a.mp3", "c.mp3")
        self.assertEqual(self.summary(outcome), [(gl.SERATO, gl.UPDATED, "ArtistOS - Set", False),
                                                 (gl.M3U8, gl.UPDATED, "Set", False)])
        self.assertEqual(self.in_crate(), ["b.mp3", "a.mp3", "c.mp3"])
        copies = self.files(self.backups)
        self.assertEqual(len(copies), 1)
        self.assertEqual(self.read(self.backups, copies[0]), before)
        self.assertEqual(self.files(self.crates), [CRATE])
        self.assertEqual(self.write("c.mp3").lists[0].status, gl.UPDATED)     # y la vez siguiente

    def test_las_columnas_que_anade_serato_no_cuentan_como_cambio_y_quedan_en_la_copia(self):
        self.write("a.mp3")
        with_columns = self.read(self.crates, CRATE) + serato._chunk("ovct", b"columnas")
        self.save(with_columns, self.crates, CRATE)
        self.assertEqual(self.write("a.mp3").lists[0].status, gl.UNCHANGED)
        self.assertEqual(self.write("b.mp3").lists[0].status, gl.UPDATED)
        self.assertEqual(self.read(self.backups, self.files(self.backups)[0]), with_columns)

    def test_una_lista_cambiada_en_serato_no_se_pisa(self):
        self.write("a.mp3", "b.mp3")
        mine = serato.crate_bytes([t["path"] for t in self.tracks("b.mp3", "a.mp3")])
        self.save(mine, self.crates, CRATE)
        outcome = self.write("a.mp3", "b.mp3", "c.mp3")
        self.assertEqual(self.summary(outcome)[0], (gl.SERATO, gl.NEW, "ArtistOS - Set (2)", True))
        self.assertEqual(self.read(self.crates, CRATE), mine)
        self.assertEqual(self.in_crate("ArtistOS - Set (2).crate"), ["a.mp3", "b.mp3", "c.mp3"])
        # A partir de ahora la suya es la «(2)»: se actualiza esa, sin crear una «(3)».
        outcome = self.write("c.mp3")
        self.assertEqual(self.summary(outcome)[0], (gl.SERATO, gl.UPDATED, "ArtistOS - Set (2)", False))
        self.assertEqual(self.read(self.crates, CRATE), mine)
        self.assertEqual(self.files(self.crates), ["ArtistOS - Set (2).crate", CRATE])

    def test_un_m3u8_retocado_no_se_pisa(self):
        self.write("a.mp3")
        mine = self.read(self.lists, "Set.m3u8") + b"# nota mia\n"
        self.save(mine, self.lists, "Set.m3u8")
        outcome = self.write("b.mp3")
        self.assertEqual(self.summary(outcome)[1], (gl.M3U8, gl.NEW, "Set (2)", True))
        self.assertEqual(self.read(self.lists, "Set.m3u8"), mine)

    def test_lo_que_ya_habia_no_se_pisa_aunque_tenga_el_nombre(self):
        other = serato.crate_bytes(["otra/cancion.mp3"])
        self.save(other, self.crates, "artistos - SET.crate")          # sin mirar mayúsculas
        self.save(b"no es un m3u8 mio", self.lists, "Set.m3u8")
        outcome = self.write("a.mp3")
        self.assertEqual([(r.status, r.renamed) for r in outcome.lists], [(gl.NEW, True)] * 2)
        self.assertEqual(self.read(self.crates, "artistos - SET.crate"), other)
        self.assertEqual(self.read(self.lists, "Set.m3u8"), b"no es un m3u8 mio")

    def test_un_archivo_que_no_es_una_lista_no_se_pisa(self):
        self.save(b"basura", self.crates, CRATE)
        self.assertEqual(self.write("a.mp3").lists[0].name, "ArtistOS - Set (2)")
        self.assertEqual(self.read(self.crates, CRATE), b"basura")

    def test_una_identica_que_no_consta_no_se_duplica_ni_se_hace_suya(self):
        data = serato.crate_bytes([t["path"] for t in self.tracks("a.mp3")])
        self.save(data, self.crates, CRATE)
        self.assertEqual(self.write("a.mp3").lists[0].status, gl.UNCHANGED)
        self.assertEqual(self.write("b.mp3").lists[0].name, "ArtistOS - Set (2)")
        self.assertEqual(self.read(self.crates, CRATE), data)

    def test_otra_tracklist_con_el_mismo_nombre_no_pisa_la_primera(self):
        self.write("a.mp3", list_id="una")
        outcome = self.write("b.mp3", list_id="otra")
        self.assertEqual([(r.status, r.renamed) for r in outcome.lists], [(gl.NEW, True)] * 2)
        self.assertEqual(self.in_crate(), ["a.mp3"])
        # Y cada una sigue actualizando la suya.
        self.assertEqual(self.write("c.mp3", list_id="una").lists[0].name, "ArtistOS - Set")
        self.assertEqual(self.write("d.mp3", list_id="otra").lists[0].name, "ArtistOS - Set (2)")

    def test_sin_registro_no_se_pisa_nada(self):
        self.write("a.mp3")
        os.remove(os.path.join(self.lists, gl.RECORD_NAME))
        outcome = self.write("b.mp3")
        self.assertEqual([r.status for r in outcome.lists], [gl.NEW, gl.NEW])
        self.assertEqual(self.in_crate(), ["a.mp3"])

    def test_un_registro_danado_o_inventado_no_da_permiso_para_pisar(self):
        record = os.path.join(self.lists, gl.RECORD_NAME)
        for bad in (b"{", b"[]", b'{"format": "otro"}', b'{"format": "artistos-listas", "version": 1, '
                    b'"lists": [1, {"kind": "serato"}, {"kind": "x", "file": "a", "list_id": "pl", "print": ""}]}'):
            shutil.rmtree(self.root)
            os.makedirs(self.dest)
            self.save(b"basura", self.crates, CRATE)
            self.save(bad, record)
            outcome = self.write("a.mp3")
            self.assertTrue(outcome.record_saved, bad)
            self.assertEqual(self.read(self.crates, CRATE), b"basura", bad)

    def test_un_registro_de_una_version_mas_nueva_no_se_toca(self):
        newer = json.dumps({"format": "artistos-listas", "version": 2, "lists": []}).encode()
        self.save(newer, self.lists, gl.RECORD_NAME)
        outcome = self.write("a.mp3")
        self.assertEqual([r.status for r in outcome.lists], [gl.NEW, gl.NEW])
        self.assertFalse(outcome.record_saved)
        self.assertEqual(self.read(self.lists, gl.RECORD_NAME), newer)

    def test_si_falla_la_copia_de_seguridad_no_se_reemplaza(self):
        self.write("a.mp3")
        with mock.patch.object(serato, "backup", side_effect=OSError("sin sitio")):
            outcome = self.write("b.mp3")
        self.assertEqual([r.status for r in outcome.lists], [gl.FAILED, gl.UPDATED])
        self.assertIn("sin sitio", outcome.lists[0].error)
        self.assertEqual(self.in_crate(), ["a.mp3"])
        self.assertEqual(self.write("b.mp3").lists[0].status, gl.UPDATED)     # sigue siendo suya

    def test_un_fallo_al_escribir_no_deja_nada_a_medias(self):
        self.write("a.mp3")
        with mock.patch.object(gl.os, "replace", side_effect=OSError("desconectado")):
            outcome = self.write("b.mp3")
        self.assertEqual([r.status for r in outcome.lists], [gl.FAILED, gl.FAILED])
        self.assertEqual(self.in_crate(), ["a.mp3"])
        self.assertEqual(self.files(self.crates), [CRATE])
        self.assertEqual(self.files(self.lists), ["Set.m3u8", gl.RECORD_NAME])

    def test_si_no_puede_guardar_el_registro_lo_dice(self):
        with mock.patch.object(gl, "_save_record", return_value=False):
            outcome = self.write("a.mp3")
        self.assertEqual([r.status for r in outcome.lists], [gl.NEW, gl.NEW])
        self.assertFalse(outcome.record_saved)

    def test_no_pisa_una_lista_que_aparece_mientras_tanto(self):
        path = os.path.join(self.dir, "lista")
        self.save(b"otra", path)
        with self.assertRaises(FileExistsError):
            gl._write_atomic(path, b"mia", replace=False)
        self.assertEqual(self.read(path), b"otra")
        self.assertEqual(os.listdir(self.dir).count("lista" + gl._TMP_SUFFIX), 0)

    def test_si_el_destino_ya_no_esta_no_lo_vuelve_a_crear(self):
        os.rmdir(self.dest)
        outcome = self.write("a.mp3")
        self.assertEqual([r.status for r in outcome.lists], [gl.FAILED, gl.FAILED])
        self.assertFalse(os.path.exists(self.dest))
        self.assertFalse(os.path.exists(self.crates))

    def test_destino_en_la_raiz_del_disco(self):
        self.dest = self.root
        self.lists = os.path.join(self.root, gl.LISTS_DIR)
        self.write("a.mp3")
        self.assertEqual(self.m3u8()[2], "../a.mp3")
        self.assertEqual(self.in_crate(), ["a.mp3"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
