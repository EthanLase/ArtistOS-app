"""Pruebas de «Buscar archivo» con Flet simulado. Archivos inventados en carpetas temporales."""
import os
import shutil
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
fake_flet.install()

from modules import data_store as ds  # noqa: E402
ds.BUNDLED_FILE = ds.DATA_FILE  # sin siembra: las pruebas no leen el artist_os_data.json real
from modules import relocate  # noqa: E402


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
    content = getattr(control, "content", None)
    for child in list(getattr(control, "controls", None) or []) + ([content] if content is not None else []):
        found += texts(child)
    return found


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(dir=TMP)
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.addCleanup(shutil.rmtree, ds.MUSIC_DIR, True)
        self.library = os.path.join(self.dir, "biblioteca")
        os.makedirs(self.library)

    def write(self, folder, *parts):
        path = os.path.join(folder, *parts)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(b"audio")
        return path


class FindSameNameTests(Base):
    def test_busca_en_todas_las_carpetas_sin_mirar_mayusculas(self):
        a = self.write(self.library, "a", "Tema.mp3")
        b = self.write(ds.MUSIC_DIR, "Album", "tema.MP3")
        self.write(self.library, "tema.wav")
        self.write(self.library, "otro tema.mp3")
        self.assertEqual(relocate.find_same_name("tema.mp3", [ds.MUSIC_DIR, self.library]), [b, a])

    def test_carpetas_solapadas_no_repiten(self):
        path = self.write(self.library, "sub", "tema.mp3")
        folders = [self.library, os.path.join(self.library, "sub"), self.library]
        self.assertEqual(relocate.find_same_name("tema.mp3", folders), [path])

    def test_carpetas_que_no_existen_o_vacias(self):
        self.assertEqual(relocate.find_same_name("tema.mp3", ["", os.path.join(self.dir, "no")]), [])
        self.write(self.library, "tema.mp3")
        self.assertEqual(relocate.find_same_name("", [self.library]), [])

    def test_respeta_el_limite_y_se_puede_parar(self):
        for i in range(5):
            self.write(self.library, str(i), "tema.mp3")
        self.assertEqual(len(relocate.find_same_name("tema.mp3", [self.library], limit=3)), 3)
        self.assertEqual(relocate.find_same_name("tema.mp3", [self.library], cancelled=lambda: True), [])

    def test_una_carpeta_con_ese_nombre_no_es_un_archivo(self):
        os.makedirs(os.path.join(self.library, "tema.mp3"))
        self.assertEqual(relocate.find_same_name("tema.mp3", [self.library]), [])


class FindByNamesTests(Base):
    def test_un_solo_recorrido_para_todos_los_nombres(self):
        a = self.write(self.library, "x", "uno.mp3")
        b = self.write(self.library, "y", "DOS.mp3")
        walks = []
        real = os.walk

        def counting(folder):
            walks.append(folder)
            return real(folder)
        with mock.patch.object(relocate.os, "walk", counting):
            found = relocate.find_by_names(["Uno.mp3", "dos.mp3", "tres.mp3"], [self.library])
        self.assertEqual(found, {"uno.mp3": [a], "dos.mp3": [b], "tres.mp3": []})
        self.assertEqual(len(walks), 1)

    def test_una_carpeta_dentro_de_otra_no_se_recorre_dos_veces(self):
        path = self.write(self.library, "sub", "mas", "uno.mp3")
        listed = []
        real = os.walk

        def spying(folder):
            for root, dirs, files in real(folder):
                listed.append(root)
                yield root, dirs, files
        with mock.patch.object(relocate.os, "walk", spying):
            found = relocate.find_by_names(["uno.mp3"], [self.library, os.path.join(self.library, "sub")])
        self.assertEqual(found, {"uno.mp3": [path]})
        # La carpeta repetida se abre, ve que ya está recorrida y no baja más.
        self.assertEqual(listed.count(os.path.join(self.library, "sub", "mas")), 1)

    def test_el_limite_es_por_nombre(self):
        for i in range(4):
            self.write(self.library, str(i), "uno.mp3")
        self.write(self.library, "9", "dos.mp3")
        found = relocate.find_by_names(["uno.mp3", "dos.mp3"], [self.library], limit=2)
        self.assertEqual((len(found["uno.mp3"]), len(found["dos.mp3"])), (2, 1))

    def test_sin_nombres_no_recorre_nada(self):
        with mock.patch.object(relocate.os, "walk", side_effect=AssertionError("no debe recorrer")):
            self.assertEqual(relocate.find_by_names(["", None], [self.library]), {})


