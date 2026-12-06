"""
Pruebas de «Escribir en los archivos» (tarea 14 de LaSelecta): `modules/tag_writer.py` y la ficha y la vista previa
de `modules/library_sheet.py`, con Flet simulado.

    python -m unittest -v modules.test_tag_writer

Lo que se comprueba: nada escribe en los archivos sin pedirlo (ni editar la ficha, ni la vista previa); cada formato
admitido se escribe y se lee de vuelta; los no admitidos se avisan; un fallo en un archivo no para los demás y se
informa; un reescaneo no pisa lo editado.

Todo en carpetas temporales con archivos fabricados aquí (los de `test_fingerprint`): nunca música real ni el
`artist_os_data.json` real. Las pruebas que escriben etiquetas necesitan mutagen y se saltan si no está: en el CI
corren en «Instalación desde cero», que instala el lockfile.
"""
import hashlib
import os
import pathlib
import struct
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
from modules import library_scan  # noqa: E402
from modules import library_sheet  # noqa: E402
from modules import tag_writer as tw  # noqa: E402
from modules import test_fingerprint as samples  # noqa: E402

needs_mutagen = unittest.skipUnless(tw.HAVE_MUTAGEN, "mutagen no está instalado")


def vorbis_ogg(seed):
    """Un OGG Vorbis que mutagen acepta: cabecera de identificación y de comentarios bien formadas."""
    ident = b"\x01vorbis" + struct.pack("<IBIiiiBB", 0, 2, 44100, 0, 128000, 0, 0xb8, 1)
    vendor = b"prueba"
    comment = (b"\x03vorbis" + struct.pack("<I", len(vendor)) + vendor + struct.pack("<I", 1)
               + struct.pack("<I", 9) + b"TITLE=uno" + b"\x01")
    packets = [ident, comment, b"\x05vorbis" + b"\0" * 30] + samples.vorbis_packets(seed)[3:]
    data = bytearray(samples.ogg(packets, per_page=1))
    data[5] = 2                                                 # primera página del flujo
    return bytes(data)


