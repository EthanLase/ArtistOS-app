"""Pruebas de las tracklists: datos de cada entrada y exportaciones. Todo con datos inventados."""
import csv
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp()
os.environ["FLET_APP_STORAGE_DATA"] = os.path.join(TMP, "store")

from modules import data_store as ds  # noqa: E402
ds.BUNDLED_FILE = ds.DATA_FILE  # sin siembra: las pruebas no leen el artist_os_data.json real
from modules import tracklists as tl  # noqa: E402
from modules import catalog, i18n  # noqa: E402


def track(name, **meta):
    base = {"path": os.path.join(TMP, name), "title": "Tema", "artist": "", "album": "",
            "genre": "", "duration": 0.0, "bpm": "", "key": ""}
    base.update(meta)
    return base


class MetaTests(unittest.TestCase):
    def test_la_palabra_antigua_cuenta_como_vacio(self):
        self.assertEqual(tl.clean_meta("Desconocido"), "")
        self.assertEqual(tl.clean_meta(""), "")
        self.assertEqual(tl.clean_meta(None), "")

    def test_un_nombre_de_verdad_no_cambia(self):
        for name in ("Ana", "Desconocidos", "El Desconocido"):
            self.assertEqual(tl.clean_meta(name), name)

    def test_una_entrada_nueva_no_guarda_la_palabra(self):
        playlist = {"id": "pl", "name": "Set", "tracks": []}
        tl.add_tracks(playlist, [track("a.mp3", artist="Desconocido", album="Desconocido")])
        self.assertEqual((playlist["tracks"][0]["artist"], playlist["tracks"][0]["album"]), ("", ""))

    def test_leer_no_reescribe_lo_guardado(self):
        old = {"path": "x.mp3", "title": "Tema", "artist": "Desconocido", "album": "Desconocido"}
        playlist = {"id": "pl", "name": "Set", "tracks": [old]}
        tl.add_tracks(playlist, [track("b.mp3", artist="Ana")])
        self.assertEqual(old["artist"], "Desconocido")


