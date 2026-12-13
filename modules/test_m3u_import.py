"""Pruebas de importar M3U y M3U8 (tarea 20) y de la pantalla de revisión con Flet simulado.

Todo con archivos inventados en carpetas temporales: ni música real ni artist_os_data.json.
"""
import os
import shutil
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
fake_flet.install()

from modules import data_store as ds  # noqa: E402
ds.BUNDLED_FILE = ds.DATA_FILE  # sin siembra: las pruebas no leen el artist_os_data.json real
from modules import gig_lists  # noqa: E402
from modules import i18n  # noqa: E402
from modules import m3u_import as m3u  # noqa: E402
from modules import m3u_review  # noqa: E402
from modules import tracklists as tl  # noqa: E402

OTHER_SYSTEM = "/home/ana/Musica/{}" if os.name == "nt" else "C:\\Users\\Ana\\Music\\{}"


def track(path, title="Tema", artist="", duration=0.0):
    return {"path": path, "title": title, "artist": artist, "album": "", "genre": "",
            "duration": duration, "bpm": "", "key": ""}


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(dir=TMP)
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.music = os.path.join(self.dir, "musica")
        self.lists = os.path.join(self.dir, "listas")
        os.makedirs(self.lists)

    def audio(self, *parts):
        path = os.path.join(self.music, *parts)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(b"audio")
        return path

    def m3u(self, text, name="set.m3u8", encoding="utf-8"):
        path = os.path.join(self.lists, name)
        with open(path, "wb") as f:
            f.write(text.encode(encoding) if isinstance(text, str) else text)
        return path

    def rows(self, path, library=(), **kw):
        parsed = m3u.parse(m3u.read_file(path))
        return m3u.match(parsed, os.path.dirname(path), list(library), **kw)


class ReadTests(Base):
    TEXT = "#EXTM3U\n#EXTINF:200,Ñandú - Canción\nCanción.mp3\n"

    def check(self, data):
        parsed = m3u.parse(m3u.read_file(self.m3u(data)))
        self.assertEqual([i["location"] for i in parsed["items"]], ["Canción.mp3"])
        self.assertEqual(parsed["items"][0]["label"], "Ñandú - Canción")

    def test_utf8_sin_bom(self):
        self.check(self.TEXT.encode("utf-8"))

    def test_utf8_con_bom(self):
        self.check(b"\xef\xbb\xbf" + self.TEXT.encode("utf-8"))

    def test_utf16_con_bom(self):
        self.check(self.TEXT.encode("utf-16"))
        self.check(b"\xfe\xff" + self.TEXT.encode("utf-16-be"))

    def test_windows_1252(self):
        self.check(self.TEXT.encode("cp1252"))

    def test_bytes_que_ni_cp1252_define(self):
        text, encoding = m3u.decode(b"tema\x81.mp3")
        self.assertEqual(encoding, "latin-1")
        self.assertEqual(text, "tema\x81.mp3")

    def test_finales_de_linea_de_windows_y_mac(self):
        parsed = m3u.parse("#EXTM3U\r\na.mp3\r\nb.mp3\rc.mp3")
        self.assertEqual([i["location"] for i in parsed["items"]], ["a.mp3", "b.mp3", "c.mp3"])

    def test_no_se_puede_leer(self):
        with self.assertRaises(m3u.M3UError) as caught:
            m3u.read_file(os.path.join(self.lists, "no-existe.m3u"))
        self.assertEqual(caught.exception.reason, "unreadable")

    def test_demasiado_grande(self):
        path = self.m3u("x")
        old = m3u.MAX_BYTES
        m3u.MAX_BYTES = 0
        self.addCleanup(setattr, m3u, "MAX_BYTES", old)
        with self.assertRaises(m3u.M3UError) as caught:
            m3u.read_file(path)
        self.assertEqual(caught.exception.reason, "too_big")