def digest(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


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


def walk(control):
    yield control
    content = getattr(control, "content", None)
    for child in list(getattr(control, "controls", None) or []) + ([content] if content is not None else []):
        if isinstance(child, fake_flet.Ctl):
            yield from walk(child)


def texts(control):
    return [c.value for c in walk(control) if isinstance(getattr(c, "value", None), str)]


class Case(unittest.TestCase):
    def setUp(self):
        self.data = tempfile.mkdtemp(dir=TMP)
        patcher = mock.patch.object(ds, "BASE_DIR", self.data)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(catalog.close_all)
        catalog.close_all()
        self.music = tempfile.mkdtemp(dir=TMP)              # «la música del usuario»: copias fabricadas aquí
        self.folder_id = catalog.add_folder(self.music)["id"]

    def put(self, name, data):
        path = os.path.join(self.music, name)
        with open(path, "wb") as f:
            f.write(data)
        return path

    def put_formats(self):
        return {
            "mp3": self.put("uno.mp3", samples.mp3_frames(1)),
            "flac": self.put("dos.flac", samples.flac(samples.noise(2), "dos")),
            "m4a": self.put("tres.m4a", samples.m4a(samples.noise(3), "tres")),
            "ogg": self.put("cuatro.ogg", vorbis_ogg(4)),
            "wav": self.put("cinco.wav", samples.wav(samples.noise(5), "cinco")),
        }

    def scan(self):
        summary = library_scan.scan()
        self.assertFalse(summary["cancelled"])
        return {os.path.basename(t["path"]): t for t in catalog.tracks()}

    def edit_all(self, tracks, **changes):
        for t in tracks.values():
            catalog.edit_track(t["id"], **changes)


# ------------------------------------------------------------------ tag_writer sin Flet

class FormatTests(unittest.TestCase):
    def test_format_of(self):
        self.assertEqual([tw.format_of(p) for p in ("a.MP3", "b.flac", "c.ogg", "d.opus", "e.m4a", "f.wav",
                                                   "g.aac", "h.webm", "sin_extension")],
                         ["id3", "vorbis", "vorbis", "vorbis", "mp4", None, None, None, None])

    def test_an_empty_field_never_clears_the_file(self):
        current = dict.fromkeys(tw.FIELDS, "algo")
        wanted = dict(current, title="", genre="Trap")
        self.assertEqual(tw._changes(current, wanted, "id3"), [("genre", "algo", "Trap")])

    def test_m4a_never_gets_the_key(self):
        current = dict.fromkeys(tw.FIELDS, "")
        wanted = dict(current, musical_key="Am", bpm="90")
        self.assertEqual(tw._changes(current, wanted, "mp4"), [("bpm", "", "90")])


class PreviewAndWriteTests(Case):
    @needs_mutagen
    def test_the_preview_reads_and_changes_nothing(self):
        paths = self.put_formats()
        tracks = self.scan()
        self.edit_all(tracks, genre="Trap", bpm=94, musical_key="Am")
        before = {p: (digest(p), os.stat(p).st_mtime_ns) for p in paths.values()}
        plans = tw.preview([t["id"] for t in tracks.values()])
        self.assertEqual({p: (digest(p), os.stat(p).st_mtime_ns) for p in paths.values()}, before)
        by_name = {os.path.basename(p["path"]): p for p in plans}
        self.assertEqual(by_name["cinco.wav"]["problem"], "unsupported")
        self.assertEqual(by_name["tres.m4a"]["skipped_fields"], ["musical_key"])
        # el MP3 no traía etiquetas: el título de la ficha (sacado del nombre) también se ofrece
        self.assertEqual({f for f, _old, _new in by_name["uno.mp3"]["changes"]},
                         {"title", "genre", "bpm", "musical_key"})
        self.assertEqual(tw.summary(plans), {"to_write": 4, "unchanged": 0, "unsupported": 1, "missing": 0,
                                             "unreadable": 0})

    @needs_mutagen
    def test_every_supported_format_is_written_and_read_back(self):
        paths = self.put_formats()
        tracks = self.scan()
        self.edit_all(tracks, title="Nuevo", artist="Ana", album="Debut", genre="Trap", bpm=94, musical_key="Am")
        wav_before = digest(paths["wav"])
        result = tw.write(tw.preview([t["id"] for t in tracks.values()]))
        self.assertEqual(result["failed"], [])
        self.assertEqual(sorted(result["written"]), sorted(paths[k] for k in ("mp3", "flac", "m4a", "ogg")))
        expected = {"title": "Nuevo", "artist": "Ana", "album": "Debut", "genre": "Trap", "bpm": "94",
                    "musical_key": "Am"}
        for kind in ("mp3", "flac", "ogg"):
            self.assertEqual(tw.read_file(paths[kind]), expected, kind)
        self.assertEqual(tw.read_file(paths["m4a"]), dict(expected, musical_key=""))
        self.assertEqual(digest(paths["wav"]), wav_before)                  # el WAV no se toca

    @needs_mutagen
    def test_writing_again_finds_nothing_to_change(self):
        self.put_formats()
        tracks = self.scan()
        self.edit_all(tracks, genre="Trap")
        ids = [t["id"] for t in tracks.values()]
        tw.write(tw.preview(ids))
        self.assertEqual(tw.summary(tw.preview(ids))["to_write"], 0)

    @needs_mutagen
    def test_one_failure_does_not_stop_the_others_and_is_reported(self):
        paths = self.put_formats()
        tracks = self.scan()
        self.edit_all(tracks, genre="Trap")
        plans = tw.preview([t["id"] for t in tracks.values()])
        real = tw._WRITERS["vorbis"]

        def broken_flac(path, values):
            if path.endswith(".flac"):
                raise PermissionError("el archivo está abierto en otro programa")
            return real(path, values)

        with mock.patch.dict(tw._WRITERS, {"vorbis": broken_flac}):
            result = tw.write(plans)
        self.assertEqual([(os.path.basename(p), e) for p, e in result["failed"]],
                         [("dos.flac", "el archivo está abierto en otro programa")])
        self.assertEqual(sorted(result["written"]), sorted(paths[k] for k in ("mp3", "m4a", "ogg")))
        self.assertEqual(tw.read_file(paths["ogg"])["genre"], "Trap")

    @needs_mutagen
    def test_a_file_changed_after_the_preview_is_written_from_what_it_has_now(self):
        paths = self.put_formats()
        tracks = self.scan()
        catalog.edit_track(tracks["uno.mp3"]["id"], genre="Trap")
        plans = tw.preview([tracks["uno.mp3"]["id"]])
        tw._write_id3(paths["mp3"], {"title": "uno", "genre": "Trap"})     # otro programa ya lo dejó igual
        result = tw.write(plans)
        self.assertEqual((result["written"], result["unchanged"]), ([], 1))

    @needs_mutagen
    def test_stopping_leaves_the_rest_untouched(self):
        paths = self.put_formats()
        tracks = self.scan()
        self.edit_all(tracks, genre="Trap")
        plans = tw.preview([t["id"] for t in tracks.values()])
        seen = []
        result = tw.write(plans, progress=lambda done, total, path: seen.append(path), cancel=lambda: bool(seen))
        self.assertTrue(result["cancelled"])
        self.assertEqual(len(result["written"]), 1)
        untouched = [p for p in paths.values() if p not in result["written"] and not p.endswith(".wav")]
        self.assertTrue(all(tw.read_file(p)["genre"] != "Trap" for p in untouched))

    def test_missing_files_are_reported_and_not_written(self):
        path = self.put("uno.mp3", samples.mp3_frames(1))
        tracks = self.scan()
        catalog.edit_track(tracks["uno.mp3"]["id"], genre="Trap")
        os.remove(path)
        [plan] = tw.preview([tracks["uno.mp3"]["id"]])
        self.assertEqual(plan["problem"], "missing" if tw.HAVE_MUTAGEN else "no_mutagen")
        self.assertEqual(tw.write([plan])["written"], [])

    @needs_mutagen
    def test_a_rescan_after_writing_keeps_the_edits(self):
        paths = self.put_formats()
        tracks = self.scan()
        catalog.edit_track(tracks["dos.flac"]["id"], title="Editado", genre="Trap")
        tw.write(tw.preview([tracks["dos.flac"]["id"]]))
        tw._write_vorbis(paths["flac"], {"title": "Lo cambió otro programa"})
        again = self.scan()
        self.assertEqual((again["dos.flac"]["title"], again["dos.flac"]["genre"]), ("Editado", "Trap"))

    @needs_mutagen
    def test_a_rescan_without_writing_keeps_the_edits_and_the_file_is_untouched(self):
        paths = self.put_formats()
        tracks = self.scan()
        before = digest(paths["mp3"])
        catalog.edit_track(tracks["uno.mp3"]["id"], title="Editado", bpm=120)
        again = self.scan()
        self.assertEqual((again["uno.mp3"]["title"], again["uno.mp3"]["bpm"]), ("Editado", 120))
        self.assertEqual(digest(paths["mp3"]), before)


# ------------------------------------------------------------------ la ficha y la vista previa en pantalla

class SheetTests(Case):
    def setUp(self):
        super().setUp()
        self.page, self.changes, self.snacks = FakePage(), 0, []
        p = mock.patch.object(library_sheet, "snack", side_effect=lambda page, msg: self.snacks.append(msg))
        p.start()
        self.addCleanup(p.stop)
        self.sheet = library_sheet.SheetDialogs(self.page, Theme(), on_changed=self.changed, run=lambda fn: fn())

    def changed(self):
        self.changes += 1

    def button(self, dlg, label):
        return next(b for b in dlg.actions if b.args and b.args[0].startswith(label))

    def inputs(self, dlg):
        return {c.label: c for c in dlg.content.controls if getattr(c, "label", None)}

    def test_parse_edit_only_keeps_what_changes_and_checks_title_and_bpm(self):
        rec = {"title": "uno", "artist": "", "album": None, "genre": "Trap", "bpm": 90, "musical_key": "Am"}
        same = {"title": "uno ", "artist": "", "album": "", "genre": "Trap", "bpm": "90", "musical_key": "Am"}
        self.assertEqual(library_sheet.parse_edit(rec, same), ({}, None))
        self.assertEqual(library_sheet.parse_edit(rec, dict(same, bpm="", genre="Drill")),
                         ({"genre": "Drill", "bpm": None}, None))
        self.assertEqual(library_sheet.parse_edit(rec, dict(same, title=" "))[1], "El título no puede quedar vacío.")
        for bad in ("noventa", "0", "1000", "-5", "90.5"):
            self.assertIn("BPM", library_sheet.parse_edit(rec, dict(same, bpm=bad))[1], bad)

    def test_saving_the_sheet_changes_the_catalog_and_not_the_file(self):
        path = self.put("uno.mp3", samples.mp3_frames(1))
        track = self.scan()["uno.mp3"]
        before = (digest(path), os.stat(path).st_mtime_ns)
        dlg = self.sheet.open({"id": track["id"], "tags": set()})
        fields = self.inputs(dlg)
        self.assertEqual(list(fields), ["Título", "Artista", "Álbum", "Género", "BPM", "Tonalidad"])
        fields["Género"].value, fields["BPM"].value = "Trap", "94"
        self.button(dlg, "Guardar").on_click(None)
        self.assertEqual(self.page.closed, [dlg])
        rec = catalog.get_track(track["id"])
        self.assertEqual((rec["genre"], rec["bpm"]), ("Trap", 94))
        self.assertTrue({"genre", "bpm"} <= set(rec["manual_fields"]))
        self.assertEqual(self.changes, 1)
        self.assertEqual((digest(path), os.stat(path).st_mtime_ns), before)    # el archivo no se toca

    def test_a_wrong_bpm_keeps_the_sheet_open_and_saves_nothing(self):
        self.put("uno.mp3", samples.mp3_frames(1))
        track = self.scan()["uno.mp3"]
        dlg = self.sheet.open({"id": track["id"]})
        self.inputs(dlg)["BPM"].value = "rápido"
        self.button(dlg, "Guardar").on_click(None)
        self.assertEqual(self.page.closed, [])
        self.assertIn("El BPM tiene que ser un número entre 1 y 999, o quedar vacío.", texts(dlg.content))
        self.assertEqual((catalog.get_track(track["id"])["bpm"], self.changes), (None, 0))

    def test_the_sheet_shows_type_tags_folder_and_whether_the_format_is_written(self):
        self.put("cinco.wav", samples.wav(samples.noise(5)))
        track = self.scan()["cinco.wav"]
        catalog.set_tracks_type([track["id"]], catalog.builtin_type_id("beat"))
        tag = catalog.add_tag("directo")
        tag_id = tag["id"] if isinstance(tag, dict) else tag
        dlg = self.sheet.open({"id": track["id"], "tags": {tag_id}})
        shown = " | ".join(texts(dlg.content))
        self.assertIn("Tipo: Beat", shown)
        self.assertIn("Etiquetas: directo", shown)
        self.assertIn(f"Carpeta: {os.path.normpath(self.music)}", shown)
        self.assertIn("este formato no se escribe", shown)

    def test_a_track_that_is_gone_only_warns(self):
        self.assertIsNone(self.sheet.open({"id": 12345}))
        self.assertEqual(self.snacks, ["Esa ficha ya no está en el catálogo."])

    @needs_mutagen
    def test_write_from_the_sheet_saves_first_then_shows_the_preview_and_writes_only_when_confirmed(self):
        path = self.put("uno.mp3", samples.mp3_frames(1))
        track = self.scan()["uno.mp3"]
        dlg = self.sheet.open({"id": track["id"]})
        self.inputs(dlg)["Género"].value = "Trap"
        before = digest(path)
        self.button(dlg, "Guardar y escribir").on_click(None)
        preview = self.page.opened[-1]
        self.assertIsNot(preview, dlg)
        shown = texts(preview.content)
        self.assertIn("Se cambiará 1 archivo.", shown)
        self.assertIn("Género: — → Trap", shown)
        self.assertEqual(digest(path), before)                             # todavía nada escrito
        self.button(preview, "Escribir 1 archivo").on_click(None)
        self.assertIn("Escrito 1 archivo.", texts(preview.content))
        self.assertEqual(tw.read_file(path)["genre"], "Trap")
        self.assertEqual([b.args[0] for b in preview.actions], ["Cerrar"])

    @needs_mutagen
    def test_cancelling_the_preview_writes_nothing(self):
        paths = self.put_formats()
        tracks = self.scan()
        self.edit_all(tracks, genre="Trap")
        before = {p: digest(p) for p in paths.values()}
        dlg = self.sheet.write_files(list(tracks.values()))
        shown = texts(dlg.content)
        self.assertIn("Se cambiarán 4 archivos.", shown)
        self.assertIn("1 archivo tiene un formato que no se escribe (WAV, AAC, WEBM…).", shown)
        self.assertIn("cinco.wav: formato que no se escribe", shown)
        self.button(dlg, "Cancelar").on_click(None)
        self.assertEqual(self.page.closed, [dlg])
        self.assertEqual({p: digest(p) for p in paths.values()}, before)

    @needs_mutagen
    def test_the_result_lists_what_failed(self):
        self.put_formats()
        tracks = self.scan()
        self.edit_all(tracks, genre="Trap")
        dlg = self.sheet.write_files(list(tracks.values()))
        with mock.patch.dict(tw._WRITERS, {"id3": mock.Mock(side_effect=PermissionError("bloqueado"))}):
            self.button(dlg, "Escribir 4 archivos").on_click(None)
        shown = texts(dlg.content)
        self.assertIn("Escritos 3 archivos.", shown)
        self.assertIn("1 archivo falló:", shown)
        self.assertIn("uno.mp3: bloqueado", shown)

    @needs_mutagen
    def test_nothing_to_write_offers_only_closing(self):
        self.put("uno.mp3", samples.mp3_frames(1))
        track = self.scan()["uno.mp3"]
        tw.write(tw.preview([track["id"]]))                                  # ya escrito: la ficha y el archivo coinciden
        dlg = self.sheet.write_files([track])
        self.assertIn("Se cambiarán 0 archivos.", texts(dlg.content))
        self.assertEqual([b.args[0] for b in dlg.actions], ["Cerrar"])

    def test_without_mutagen_the_preview_says_so(self):
        self.put("uno.mp3", samples.mp3_frames(1))
        track = self.scan()["uno.mp3"]
        with mock.patch.object(tw, "HAVE_MUTAGEN", False):
            dlg = self.sheet.write_files([track])
        self.assertIn("No se puede escribir: falta la biblioteca mutagen.", texts(dlg.content))
        self.assertEqual([b.args[0] for b in dlg.actions], ["Cerrar"])


# ------------------------------------------------------------------ origen y licencia en la ficha (tarea 16)

class LicenseSheetTests(Case):
    def setUp(self):
        super().setUp()
        self.page, self.snacks, self.launched, self.changes = FakePage(), [], [], 0
        self.page.launch_url = self.launched.append
        p = mock.patch.object(library_sheet, "snack", side_effect=lambda page, msg: self.snacks.append(msg))
        p.start()
        self.addCleanup(p.stop)
        self.picks = []
        self.sheet = library_sheet.SheetDialogs(self.page, Theme(), on_changed=self.changed, run=lambda fn: fn(),
                                                pick_file=self.picks.append)
        self.path = self.put("uno.mp3", samples.mp3_frames(1))
        self.track = self.scan()["uno.mp3"]

    def changed(self):
        self.changes += 1

    def license_inputs(self, dlg):
        return {c.label: c for c in walk(dlg.content) if getattr(c, "label", None)}

    def save(self, dlg):
        next(b for b in dlg.actions if b.args and b.args[0] == "Guardar").on_click(None)

    def lic(self):
        rec = catalog.get_track(self.track["id"])
        return {n: rec[n] for n in catalog.LICENSE_FIELDS}

    def test_parse_license_only_keeps_what_changes_and_checks_the_link(self):
        rec = dict.fromkeys(catalog.LICENSE_FIELDS, "")
        same = dict(rec, license_type=library_sheet.NO_LICENSE)
        self.assertEqual(library_sheet.parse_license(rec, same), ({}, None))
        self.assertEqual(library_sheet.parse_license(rec, dict(same, origin=" Prod. X ", license_type="lease")),
                         ({"origin": "Prod. X", "license_type": "lease"}, None))
        for bad in ("www.example.com", "ftp://example.com/x", "javascript:alert(1)"):
            self.assertIn("http", library_sheet.parse_license(rec, dict(same, license_url=bad))[1], bad)
        self.assertEqual(library_sheet.parse_license(dict(rec, license_type="exclusive"), same),
                         ({"license_type": ""}, None))

    def test_every_license_type_has_a_text(self):
        for key in ("",) + catalog.LICENSE_TYPES:
            self.assertNotEqual(library_sheet.license_label(key), key)

    def test_saving_the_sheet_keeps_origin_and_license_and_the_file_is_untouched(self):
        before = (digest(self.path), os.stat(self.path).st_mtime_ns)
        dlg = self.sheet.open({"id": self.track["id"]})
        f = self.license_inputs(dlg)
        self.assertEqual(f["Tipo de licencia"].value, library_sheet.NO_LICENSE)
        f["Origen"].value = "BeatStars – Prod. X"
        f["Tipo de licencia"].value = "lease"
        f["Notas"].value = "Hasta 10 000 streams"
        f["Justificante: archivo"].value = "C:/licencias/x.pdf"
        f["Justificante: enlace"].value = "https://example.com/pedido/1"
        self.save(dlg)
        self.assertEqual(self.page.closed, [dlg])
        self.assertEqual(self.lic(), {"origin": "BeatStars – Prod. X", "license_type": "lease",
                                      "license_notes": "Hasta 10 000 streams", "license_file": "C:/licencias/x.pdf",
                                      "license_url": "https://example.com/pedido/1"})
        self.assertEqual(self.changes, 1)
        self.assertEqual((digest(self.path), os.stat(self.path).st_mtime_ns), before)
        again = self.license_inputs(self.sheet.open({"id": self.track["id"]}))
        self.assertEqual((again["Origen"].value, again["Tipo de licencia"].value), ("BeatStars – Prod. X", "lease"))

    def test_a_wrong_link_keeps_the_sheet_open_and_saves_nothing(self):
        dlg = self.sheet.open({"id": self.track["id"]})
        f = self.license_inputs(dlg)
        f["Origen"].value, f["Título"].value = "Prod. X", "Otro título"
        f["Justificante: enlace"].value = "example.com"
        self.save(dlg)
        self.assertEqual(self.page.closed, [])
        self.assertIn("El enlace tiene que empezar por http:// o https://, o quedar vacío.", texts(dlg.content))
        self.assertEqual((self.lic()["origin"], catalog.get_track(self.track["id"])["title"], self.changes),
                         ("", "uno", 0))

    def test_choosing_the_file_fills_the_field(self):
        dlg = self.sheet.open({"id": self.track["id"]})
        choose = next(c for c in walk(dlg.content) if getattr(c, "tooltip", None) == "Elegir archivo…")
        choose.on_click(None)
        self.picks[0]("C:/licencias/elegido.pdf")
        self.assertEqual(self.license_inputs(dlg)["Justificante: archivo"].value, "C:/licencias/elegido.pdf")

    def test_without_a_picker_there_is_no_choose_button(self):
        sheet = library_sheet.SheetDialogs(self.page, Theme(), run=lambda fn: fn())
        dlg = sheet.open({"id": self.track["id"]})
        self.assertNotIn("Elegir archivo…", [getattr(c, "tooltip", None) for c in walk(dlg.content)])

    def test_opening_the_proof(self):
        proof = self.put("licencia.pdf", b"%PDF-1.4 inventado")
        self.assertTrue(self.sheet.open_license_file(proof))
        self.assertEqual(self.launched, [pathlib.Path(proof).resolve().as_uri()])
        self.assertFalse(self.sheet.open_license_file(os.path.join(self.music, "no-esta.pdf")))
        self.assertFalse(self.sheet.open_license_file(""))
        self.assertTrue(self.sheet.open_license_url(" https://example.com/pedido "))
        self.assertFalse(self.sheet.open_license_url("file:///C:/Windows/system32/calc.exe"))
        self.assertEqual(self.launched[1:], ["https://example.com/pedido"])
        self.assertEqual(len(self.snacks), 3)


if __name__ == "__main__":
    unittest.main()
