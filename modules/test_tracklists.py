"""Pruebas de las tracklists: datos de cada entrada y exportaciones. Todo con datos inventados."""
import csv
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp()
os.environ["FLET_APP_STORAGE_DATA"] = os.path.join(TMP, "store")

from modules import data_store as ds  # noqa: E402
ds.BUNDLED_FILE = ds.DATA_FILE  # sin siembra: las pruebas no leen el artist_os_data.json real
from modules import tracklists as tl  # noqa: E402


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


if __name__ == "__main__":
    unittest.main(verbosity=2)