class RelocateTests(unittest.TestCase):
    def setUp(self):
        base = tempfile.mkdtemp(dir=TMP)
        self.old = os.path.join(base, "antes", "tema.mp3").replace("\\", "/")
        self.moved = os.path.join(base, "despues", "tema.mp3")
        self.renamed = os.path.join(base, "despues", "otro.mp3")
        self.cfg = {"analysis": {self.old: {"bpm": 90, "key": "Am", "duration": 12.0}}, "playlists": [
            {"id": "1", "name": "Sábado", "tracks": [self.entry(self.old), self.entry("otra/cosa.mp3")]},
            {"id": "2", "name": "Domingo", "tracks": [self.entry(self.old)]},
            {"id": "3", "name": "Sin él", "tracks": [self.entry("otra/cosa.mp3")]}]}

    def entry(self, path):
        return {"path": path, "title": "Mío", "artist": "Ana", "album": "Disco", "genre": "Rap",
                "duration": 12.0, "bpm": "90", "key": "Am"}

    def tracks(self, i):
        return self.cfg["playlists"][i]["tracks"]

    def test_dice_en_que_listas_esta(self):
        self.assertEqual(tl.playlists_using(self.cfg, self.old), ["Sábado", "Domingo"])
        self.assertEqual(tl.playlists_using(self.cfg, "no/esta.mp3"), [])
        self.assertEqual(tl.playlists_using(self.cfg, ""), [])

    def test_con_el_mismo_nombre_conserva_datos_y_analisis(self):
        self.assertEqual(tl.relocate(self.cfg, self.old, self.moved, {}), 2)
        new = ds.to_stored_path(self.moved)
        for entry in (self.tracks(0)[0], self.tracks(1)[0]):
            self.assertEqual(entry, self.entry(new))
        self.assertEqual(self.tracks(0)[1], self.entry("otra/cosa.mp3"))
        self.assertEqual(self.tracks(2), [self.entry("otra/cosa.mp3")])
        self.assertEqual(self.cfg["analysis"][new], self.cfg["analysis"][self.old])    # no se pierde
        self.assertIsNot(self.cfg["analysis"][new], self.cfg["analysis"][self.old])

    def test_no_pisa_el_analisis_de_la_ruta_nueva(self):
        new = ds.to_stored_path(self.moved)
        self.cfg["analysis"][new] = {"bpm": 140, "key": "Cm"}
        tl.relocate(self.cfg, self.old, self.moved, {})
        self.assertEqual(self.cfg["analysis"][new], {"bpm": 140, "key": "Cm"})

    def test_solo_cambian_las_mayusculas_del_nombre(self):
        self.assertTrue(tl.same_file_name(self.old, self.moved.replace("tema.mp3", "TEMA.MP3")))
        self.assertTrue(tl.same_file_name("C:\\a\\tema.mp3", "D:/b/tema.mp3"))
        self.assertFalse(tl.same_file_name(self.old, self.renamed))

    def test_con_otro_nombre_manda_el_archivo_elegido(self):
        info = {"title": "Otro", "artist": "Desconocido", "album": "", "genre": "", "duration": 7.0,
                "bpm": "", "key": ""}
        self.assertEqual(tl.relocate(self.cfg, self.old, self.renamed, info), 2)
        self.assertEqual(self.tracks(1)[0], {
            "path": ds.to_stored_path(self.renamed), "title": "Otro", "artist": "", "album": "",
            "genre": "", "duration": 7.0, "bpm": "", "key": ""})
        self.assertNotIn(ds.to_stored_path(self.renamed), self.cfg["analysis"])    # no se hereda
        self.assertIn(self.old, self.cfg["analysis"])

    def test_dentro_de_proyectos_se_guarda_relativa(self):
        tl.relocate(self.cfg, self.old, os.path.join(ds.MUSIC_DIR, "Album", "tema.mp3"), {})
        self.assertEqual(self.tracks(1)[0]["path"], "Album/tema.mp3")

    def test_la_misma_ruta_escrita_de_otra_forma_tambien_cambia(self):
        self.tracks(1)[0]["path"] = self.old.replace("/tema.mp3", "/./tema.mp3")
        self.assertEqual(tl.relocate(self.cfg, self.old, self.moved, {}), 2)

    def test_avisa_de_las_listas_donde_quedaria_repetido_sin_borrar_nada(self):
        self.tracks(1).append(self.entry(ds.to_stored_path(self.moved)))
        self.tracks(2).append(self.entry(ds.to_stored_path(self.moved)))    # no usa el antiguo
        self.assertEqual(tl.playlists_that_would_repeat(self.cfg, self.old, self.moved), ["Domingo"])
        self.assertEqual(tl.playlists_that_would_repeat(self.cfg, self.old, self.renamed), [])
        tl.relocate(self.cfg, self.old, self.moved, {})
        self.assertEqual(len(self.tracks(1)), 2)

    def test_elegir_la_misma_ruta_no_cuenta_como_repetido(self):
        self.assertEqual(tl.playlists_that_would_repeat(self.cfg, self.old, self.old), [])

    def test_una_ruta_que_nadie_usa_no_toca_nada(self):
        self.assertEqual(tl.relocate(self.cfg, "no/esta/tema.mp3", self.moved, {}), 0)
        self.assertEqual(list(self.cfg["analysis"]), [self.old])


class MissingTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(dir=TMP)
        self.here = self.file("sigue.mp3")
        self.gone = os.path.join(self.dir, "antes", "uno.mp3").replace(os.sep, "/")
        self.other = os.path.join(self.dir, "antes", "dos.mp3").replace(os.sep, "/")
        self.cfg = {"analysis": {self.gone: {"bpm": 90}}, "playlists": [
            self.playlist("1", "Sábado", self.gone, ds.to_stored_path(self.here), self.other, ""),
            self.playlist("2", "Domingo", self.gone)]}

    def file(self, *parts):
        path = os.path.join(self.dir, *parts)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as fh:
            fh.write(b"x")
        return path

    def playlist(self, pid, name, *paths):
        return {"id": pid, "name": name, "tracks": [{"path": p, "title": "t"} for p in paths]}

    def test_cada_original_que_falta_sale_una_vez(self):
        missing = tl.missing_originals(self.cfg)
        self.assertEqual([(m["stored"], m["playlists"]) for m in missing],
                         [(self.gone, ["Sábado", "Domingo"]), (self.other, ["Sábado"])])

    def test_las_rutas_repetidas_no_se_vuelven_a_mirar(self):
        self.cfg["playlists"] = [self.playlist(str(i), str(i), self.gone, self.other) for i in range(50)]
        calls = []
        real = ds.expected_path
        with mock.patch.object(ds, "expected_path", lambda p: calls.append(p) or real(p)):
            tl.missing_originals(self.cfg)
        self.assertEqual(len(calls), 4)                 # dos rutas: la clave y si está

    def test_dice_donde_quedaria_repetido(self):
        new = self.file("despues", "uno.mp3")
        self.cfg["playlists"][1]["tracks"].append({"path": ds.to_stored_path(new)})
        original = tl.missing_originals(self.cfg)[0]
        self.assertEqual(tl.repeats_in(original, new), ["Domingo"])
        self.assertEqual(tl.repeats_in(original, self.here), ["Sábado"])
        self.assertEqual(tl.repeats_in(original, self.file("libre", "uno.mp3")), [])

    def test_varios_a_la_vez(self):
        one, two = self.file("despues", "uno.mp3"), self.file("despues", "dos.mp3")
        self.assertEqual(tl.relocate_many(self.cfg, [(self.gone, one), (self.other, two)]), 2)
        self.assertEqual([e["path"] for e in self.cfg["playlists"][0]["tracks"]],
                         [ds.to_stored_path(one), ds.to_stored_path(self.here), ds.to_stored_path(two), ""])
        self.assertEqual(self.cfg["playlists"][1]["tracks"][0]["path"], ds.to_stored_path(one))
        self.assertEqual(self.cfg["analysis"][ds.to_stored_path(one)], {"bpm": 90})
        self.assertEqual(tl.missing_originals(self.cfg), [])

    def test_otro_nombre_sin_poder_leer_el_archivo_no_se_admite(self):
        good, bad = self.file("despues", "uno.mp3"), self.file("despues", "otro.mp3")
        with self.assertRaises(ValueError):
            tl.relocate_many(self.cfg, [(self.gone, good), (self.other, bad)])
        self.assertEqual(self.cfg["playlists"][0]["tracks"][0]["path"], self.gone)   # no cambia ninguno

    def test_a_la_vez_con_otro_nombre_lee_solo_ese_archivo(self):
        good, renamed = self.file("despues", "uno.mp3"), self.file("despues", "otro.mp3")
        read = []

        def read_info(path):
            read.append(path)
            return {"title": "Leído", "artist": "", "album": "", "genre": "", "duration": 3.0,
                    "bpm": "", "key": ""}
        self.assertEqual(tl.relocate_many(self.cfg, [(self.gone, good), (self.other, renamed)], read_info), 2)
        tracks = self.cfg["playlists"][0]["tracks"]
        self.assertEqual((tracks[0]["title"], tracks[0]["path"]), ("t", ds.to_stored_path(good)))
        self.assertEqual((tracks[2]["title"], tracks[2]["path"]), ("Leído", ds.to_stored_path(renamed)))
        self.assertEqual(read, [renamed])

    def test_si_falla_al_leer_no_queda_nada_a_medias(self):
        good, renamed = self.file("despues", "uno.mp3"), self.file("despues", "otro.mp3")
        with self.assertRaises(OSError):
            tl.relocate_many(self.cfg, [(self.gone, good), (self.other, renamed)],
                             mock.Mock(side_effect=OSError("ilegible")))
        self.assertEqual(self.cfg["playlists"][0]["tracks"][0]["path"], self.gone)

    def test_lo_que_nadie_usa_no_cuenta(self):
        self.assertEqual(tl.relocate_many(self.cfg, [("no/esta/sigue.mp3", self.here)]), 0)
        self.assertEqual(tl.relocate_many(self.cfg, []), 0)