class DialogTests(Base):
    def setUp(self):
        super().setUp()
        self.set_up_relocator()

    def set_up_relocator(self):
        ds._cache = None
        if os.path.exists(ds.DATA_FILE):
            os.remove(ds.DATA_FILE)
        self.old = os.path.join(self.dir, "antes", "tema.mp3").replace("\\", "/")
        self.entry = {"path": self.old, "title": "Título mío", "artist": "Ana", "album": "", "genre": "",
                      "duration": 10.0, "bpm": "90", "key": "Am"}
        self.cfg = {"analysis": {self.old: {"bpm": 90, "key": "Am"}},
                    "playlists": [{"id": "1", "name": "Sábado", "tracks": [self.entry]}]}
        self.snacks, self.jobs, self.done, self.picks, self.read = [], [], [], [], []
        self.folder_picks = []
        self.saved = 0
        self.run_now = True

        def save():
            self.saved += 1
        patches = [mock.patch.object(relocate, "snack", lambda page, msg: self.snacks.append(msg)),
                   mock.patch.object(relocate, "btn", lambda theme, text, icon, on_click, **kw:
                                     fake_flet.Ctl(text=text, on_click=on_click, **kw)),
                   mock.patch.object(relocate, "_spawn",
                                     lambda fn: fn() if self.run_now else self.jobs.append(fn)),
                   mock.patch.object(ds, "save_data", save)]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.page = Page()

        def read_info(path):
            self.read.append(path)
            return {"title": "Leído", "artist": "", "album": "", "genre": "", "duration": 1.0,
                    "bpm": "", "key": ""}
        self.relocator = relocate.Relocator(
            self.page, Theme(), self.cfg, folders=lambda: [ds.MUSIC_DIR, self.library],
            extensions=(".mp3", ".flac"), read_info=read_info, pick_file=self.picks.append,
            pick_folder=lambda: self.folder_picks.append(True), on_done=self.done.append)

    # ---- ayudas
    def dialog(self):
        self.assertEqual(len(self.page.open_dialogs), 1)
        return self.page.open_dialogs[0]

    def body(self):
        return "\n".join(texts(self.dialog().content))

    def press(self, label):
        next(a for a in self.dialog().actions if a.text == label).on_click(None)

    def candidates(self):
        return self.dialog().content.controls[3].controls

    # ---- paso 1
    def test_ensena_los_del_mismo_nombre_y_no_elige_ninguno(self):
        first = self.write(self.library, "a", "tema.mp3")
        second = self.write(self.library, "b", "tema.mp3")
        self.relocator.start(self.old)
        self.assertEqual([c.content.value for c in self.candidates()], [first, second])
        self.assertIn("2 archivos con el mismo nombre", self.body())
        self.assertIn(ds.expected_path(self.old), self.body())
        self.assertEqual((self.entry["path"], self.saved, self.done), (self.old, 0, []))

    def test_uno_solo_tampoco_se_elige_solo(self):
        self.write(self.library, "tema.mp3")
        self.relocator.start(self.old)
        self.assertIn("1 archivo con el mismo nombre", self.body())
        self.assertEqual((self.entry["path"], self.saved), (self.old, 0))

    def test_sin_candidatos_se_puede_elegir_otro(self):
        self.relocator.start(self.old)
        self.assertIn("No hay ningún archivo con ese nombre", self.body())
        self.press("Elegir otro archivo…")
        self.assertEqual(self.picks, [""])                 # la carpeta antigua ya no existe
        self.assertEqual(len(self.page.open_dialogs), 1)   # si se cierra el selector, sigue aquí

    def test_el_selector_empieza_en_la_carpeta_antigua_si_existe(self):
        os.makedirs(os.path.dirname(self.old))
        self.relocator.start(self.old)
        self.press("Elegir otro archivo…")
        self.assertEqual(self.picks, [os.path.dirname(ds.expected_path(self.old))])

    def test_avisa_si_hay_demasiados(self):
        for i in range(4):
            self.write(self.library, str(i), "tema.mp3")
        with mock.patch.object(relocate, "MAX_CANDIDATES", 3):
            self.relocator.start(self.old)
        self.assertEqual(len(self.candidates()), 3)
        self.assertIn("Hay más de 3", self.body())

    def test_cancelar_para_la_busqueda_y_no_cambia_nada(self):
        self.write(self.library, "tema.mp3")
        self.run_now = False
        self.relocator.start(self.old)
        results = self.dialog().content.controls[3]
        self.press("Cancelar")
        self.jobs.pop()()
        self.assertEqual((self.page.open_dialogs, results.controls), ([], []))
        self.relocator.picked(self.write(self.library, "tema.mp3"))    # un selector que contesta tarde
        self.assertEqual((self.page.open_dialogs, self.entry["path"], self.saved), ([], self.old, 0))

    def test_si_ya_no_lo_usa_ninguna_lista_solo_refresca(self):
        self.relocator.start("otra/ruta.mp3")
        self.assertEqual((self.page.open_dialogs, self.done), ([], [[]]))

    # ---- paso 2
    def test_pulsar_un_candidato_pide_confirmacion_antes_de_guardar(self):
        new = self.write(self.library, "tema.mp3")
        self.relocator.start(self.old)
        self.candidates()[0].on_click(None)
        body = self.body()
        self.assertIn("Antes: " + ds.expected_path(self.old), body)
        self.assertIn("Ahora: " + new, body)
        self.assertIn("Se cambiará en: «Sábado»", body)
        self.assertIn("Tiene el mismo nombre", body)
        self.assertNotIn("Quedará repetido", body)
        self.assertEqual((self.entry["path"], self.saved), (self.old, 0))

        self.press("Usar este archivo")
        self.assertEqual(self.entry["path"], ds.to_stored_path(new))
        self.assertEqual(self.entry["title"], "Título mío")
        self.assertIn(ds.to_stored_path(new), self.cfg["analysis"])
        self.assertEqual((self.saved, self.done, self.read), (1, [[new]], []))
        self.assertEqual(self.snacks, ["Ruta cambiada en 1 tracklist."])
        self.assertEqual(self.page.open_dialogs, [])

    def test_cancelar_en_la_confirmacion_no_cambia_nada(self):
        new = self.write(self.library, "tema.mp3")
        self.relocator.start(self.old)
        self.relocator.picked(new)
        self.press("Cancelar")
        self.assertEqual((self.page.open_dialogs, self.entry["path"], self.saved, self.done),
                         ([], self.old, 0, []))

    def test_con_otro_nombre_lo_dice_y_lee_el_archivo(self):
        new = self.write(self.library, "version nueva.flac")
        self.relocator.start(self.old)
        self.relocator.picked(new)
        self.assertIn("Tiene otro nombre", self.body())
        self.press("Usar este archivo")
        self.assertEqual((self.entry["title"], self.entry["bpm"], self.entry["key"]), ("Leído", "", ""))
        self.assertEqual(self.read, [new])

    def test_cuenta_las_listas_y_avisa_si_quedara_repetido(self):
        new = self.write(self.library, "tema.mp3")
        self.cfg["playlists"].append({"id": "2", "name": "Domingo", "tracks": [
            dict(self.entry), {"path": ds.to_stored_path(new), "title": "ya"}]})
        self.relocator.start(self.old)
        self.relocator.picked(new)
        self.assertIn("Se cambiará en: «Sábado», «Domingo»", self.body())
        self.assertIn("ya está en: «Domingo». Quedará repetido", self.body())
        self.press("Usar este archivo")
        self.assertEqual(len(self.cfg["playlists"][1]["tracks"]), 2)
        self.assertEqual(self.snacks, ["Ruta cambiada en 2 tracklists."])

    def test_un_archivo_que_no_es_audio_no_se_acepta(self):
        self.relocator.start(self.old)
        self.relocator.picked(self.write(self.library, "notas.txt"))
        self.assertIn("no es de un formato de audio", self.snacks[0])
        self.assertIn("No hay ningún archivo", self.body())        # sigue en el primer paso

    def test_si_el_archivo_desaparece_antes_de_confirmar(self):
        new = self.write(self.library, "tema.mp3")
        self.relocator.start(self.old)
        self.relocator.picked(new)
        os.remove(new)
        self.press("Usar este archivo")
        self.assertIn("ya no está disponible", self.snacks[0])
        self.assertEqual((self.entry["path"], self.saved, self.page.open_dialogs), (self.old, 0, []))

    def test_doble_clic_en_confirmar(self):
        new = self.write(self.library, "tema.mp3")
        self.relocator.start(self.old)
        self.relocator.picked(new)
        use = next(a for a in self.dialog().actions if a.text == "Usar este archivo")
        use.on_click(None)
        use.on_click(None)
        self.assertEqual((self.saved, len(self.done), len(self.snacks)), (1, 1, 1))

    def test_no_toca_ningun_archivo(self):
        new = self.write(self.library, "tema.mp3")

        def snapshot():
            out = {}
            for root, _dirs, files in os.walk(self.library):
                for name in files:
                    path = os.path.join(root, name)
                    with open(path, "rb") as f:
                        out[path] = (f.read(), os.stat(path).st_mtime_ns)
            return out
        before = snapshot()
        self.relocator.start(self.old)
        self.relocator.picked(new)
        self.press("Usar este archivo")
        self.assertEqual(snapshot(), before)