class ParseTests(unittest.TestCase):
    def test_lineas_invalidas(self):
        parsed = m3u.parse("#EXTM3U\n\n# comentario\n#EXTGRP:grupo\nhttp://radio.example/stream.mp3\n"
                           "texto suelto\nportada.jpg\ntema.MP3\n  \nbad\x00.mp3\n")
        self.assertEqual([i["location"] for i in parsed["items"]], ["tema.MP3"])
        self.assertEqual(parsed["invalid"], 4)

    def test_extinf_solo_vale_para_la_entrada_siguiente(self):
        parsed = m3u.parse("#EXTINF:180,Ana - Uno\nuno.mp3\ndos.mp3\n#EXTINF:-1,Tres\ntres.mp3\n"
                           "#EXTINF:abc,Cuatro\ncuatro.mp3\n#EXTINF:90 tvg-id=\"x\",Cinco, con coma\ncinco.mp3")
        got = [(i["duration"], i["label"]) for i in parsed["items"]]
        self.assertEqual(got, [(180.0, "Ana - Uno"), (0.0, ""), (0.0, "Tres"), (0.0, "Cuatro"),
                               (90.0, "Cinco, con coma")])

    def test_extinf_de_una_linea_invalida_no_pasa_a_la_siguiente(self):
        parsed = m3u.parse("#EXTINF:10,Radio\nhttp://radio/x.mp3\ntema.mp3")
        self.assertEqual(parsed["items"][0]["label"], "")

    def test_nombre_de_playlist(self):
        self.assertEqual(m3u.parse("#PLAYLIST: Sábado \na.mp3")["name"], "Sábado")
        self.assertEqual(m3u.playlist_name({"name": ""}, "/x/Mi set.m3u"), "Mi set")

    def test_rutas_file(self):
        parsed = m3u.parse("file:///C:/M%C3%BAsica/a%20b.mp3\nfile:///home/ana/c.flac\n"
                           "file://localhost/home/ana/d.wav\nfile://servidor/compartida/e.mp3")
        self.assertEqual([i["location"] for i in parsed["items"]],
                         ["C:/Música/a b.mp3", "/home/ana/c.flac", "/home/ana/d.wav", "//servidor/compartida/e.mp3"])


class LocalPathTests(unittest.TestCase):
    def test_relativas_con_las_dos_barras(self):
        base = os.path.join(os.sep, "listas")
        expected = os.path.normpath(os.path.join(base, "..", "musica", "a.mp3"))
        for location in ("../musica/a.mp3", "..\\musica\\a.mp3", "./../musica//a.mp3"):
            self.assertEqual(m3u.local_path(location, base), expected)

    def test_de_otro_sistema(self):
        self.assertEqual(m3u.local_path("C:\\Music\\a.mp3", "/x", windows=False), "")
        self.assertEqual(m3u.local_path("\\\\servidor\\a.mp3", "/x", windows=False), "")
        self.assertEqual(m3u.local_path("/home/ana/a.mp3", "C:\\x", windows=True), "")

    def test_absolutas_de_este_sistema(self):
        self.assertEqual(m3u.local_path("/home/ana/a.mp3", "/x", windows=False),
                         os.path.normpath("/home/ana/a.mp3"))
        self.assertTrue(m3u.local_path("C:/Music/a.mp3", "C:\\x", windows=True))