class ExportTests(unittest.TestCase):
    TRACKS = [track("uno.mp3", title="Uno", artist="Ana", album="Disco", duration=61),
              track("dos.mp3", title="Dos"),
              track("tres.mp3", title="Tres", artist="Desconocido", album="Desconocido"),
              track("cuatro.mp3", title="")]

    def dest(self, name):
        return os.path.join(tempfile.mkdtemp(dir=TMP), name)

    def test_m3u8_sin_artista_pone_solo_el_titulo(self):
        path = self.dest("lista.m3u8")
        tl.export_m3u8(self.TRACKS, path)
        with open(path, encoding="utf-8") as fh:
            labels = [line.split(",", 1)[1] for line in fh.read().splitlines() if line.startswith("#EXTINF")]
        self.assertEqual(labels, ["Ana - Uno", "Dos", "Tres", "cuatro"])

    def test_csv_deja_vacio_lo_que_no_se_conoce(self):
        path = self.dest("lista.csv")
        tl.export_csv(self.TRACKS, path)
        with open(path, encoding="utf-8-sig", newline="") as fh:
            rows = list(csv.DictReader(fh))
        self.assertEqual([(r["Artista"], r["Álbum"]) for r in rows],
                         [("Ana", "Disco"), ("", ""), ("", ""), ("", "")])


class MoveToTests(unittest.TestCase):
    """Reordenar arrastrando (tarea 18): el tema va a la posición de la fila donde se suelta."""

    def order(self, index, target, n=4):
        playlist = {"id": "pl", "name": "Set", "tracks": [{"path": c} for c in "abcd"[:n]]}
        moved = tl.move_entry_to(playlist, index, target)
        return moved, "".join(e["path"] for e in playlist["tracks"])

    def test_al_principio(self):
        self.assertEqual(self.order(2, 0), (True, "cabd"))
        self.assertEqual(self.order(3, 0), (True, "dabc"))

    def test_al_final(self):
        self.assertEqual(self.order(0, 3), (True, "bcda"))
        self.assertEqual(self.order(1, 3), (True, "acdb"))

    def test_entre_dos(self):
        self.assertEqual(self.order(0, 2), (True, "bcad"))
        self.assertEqual(self.order(3, 1), (True, "adbc"))

    def test_vecinos_como_las_flechas(self):
        self.assertEqual(self.order(1, 2), (True, "acbd"))
        self.assertEqual(self.order(2, 1), (True, "acbd"))

    def test_mismo_sitio_no_cambia(self):
        for i in range(4):
            self.assertEqual(self.order(i, i), (False, "abcd"))

    def test_fuera_de_rango_no_cambia(self):
        for index, target in ((-1, 0), (0, -1), (4, 0), (0, 4), (9, 9)):
            self.assertEqual(self.order(index, target), (False, "abcd"))

    def test_lista_de_uno_o_vacia(self):
        self.assertEqual(self.order(0, 0, n=1), (False, "a"))
        self.assertEqual(self.order(0, 0, n=0), (False, ""))


def copy_label(name):
    return lambda n: i18n.t("tracklist.copy_name", n=n, name=name)