class BatchTests(Base):
    """«Buscar todos»: una búsqueda, una pantalla de revisión y un solo «Aplicar»."""

    set_up_relocator = DialogTests.set_up_relocator
    dialog = DialogTests.dialog

    def setUp(self):
        super().setUp()
        self.set_up_relocator()

    # ---- ayudas
    def lost(self, *parts):
        """Una ruta guardada que ya no existe."""
        return os.path.join(self.dir, "antes", *parts).replace(os.sep, "/")

    def lists(self, **playlists):
        self.cfg["playlists"] = [
            {"id": name, "name": name, "tracks": [{"path": path, "title": "t", "bpm": "90"} for path in paths]}
            for name, paths in playlists.items()]
        self.cfg["analysis"] = {}

    def paths(self, name):
        return [e["path"] for e in next(p for p in self.cfg["playlists"] if p["name"] == name)["tracks"]]

    def rows(self):
        return self.dialog().content.controls[2].content.controls

    def row(self, name):
        return next(r for r in self.rows() if texts(r)[0] == name)

    def find(self, control, kind):
        """El primer control de ese tipo dentro de otro."""
        if type(control).__name__ == kind:
            return control
        content = getattr(control, "content", None)
        for child in list(getattr(control, "controls", None) or []) + ([content] if content else []):
            if not isinstance(child, str):
                found = self.find(child, kind)
                if found is not None:
                    return found
        return None

    def tick(self, row, value):
        box = self.find(row, "Checkbox")
        box.value = value
        box.on_change(types.SimpleNamespace(control=box))

    def pick(self, name, value):
        group = self.find(self.row(name), "RadioGroup")
        group.on_change(types.SimpleNamespace(control=types.SimpleNamespace(value=value)))

    def apply_button(self):
        return self.dialog().actions[2]

    def status(self):
        return self.dialog().content.controls[0].value

    # ---- pruebas
    def test_marca_solo_lo_que_no_ofrece_dudas(self):
        one = self.write(self.library, "uno.mp3")
        self.write(self.library, "a", "dos.mp3")
        self.write(self.library, "b", "dos.mp3")
        self.lists(Set=[self.lost("uno.mp3"), self.lost("dos.mp3"), self.lost("nada.mp3")])
        self.relocator.start_all()
        self.assertEqual(self.status(), "1 sin dudas · 1 para decidir · 1 sin coincidencias")
        self.assertEqual([texts(r)[0] for r in self.rows()], ["dos.mp3", "uno.mp3", "nada.mp3"])
        self.assertTrue(self.find(self.row("uno.mp3"), "Checkbox").value)
        self.assertEqual(self.find(self.row("dos.mp3"), "RadioGroup").value, "-")
        self.assertIsNone(self.find(self.row("nada.mp3"), "Checkbox"))
        self.assertIn("Sin coincidencias", " ".join(texts(self.row("nada.mp3"))))
        self.assertIn("Ahora: " + one, texts(self.row("uno.mp3")))
        self.assertEqual((self.apply_button().text, self.apply_button().disabled), ("Aplicar (1)", False))
        self.assertEqual((self.saved, self.paths("Set")[0]), (0, self.lost("uno.mp3")))    # nada aún

    def test_aplicar_cambia_todo_lo_elegido_y_guarda_una_vez(self):
        one = self.write(self.library, "uno.mp3")
        self.write(self.library, "a", "dos.mp3")
        two = self.write(self.library, "b", "dos.mp3")
        self.lists(Set=[self.lost("uno.mp3"), self.lost("dos.mp3"), self.lost("nada.mp3")],
                   Otra=[self.lost("uno.mp3")])
        self.relocator.start_all()
        self.pick("dos.mp3", two)
        self.assertEqual(self.apply_button().text, "Aplicar (2)")
        self.apply_button().on_click(None)
        self.assertEqual(self.paths("Set"), [ds.to_stored_path(one), ds.to_stored_path(two),
                                             self.lost("nada.mp3")])
        self.assertEqual(self.paths("Otra"), [ds.to_stored_path(one)])
        self.assertEqual((self.saved, self.page.open_dialogs), (1, []))
        self.assertEqual(self.done, [[one, two]])
        self.assertEqual(self.snacks, ["2 originales enlazados."])

    def test_quitar_marcas_deja_aplicar_desactivado(self):
        self.write(self.library, "uno.mp3")
        self.lists(Set=[self.lost("uno.mp3")])
        self.relocator.start_all()
        self.tick(self.row("uno.mp3"), False)
        self.assertEqual((self.apply_button().text, self.apply_button().disabled), ("Aplicar (0)", True))
        self.apply_button().on_click(None)
        self.assertEqual((self.saved, len(self.page.open_dialogs)), (0, 1))

    def test_dos_originales_distintos_con_el_mismo_nombre_no_vienen_marcados(self):
        self.write(self.library, "intro.mp3")
        self.lists(Set=[self.lost("disco1", "intro.mp3"), self.lost("disco2", "intro.mp3")])
        self.relocator.start_all()
        self.assertEqual(self.status(), "2 para decidir")
        self.assertTrue(self.apply_button().disabled)
        for row in self.rows():
            self.assertFalse(self.find(row, "Checkbox").value)
            self.assertIn("varios originales distintos", " ".join(texts(row)))

    def test_elegir_el_mismo_archivo_dos_veces_avisa(self):
        self.write(self.library, "intro.mp3")
        self.lists(Set=[self.lost("disco1", "intro.mp3"), self.lost("disco2", "intro.mp3")])
        self.relocator.start_all()
        warning = self.dialog().content.controls[3]
        self.assertFalse(warning.visible)
        for row in list(self.rows()):
            self.tick(row, True)
        self.assertTrue(warning.visible)
        self.assertIn("el mismo archivo para varios originales", warning.value)

    def test_lo_que_quedaria_repetido_no_viene_marcado(self):
        new = self.write(self.library, "uno.mp3")
        self.lists(Set=[self.lost("uno.mp3"), ds.to_stored_path(new)])
        self.relocator.start_all()
        self.assertFalse(self.find(self.row("uno.mp3"), "Checkbox").value)
        self.assertIn("Quedará repetido", " ".join(texts(self.row("uno.mp3"))))

    def test_con_demasiadas_coincidencias_hay_que_elegir(self):
        for i in range(4):
            self.write(self.library, str(i), "uno.mp3")
        self.lists(Set=[self.lost("uno.mp3")])
        with mock.patch.object(relocate, "MAX_CANDIDATES", 3):
            self.relocator.start_all()
            self.assertIn("Hay más de 3", " ".join(texts(self.row("uno.mp3"))))
        self.assertTrue(self.apply_button().disabled)

    def test_otra_carpeta_amplia_la_busqueda(self):
        disk = os.path.join(self.dir, "otro disco")
        far = self.write(disk, "lejos.mp3")
        self.lists(Set=[self.lost("lejos.mp3")])
        self.relocator.start_all()
        self.assertEqual(self.status(), "1 sin coincidencias")
        self.dialog().actions[1].on_click(None)
        self.assertEqual(self.folder_picks, [True])
        self.relocator.add_folder(disk)
        self.assertEqual(self.status(), "1 sin dudas")
        self.assertIn("Ahora: " + far, texts(self.row("lejos.mp3")))
        self.assertEqual(self.apply_button().text, "Aplicar (1)")

    def test_al_ampliar_se_respeta_lo_decidido_y_se_recalcula_lo_demas(self):
        a = self.write(self.library, "uno.mp3")
        self.write(self.library, "dos.mp3")
        self.write(self.library, "tres.mp3")
        self.lists(Set=[self.lost("uno.mp3"), self.lost("dos.mp3"), self.lost("tres.mp3")])
        self.relocator.start_all()
        self.tick(self.row("dos.mp3"), False)            # decidido: no
        self.tick(self.row("uno.mp3"), False)
        self.tick(self.row("uno.mp3"), True)             # decidido: este
        disk = os.path.join(self.dir, "otro disco")
        for name in ("uno.mp3", "tres.mp3"):             # ahora hay dos de cada
            self.write(disk, name)
        self.relocator.add_folder(disk)
        self.assertEqual(self.find(self.row("uno.mp3"), "RadioGroup").value, a)
        self.assertEqual(self.find(self.row("tres.mp3"), "RadioGroup").value, "-")   # ya no está claro
        self.assertFalse(self.find(self.row("dos.mp3"), "Checkbox").value)
        self.assertEqual(self.apply_button().text, "Aplicar (1)")

    def test_mientras_busca_no_se_puede_aplicar(self):
        self.write(self.library, "uno.mp3")
        self.lists(Set=[self.lost("uno.mp3")])
        self.relocator.start_all()
        disk = os.path.join(self.dir, "vacio")
        os.makedirs(disk)
        self.run_now = False
        self.relocator.add_folder(disk)
        self.assertTrue(self.apply_button().disabled)
        self.apply_button().on_click(None)
        self.assertEqual(self.saved, 0)
        self.jobs.pop()()
        self.assertFalse(self.apply_button().disabled)

    def test_cancelar_para_la_busqueda_y_no_cambia_nada(self):
        self.write(self.library, "uno.mp3")
        self.lists(Set=[self.lost("uno.mp3")])
        self.run_now = False
        self.relocator.start_all()
        rows = self.rows()
        self.dialog().actions[0].on_click(None)
        self.jobs.pop()()
        self.relocator.add_folder(self.library)          # un selector que contesta tarde
        self.assertEqual((self.page.open_dialogs, rows, self.saved, self.jobs), ([], [], 0, []))

    def test_si_un_archivo_elegido_desaparece_se_cuenta(self):
        one = self.write(self.library, "uno.mp3")
        two = self.write(self.library, "dos.mp3")
        self.lists(Set=[self.lost("uno.mp3"), self.lost("dos.mp3")])
        self.relocator.start_all()
        os.remove(two)
        self.apply_button().on_click(None)
        self.assertEqual(self.paths("Set"), [ds.to_stored_path(one), self.lost("dos.mp3")])
        self.assertEqual(self.snacks,
                         ["1 original enlazado. 1 archivo elegido ya no estaba y no se ha cambiado."])

    def test_si_no_falta_nada_lo_dice(self):
        self.lists(Set=[ds.to_stored_path(self.write(self.library, "uno.mp3"))])
        self.relocator.start_all()
        self.assertEqual((self.page.open_dialogs, self.snacks), ([], ["No falta ningún archivo."]))

    # ---- elegir a mano
    def pick_button(self, row):
        buttons = []

        def walk(control):
            if getattr(control, "text", None) == "Elegir archivo…":
                buttons.append(control)
            content = getattr(control, "content", None)
            for child in list(getattr(control, "controls", None) or []) + ([content] if content else []):
                if not isinstance(child, str):
                    walk(child)
        walk(row)
        self.assertEqual(len(buttons), 1)
        return buttons[0]

    def choose_by_hand(self, name, path):
        self.pick_button(self.row(name)).on_click(None)
        self.relocator.picked(path)                       # lo que contesta el selector

    def folders_text(self):
        return self.dialog().content.controls[4]

    def test_todas_las_filas_dejan_elegir_a_mano(self):
        self.write(self.library, "uno.mp3")
        self.write(self.library, "a", "dos.mp3")
        self.write(self.library, "b", "dos.mp3")
        self.lists(Set=[self.lost("uno.mp3"), self.lost("dos.mp3"), self.lost("nada.mp3")])
        self.relocator.start_all()
        for row in self.rows():
            self.pick_button(row)
        self.assertEqual(self.picks, [])                   # no se abre ningún selector solo

    def test_un_archivo_con_otro_nombre_se_marca_sin_guardar_y_no_se_mueve_de_sitio(self):
        self.write(self.library, "uno.mp3")
        self.lists(Set=[self.lost("uno.mp3"), self.lost("nada.mp3")])
        self.relocator.start_all()
        renamed = self.write(self.library, "version nueva.flac")
        self.choose_by_hand("nada.mp3", renamed)
        self.assertEqual([texts(r)[0] for r in self.rows()], ["uno.mp3", "nada.mp3"])
        row = self.row("nada.mp3")
        self.assertTrue(self.find(row, "Checkbox").value)
        self.assertIn("Ahora: " + renamed, texts(row))
        self.assertIn("Tiene otro nombre", " ".join(texts(row)))
        self.assertNotIn("Tiene otro nombre", " ".join(texts(self.row("uno.mp3"))))
        self.assertEqual(self.status(), "1 sin dudas · 1 elegido a mano")
        self.assertEqual(self.apply_button().text, "Aplicar (2)")
        self.assertEqual((self.saved, self.paths("Set")[1], self.read), (0, self.lost("nada.mp3"), []))

        self.apply_button().on_click(None)
        self.assertEqual(self.paths("Set")[1], ds.to_stored_path(renamed))
        self.assertEqual(self.cfg["playlists"][0]["tracks"][1]["title"], "Leído")
        self.assertEqual((self.saved, self.read), (1, [renamed]))

    def test_con_varias_coincidencias_lo_elegido_a_mano_sale_primero_y_marcado(self):
        self.write(self.library, "a", "dos.mp3")
        self.write(self.library, "b", "dos.mp3")
        self.lists(Set=[self.lost("dos.mp3")])
        self.relocator.start_all()
        other = self.write(self.library, "otro.mp3")
        self.choose_by_hand("dos.mp3", other)
        group = self.find(self.row("dos.mp3"), "RadioGroup")
        self.assertEqual(group.value, other)
        self.assertEqual(group.content.controls[1].controls[0].value, other)
        self.assertEqual(self.apply_button().text, "Aplicar (1)")

    def test_elegir_a_mano_uno_ya_encontrado_no_lo_repite(self):
        found = self.write(self.library, "uno.mp3")
        self.lists(Set=[self.lost("uno.mp3")])
        self.relocator.start_all()
        self.tick(self.row("uno.mp3"), False)
        self.choose_by_hand("uno.mp3", found.replace(os.sep, "/"))      # escrito de otra forma
        row = self.row("uno.mp3")
        self.assertIsNone(self.find(row, "RadioGroup"))
        self.assertIn("Ahora: " + found, texts(row))
        self.assertTrue(self.find(row, "Checkbox").value)

    def test_lo_elegido_a_mano_se_conserva_al_ampliar_la_busqueda(self):
        self.lists(Set=[self.lost("nada.mp3"), self.lost("quitado.mp3")])
        self.relocator.start_all()
        first = self.write(self.library, "a mano.mp3")
        self.choose_by_hand("nada.mp3", first)
        self.choose_by_hand("quitado.mp3", self.write(self.library, "a mano 2.mp3"))
        self.tick(self.row("quitado.mp3"), False)
        disk = os.path.join(self.dir, "otro disco")
        self.write(disk, "nada.mp3")
        self.relocator.add_folder(disk)
        self.assertEqual(self.find(self.row("nada.mp3"), "RadioGroup").value, first)
        self.assertFalse(self.find(self.row("quitado.mp3"), "Checkbox").value)
        self.assertEqual(self.apply_button().text, "Aplicar (1)")

    def test_elegir_mientras_busca_se_ve_al_terminar(self):
        self.lists(Set=[self.lost("nada.mp3")])
        self.relocator.start_all()
        button = self.pick_button(self.row("nada.mp3"))
        self.run_now = False
        self.relocator.add_folder(self.library)
        button.on_click(None)
        chosen = self.write(self.library, "a mano.mp3")
        self.relocator.picked(chosen)
        self.assertTrue(self.apply_button().disabled)
        self.jobs.pop()()
        self.assertTrue(self.find(self.row("nada.mp3"), "Checkbox").value)
        self.assertEqual(self.apply_button().text, "Aplicar (1)")

    def test_el_selector_empieza_en_la_ultima_carpeta_o_en_la_antigua_o_en_la_biblioteca(self):
        self.lists(Set=[self.lost("sub", "nada.mp3")])
        self.relocator.start_all()
        self.pick_button(self.rows()[0]).on_click(None)
        os.makedirs(os.path.join(self.dir, "antes", "sub"))
        self.pick_button(self.rows()[0]).on_click(None)
        disk = os.path.join(self.dir, "otro disco")
        os.makedirs(disk)
        self.relocator.add_folder(disk)
        self.pick_button(self.rows()[0]).on_click(None)
        old = os.path.dirname(ds.expected_path(self.lost("sub", "nada.mp3")))
        self.assertEqual(self.picks, [self.library, old, disk])

    def test_a_mano_tampoco_entra_lo_que_no_es_audio(self):
        self.lists(Set=[self.lost("nada.mp3")])
        self.relocator.start_all()
        self.choose_by_hand("nada.mp3", self.write(self.library, "notas.txt"))
        self.assertIn("no es de un formato de audio", self.snacks[0])
        self.assertTrue(self.apply_button().disabled)

    def test_un_selector_que_contesta_sin_que_se_haya_pedido_no_hace_nada(self):
        self.lists(Set=[self.lost("nada.mp3")])
        self.relocator.start_all()
        path = self.write(self.library, "a mano.mp3")
        self.relocator.picked(path)
        self.assertTrue(self.apply_button().disabled)
        self.pick_button(self.rows()[0]).on_click(None)
        self.dialog().actions[0].on_click(None)            # se cierra la revisión
        self.relocator.picked(path)
        self.assertEqual((self.page.open_dialogs, self.saved), ([], 0))

    def test_dice_cuantos_aparecen_en_cada_carpeta_aunque_sean_cero(self):
        self.write(self.library, "uno.mp3")
        self.lists(Set=[self.lost("uno.mp3"), self.lost("lejos.mp3")])
        self.relocator.start_all()
        self.assertFalse(self.folders_text().visible)
        empty, disk = os.path.join(self.dir, "vacia"), os.path.join(self.dir, "otro disco")
        os.makedirs(empty)
        self.write(disk, "hondo", "lejos.mp3")
        self.relocator.add_folder(empty)
        self.relocator.add_folder(disk)
        self.assertTrue(self.folders_text().visible)
        self.assertEqual(self.folders_text().value.split("\n"), [
            f"En «{empty}», originales que faltan encontrados por su nombre: 0 de 2.",
            f"En «{disk}», originales que faltan encontrados por su nombre: 1 de 2."])

    def test_lo_de_la_carpeta_anadida_no_se_queda_fuera_del_limite(self):
        for i in range(5):
            self.write(self.library, str(i), "uno.mp3")
        disk = os.path.join(self.dir, "otro disco")
        wanted = self.write(disk, "uno.mp3")
        self.lists(Set=[self.lost("uno.mp3")])
        with mock.patch.object(relocate, "MAX_CANDIDATES", 3):
            self.relocator.start_all()
            self.relocator.add_folder(disk)
            group = self.find(self.row("uno.mp3"), "RadioGroup")
        self.assertEqual(group.content.controls[1].controls[0].value, wanted)
        self.assertIn("1 de 1", self.folders_text().value)


if __name__ == "__main__":
    unittest.main(verbosity=2)