class MatchTests(Base):
    def test_por_ruta_relativa_y_absoluta(self):
        a, b = self.audio("a.mp3"), self.audio("sub", "b.mp3")
        path = self.m3u(f"#EXTM3U\n../musica/a.mp3\n{b}\n")
        lib = [track(a, "A"), track(b, "B")]
        rows = self.rows(path, lib)
        self.assertEqual([r["status"] for r in rows], [m3u.BY_PATH, m3u.BY_PATH])
        self.assertIs(rows[0]["track"], lib[0])
        self.assertEqual(m3u.chosen_tracks(rows, {})[0], lib)

    def test_por_ruta_fuera_de_la_biblioteca_se_lee_el_archivo(self):
        a = self.audio("fuera.mp3")
        path = self.m3u(f"#EXTINF:61,Ana - Fuera\n{a}\n")
        read = self.rows(path, read_info=lambda p: track(p, "Leído"))
        self.assertEqual(read[0]["track"]["title"], "Leído")
        guessed = self.rows(path)[0]["track"]
        self.assertEqual((guessed["artist"], guessed["title"], guessed["duration"]), ("Ana", "Fuera", 61.0))

    def test_de_otro_sistema_se_propone_por_nombre_y_duracion(self):
        a = self.audio("Ana - Uno.mp3")
        path = self.m3u("#EXTINF:200,Ana - Uno\n" + OTHER_SYSTEM.format("Ana - Uno.mp3"))
        rows = self.rows(path, [track(a, "Uno", "Ana", 201.5)])
        self.assertEqual(rows[0]["status"], m3u.SURE)
        self.assertEqual(rows[0]["suggested"], a)

    def test_sin_duracion_no_se_marca(self):
        a = self.audio("uno.mp3")
        path = self.m3u(OTHER_SYSTEM.format("uno.mp3"))
        rows = self.rows(path, [track(a, "Uno", duration=200)])
        self.assertEqual((rows[0]["status"], rows[0]["suggested"]), (m3u.DOUBTFUL, ""))
        self.assertEqual(rows[0]["candidates"][0]["path"], a)

    def test_duracion_distinta_no_se_marca_y_va_detras(self):
        edit, full = self.audio("radio", "uno.mp3"), self.audio("album", "uno.mp3")
        path = self.m3u("#EXTINF:200,Uno\n" + OTHER_SYSTEM.format("uno.mp3"))
        rows = self.rows(path, [track(edit, "Uno", duration=150), track(full, "Uno", duration=199)])
        self.assertEqual(rows[0]["status"], m3u.DOUBTFUL)
        self.assertEqual([t["path"] for t in rows[0]["candidates"]], [full, edit])

    def test_solo_coincide_el_titulo(self):
        a = self.audio("x.mp3")
        path = self.m3u("#EXTINF:200,Otro - Uno\nperdido.mp3")
        rows = self.rows(path, [track(a, "Uno", "Ana", 200)])
        self.assertEqual(rows[0]["status"], m3u.DOUBTFUL)

    def test_por_artista_y_titulo_sin_mirar_tildes_ni_mayusculas(self):
        a = self.audio("x.mp3")
        path = self.m3u("#EXTINF:200,ANA - Canción\nperdido.mp3")
        rows = self.rows(path, [track(a, "cancion", "Ana", 200)])
        self.assertEqual(rows[0]["status"], m3u.SURE)

    def test_sin_coincidencias(self):
        self.audio("x.mp3")
        rows = self.rows(self.m3u("perdido.mp3"), [track(os.path.join(self.music, "x.mp3"), "X")])
        self.assertEqual((rows[0]["status"], rows[0]["candidates"]), (m3u.NONE, []))
        self.assertEqual(m3u.chosen_tracks(rows, {0: "loquesea"}), ([], 0))

    def test_como_mucho_cinco_candidatos(self):
        lib = [track(self.audio(f"c{i}", "uno.mp3"), "Uno") for i in range(8)]
        rows = self.rows(self.m3u("uno.mp3"), lib)
        self.assertEqual(len(rows[0]["candidates"]), m3u.MAX_CANDIDATES)

    def test_repetidos(self):
        a = self.audio("a.mp3")
        b = self.audio("b.mp3")
        path = self.m3u(f"../musica/a.mp3\n{a}\nperdido.mp3\nPERDIDO.mp3\n#EXTINF:5,B\notro/b.mp3\n"
                        f"#EXTINF:5,B\ntambien/b.mp3\n")
        lib = [track(a, "A"), track(b, "B", duration=5)]
        rows = self.rows(path, lib)
        self.assertEqual([r["status"] for r in rows],
                         [m3u.BY_PATH, m3u.REPEATED, m3u.NONE, m3u.REPEATED, m3u.DOUBTFUL, m3u.DOUBTFUL])
        tracks, repeated = m3u.chosen_tracks(rows, {4: b, 5: b})
        self.assertEqual(tracks, lib)
        self.assertEqual(repeated, 3)

    def test_un_candidato_que_ya_esta_por_su_ruta_no_se_marca(self):
        a = self.audio("a.mp3")
        path = self.m3u(f"{a}\n#EXTINF:9,A\nperdido/a.mp3\n")
        rows = self.rows(path, [track(a, "A", duration=9)])
        self.assertEqual([r["status"] for r in rows], [m3u.BY_PATH, m3u.DOUBTFUL])

    def test_lo_que_exporta_la_app(self):
        a, b = self.audio("Ana - Uno.mp3"), self.audio("sub", "dos.flac")
        lib = [track(a, "Uno", "Ana", 200.4), track(b, "Dos", duration=95)]
        exported = os.path.join(self.lists, "exportada.m3u8")
        tl.export_m3u8(lib, exported)
        self.assertEqual(m3u.chosen_tracks(self.rows(exported, lib), {})[0], lib)

    def test_lo_que_deja_gig_sync(self):
        dest = os.path.join(self.dir, "usb")
        a = self.audio("Ana - Uno.mp3")
        copy = os.path.join(dest, "Set", "Ana - Uno.mp3")
        os.makedirs(os.path.dirname(copy))
        shutil.copy(a, copy)
        gig_lists.write(dest, os.path.join(self.dir, "raiz"), "pl1", "Set", [track(copy, "Uno", "Ana", 200)])
        written = os.path.join(dest, gig_lists.LISTS_DIR, "Set.m3u8")
        rows = self.rows(written, [track(copy, "Uno", "Ana", 200)])
        self.assertEqual([r["status"] for r in rows], [m3u.BY_PATH])
        self.assertEqual(rows[0]["track"]["path"], copy)

    def test_lista_vacia(self):
        self.assertEqual(self.rows(self.m3u("#EXTM3U\n")), [])