class DuplicateTests(unittest.TestCase):
    """Tarea 19: la copia es independiente y su nombre no se confunde con el original."""

    def setUp(self):
        self.cfg = {"playlists": [
            {"id": "pl_a", "name": "Set sábado", "tracks": [
                {"path": "a.mp3", "title": "A", "track_id": "t1", "loaded_path": "a.mp3"},
                {"path": "b.mp3", "title": "B", "track_id": "t2", "loaded_path": "b.mp3"}]},
            {"id": "pl_b", "name": "Calentamiento", "tracks": []}]}
        self.original = self.cfg["playlists"][0]

    def name_for(self, name, taken):
        return tl.copy_name(name, taken, copy_label(name))

    def test_el_primer_nombre_es_copia(self):
        self.assertEqual(self.name_for("Set sábado", ["Set sábado", "Calentamiento"]), "Set sábado (copia)")

    def test_si_ya_hay_copia_numera(self):
        taken = ["Set sábado", "Set sábado (copia)", "Set sábado (copia 2)"]
        self.assertEqual(self.name_for("Set sábado", taken), "Set sábado (copia 3)")

    def test_un_hueco_en_la_numeracion_se_reutiliza(self):
        taken = ["Set sábado", "Set sábado (copia)", "Set sábado (copia 3)"]
        self.assertEqual(self.name_for("Set sábado", taken), "Set sábado (copia 2)")

    def test_mayusculas_y_espacios_cuentan_como_el_mismo_nombre(self):
        taken = ["Set sábado", "  SET SÁBADO (COPIA) "]
        self.assertEqual(self.name_for("Set sábado", taken), "Set sábado (copia 2)")

    def test_un_nombre_parecido_no_ocupa_el_sitio(self):
        taken = ["Set sábado", "Set sábado copia", "Set sábado (copia) bis"]
        self.assertEqual(self.name_for("Set sábado", taken), "Set sábado (copia)")

    def test_la_copia_de_una_copia(self):
        taken = ["Set", "Set (copia)"]
        self.assertEqual(self.name_for("Set (copia)", taken), "Set (copia) (copia)")

    def test_la_copia_queda_detras_con_otro_id_y_los_mismos_temas(self):
        clone = tl.duplicate_playlist(self.cfg, self.original, "Set sábado (copia)")
        self.assertEqual([p["id"] for p in self.cfg["playlists"]], ["pl_a", clone["id"], "pl_b"])
        self.assertNotEqual(clone["id"], "pl_a")
        self.assertEqual(clone["name"], "Set sábado (copia)")
        self.assertEqual(clone["tracks"], self.original["tracks"])

    def test_cambiar_la_copia_no_toca_la_original(self):
        clone = tl.duplicate_playlist(self.cfg, self.original, "Copia")
        tl.move_entry_to(clone, 0, 1)
        tl.remove_entry(clone, 0)
        clone["tracks"][0]["title"] = "Otro"
        self.assertEqual([e["title"] for e in self.original["tracks"]], ["A", "B"])

    def test_cambiar_la_original_no_toca_la_copia(self):
        clone = tl.duplicate_playlist(self.cfg, self.original, "Copia")
        tl.add_tracks(self.original, [track("c.mp3", title="C")])
        self.original["tracks"][0]["path"] = "otra.mp3"
        self.original["name"] = "Renombrada"
        self.assertEqual([e["path"] for e in clone["tracks"]], ["a.mp3", "b.mp3"])
        self.assertEqual(clone["name"], "Copia")

    def test_nombre_vacio_se_queda_con_el_de_la_original(self):
        self.assertEqual(tl.duplicate_playlist(self.cfg, self.original, "   ")["name"], "Set sábado")

    def test_la_ultima_y_una_vacia_tambien(self):
        empty = self.cfg["playlists"][1]
        clone = tl.duplicate_playlist(self.cfg, empty, "Calentamiento (copia)")
        self.assertEqual(self.cfg["playlists"][-1], clone)
        self.assertEqual(clone["tracks"], [])


class DuplicateCatalogTests(unittest.TestCase):
    """La copia se guarda y se relee del catálogo con las mismas fichas (catálogo temporal)."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(dir=TMP)
        patcher = mock.patch.object(ds, "BASE_DIR", self.dir)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(catalog.close_all)
        catalog.close_all()
        self.music = os.path.join(self.dir, "musica")
        os.makedirs(self.music)
        folder_id = catalog.add_folder(self.music)["id"]
        recs = [{"path": os.path.join(self.music, f"{n}.mp3"), "size": 1, "mtime_ns": 1, "fingerprint": n,
                 "fp_version": 1, "title": n, "artist": "", "album": "", "genre": "", "bpm": None,
                 "musical_key": "", "duration": 60.0} for n in ("uno", "dos")]
        catalog.save_scanned(folder_id, new=recs)

    def test_se_guarda_y_se_relee_independiente_y_con_sus_fichas(self):
        lists = {"playlists": []}
        playlist = tl.create_playlist(lists, "Set")
        tl.add_tracks(playlist, [track(os.path.join(self.music, f"{n}.mp3"), title=n) for n in ("uno", "dos")])
        tl.catalog_save(lists)
        lists = tl.catalog_load()
        [original] = lists["playlists"]
        ids = [e["track_id"] for e in original["tracks"]]
        self.assertTrue(all(ids))

        clone = tl.duplicate_playlist(lists, original, "Set (copia)")
        tl.remove_entry(clone, 0)
        tl.catalog_save(lists)
        again = tl.catalog_load()["playlists"]
        self.assertEqual([p["name"] for p in again], ["Set", "Set (copia)"])
        self.assertEqual([p["id"] for p in again], [original["id"], clone["id"]])
        self.assertEqual([e["track_id"] for e in again[0]["tracks"]], ids)
        self.assertEqual([e["track_id"] for e in again[1]["tracks"]], ids[1:])


if __name__ == "__main__":
    unittest.main(verbosity=2)