# ----------------------------------------------------------------- pantalla (Flet simulado)
class Theme(dict):
    def __missing__(self, key):
        return key


class Page:
    width = 1000

    def __init__(self):
        self.open_dialogs = []

    def open(self, dialog):
        self.open_dialogs.append(dialog)

    def close(self, dialog):
        self.open_dialogs.remove(dialog)


def texts(control):
    found = [control.value] if isinstance(getattr(control, "value", None), str) else []
    for attr in ("content", "title"):
        child = getattr(control, attr, None)
        if child is not None and not isinstance(child, str):
            found += texts(child)
    for child in list(getattr(control, "controls", None) or []) + list(getattr(control, "actions", None) or []):
        found += texts(child)
    return found


def find(control, cls_name):
    out = [control] if type(control).__name__ == cls_name else []
    content = getattr(control, "content", None)
    for child in list(getattr(control, "controls", None) or []) + ([content] if content is not None else []):
        out += find(child, cls_name)
    return out


class ReviewTests(Base):
    def setUp(self):
        super().setUp()
        self.page = Page()
        self.imported = []
        self.review = m3u_review.ImportReview(
            self.page, Theme(), on_import=lambda name, tracks: self.imported.append((name, tracks)))

    def open(self, text, library, taken=()):
        path = self.m3u(text, name="Mi set.m3u")
        self.review.open(path, library, taken=list(taken))
        return self.page.open_dialogs[-1] if self.page.open_dialogs else None

    def test_marca_lo_seguro_y_deja_elegir_lo_dudoso(self):
        a, b, c = self.audio("a.mp3"), self.audio("b.mp3"), self.audio("otra", "b.mp3")
        lib = [track(a, "A"), track(b, "B", duration=50), track(c, "B", duration=80)]
        dialog = self.open(f"{a}\n#EXTINF:60,B\nperdido/b.mp3\nnada.mp3\nhttp://x/y.mp3\n", lib, taken=["Mi set"])
        shown = " ".join(texts(dialog))
        self.assertIn(i18n.t("m3u.count_path", n=1), shown)
        self.assertIn(i18n.t("m3u.count_doubtful", n=1), shown)
        self.assertIn(i18n.t("m3u.count_none", n=1), shown)
        self.assertIn(i18n.t("m3u.count_invalid", n=1), shown)
        self.assertEqual(self.review.name_in.value, i18n.t("m3u.name", n=2, name="Mi set"))
        self.assertEqual(self.review.apply_btn.text, i18n.t("m3u.apply", n=1))
        group = find(dialog.content, "RadioGroup")[0]
        group.value = c
        group.on_change(type("E", (), {"control": group})())
        self.assertEqual(self.review.apply_btn.text, i18n.t("m3u.apply", n=2))
        self.review.apply()
        self.assertEqual(self.imported, [("Mi set (2)", [lib[0], lib[2]])])
        self.assertNotIn(dialog, self.page.open_dialogs)

    def test_nada_que_importar(self):
        dialog = self.open("perdido.mp3\n", [])
        self.assertTrue(self.review.apply_btn.disabled)
        self.review.apply()
        self.assertEqual(self.imported, [])
        self.assertIn(dialog, self.page.open_dialogs)

    def test_nombre_vacio_no_se_acepta(self):
        a = self.audio("a.mp3")
        self.open(f"{a}\n", [track(a, "A")])
        self.review.name_in.value = "   "
        self.review.apply()
        self.assertEqual(self.imported, [])
        self.assertEqual(self.review.name_in.error_text, i18n.t("tracklist.name_required"))

    def test_lista_sin_entradas_o_ilegible(self):
        with mock.patch.object(m3u_review, "snack") as shown:
            self.open("#EXTM3U\nhttp://x/y.mp3\n", [])
            self.review.open(os.path.join(self.lists, "no.m3u"), [], taken=[])
        self.assertEqual(self.page.open_dialogs, [])
        self.assertEqual([c.args[1] for c in shown.call_args_list],
                         [i18n.t("m3u.error_empty"), i18n.t("m3u.error_unreadable")])


if __name__ == "__main__":
    unittest.main()
