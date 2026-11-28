"""Pruebas de la pestaña Gig Sync con Flet simulado. Archivos inventados en carpetas temporales."""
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
ft = fake_flet.install()
ft.dropdown = types.SimpleNamespace(
    Option=lambda key=None, text=None, **kw: fake_flet.Ctl(key=key, text=text, **kw))

from modules import data_store as ds  # noqa: E402
ds.BUNDLED_FILE = ds.DATA_FILE  # sin siembra: las pruebas no leen el artist_os_data.json real
from modules import gig_sync, usb_copy as usb  # noqa: E402


class Theme(dict):
    def __missing__(self, key):
        return key                      # así se puede comprobar de qué color es cada etiqueta


def pill(theme, text, color):
    return fake_flet.Ctl(label=text, color=color)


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
        self.pc = os.path.join(self.dir, "pc")
        self.usb = os.path.join(self.dir, "usb")
        os.makedirs(self.pc)
        os.makedirs(self.usb)
        self.snacks, self.jobs = [], []
        self.run_now = True
        patches = [mock.patch.object(gig_sync, "snack", lambda page, msg: self.snacks.append(msg)),
                   mock.patch.object(gig_sync, "_spawn",
                                     lambda fn: fn() if self.run_now else self.jobs.append(fn))]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.addCleanup(self.assert_lock_free)
        self.cfg = {"sync_dest_dir": self.usb}
        self.entries = []

    def assert_lock_free(self):
        self.assertTrue(gig_sync._BUSY.acquire(blocking=False), "una operación se quedó sin soltar el turno")
        gig_sync._BUSY.release()

    def write(self, folder, name, data):
        path = os.path.join(folder, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)
        return path

    def add(self, name, data=b"audio " * 100, exists=True, stored=None):
        if exists:
            self.write(self.pc, name, data)
        stored = stored or os.path.join(self.pc, name).replace("\\", "/")
        self.entries.append({"path": stored, "title": os.path.splitext(os.path.basename(name))[0]})

    def tab(self, tracks_of=None, find_original=None, **kw):
        playlist = {"id": "pl", "name": "Set", "tracks": self.entries}

        def default_tracks(p):
            return [{"title": e["title"], "artist": "", "file": os.path.basename(e["path"])}
                    for e in p["tracks"]]
        tab = gig_sync.GigSyncTab(
            None, Theme(), self.cfg, playlists=lambda: [playlist], playlist=lambda pid: playlist,
            tracks_of=tracks_of or default_tracks, artist_label=lambda a: a or "Desconocido",
            pill=pill, pick_destination=lambda e: None, find_original=find_original, **kw)
        tab.refresh_playlists()
        tab.render()
        return tab

    @staticmethod
    def chips(tab):
        """[(texto, color)] de las etiquetas, en el orden de la lista."""
        return [(row.content.controls[1].label, row.content.controls[1].color)
                for row in tab.list.controls if row.content is not None and row.content.controls]

    def labels(self, tab):
        return [label for label, _color in self.chips(tab)]

    def on_usb(self):
        return sorted(n for n in os.listdir(self.usb) if n != usb.REGISTRY_NAME)


class QuickViewTests(Base):
    def test_al_abrir_nada_sale_en_verde_ni_se_lee_ningun_archivo(self):
        for name in ("falta.mp3", "quiza.mp3", "otro.mp3"):
            self.add(name)
        self.add("perdido.mp3", exists=False)
        self.write(self.usb, "quiza.mp3", b"z" * 600)
        self.write(self.usb, "otro.mp3", b"corto")
        with mock.patch.object(usb, "_hash_file", side_effect=AssertionError("no debe leer")):
            tab = self.tab()
        self.assertEqual(self.chips(tab), [
            ("Falta en el destino", "warn"), ("Sin comprobar", "text_secondary"),
            ("Hay otro con ese nombre", "warn"), ("Original no encontrado", "danger")])
        self.assertIn("sin comprobar", tab.status.value)
        self.assertEqual(self.on_usb(), ["otro.mp3", "quiza.mp3"])

    def test_sin_destino_o_sin_temas(self):
        self.cfg["sync_dest_dir"] = os.path.join(self.dir, "no-hay")
        self.add("a.mp3")
        tab = self.tab()
        self.assertIn("destino válida", tab.status.value)
        tab.sync()
        tab.check()
        self.assertEqual(len(self.snacks), 2)
        self.cfg["sync_dest_dir"] = self.usb
        self.entries.clear()
        tab.render()
        self.assertIn("tracklist con temas", tab.status.value)
        tab.sync()
        self.assertEqual(self.on_usb(), [])

    def test_cambiar_de_destino_actualiza_la_ruta_y_la_lista(self):
        self.cfg["sync_dest_dir"] = ""
        self.add("a.mp3")
        tab = self.tab()
        self.assertIn("No configurado", tab.dest_text.value)
        self.cfg["sync_dest_dir"] = self.usb
        tab.show_destination()
        self.assertEqual(tab.dest_text.value, self.usb)
        self.assertEqual(self.labels(tab), ["Falta en el destino"])


class CheckTests(Base):
    def test_comprobar_compara_y_no_escribe_nada(self):
        self.add("igual.mp3", b"A" * 500)
        self.add("falta.mp3", b"B" * 500)
        self.add("distinto.mp3", b"C" * 500)
        self.write(self.usb, "igual.mp3", b"A" * 500)
        self.write(self.usb, "distinto.mp3", b"x" * 500)         # mismo tamaño, otro contenido
        tab = self.tab()
        tab.check()
        self.assertEqual(self.chips(tab), [("✔ Comprobado", "ok"), ("Falta en el destino", "warn"),
                                           ("Hay otro con ese nombre", "warn")])
        self.assertIn("«distinto (2).mp3»", " ".join(texts(tab.list.controls[2])))
        self.assertEqual(tab.status.value, "Comprobado, sin escribir nada: 1 ya estaba · 2 por copiar")
        self.assertEqual(self.on_usb(), ["distinto.mp3", "igual.mp3"])
        self.assertFalse(os.path.exists(os.path.join(self.usb, usb.REGISTRY_NAME)))
        self.assertFalse(tab.running)

    def test_comprobar_cuando_todo_coincide(self):
        self.add("a.mp3")
        tab = self.tab()
        tab.sync()
        tab.check()
        self.assertEqual(tab.status.value, "✔ Comprobado: toda la lista está en el destino y coincide.")
        self.assertEqual(self.snacks, ["✔ Copia terminada: la lista está en el destino."])

    def test_el_verde_no_se_recuerda(self):
        self.add("a.mp3")
        tab = self.tab()
        tab.sync()
        self.assertEqual(self.chips(tab), [("✔ Copiado", "ok")])
        tab.render()                                              # p. ej. al volver a la pestaña
        self.assertEqual(self.chips(tab), [("Sin comprobar", "text_secondary")])


class SyncTests(Base):
    def test_copia_actualiza_y_resume(self):
        self.add("a.mp3", b"A" * 500)
        self.add("b.mp3", b"B" * 500)
        tab = self.tab()
        tab.sync()
        self.assertEqual(self.on_usb(), ["a.mp3", "b.mp3"])
        self.assertEqual(tab.status.value.split("\n"),
                         ["✔ Copia terminada: la lista está en el destino.", "2 copiados",
                          "Expulsa el USB antes de quitarlo."])
        self.write(self.pc, "a.mp3", b"nuevo" * 100)
        tab.sync()
        self.assertEqual(self.labels(tab), ["✔ Actualizado", "✔ Comprobado"])
        self.assertIn("1 actualizado · 1 ya estaba", tab.status.value)
        self.assertEqual(self.on_usb(), ["a.mp3", "b.mp3"])

    def test_dice_con_que_nombre_ha_quedado(self):
        self.add("tema.mp3", b"A" * 500)
        self.add("gemelo.mp3", b"A" * 500)
        self.write(self.usb, "tema.mp3", b"otra cosa")
        tab = self.tab()
        tab.sync()
        self.assertEqual(self.labels(tab), ["✔ Copiado", "✔ Comprobado"])
        for row in tab.list.controls:
            self.assertIn("En el destino se llama «tema (2).mp3»", texts(row))
        self.assertIn("1 copiado · 1 con otro nombre · 1 ya estaba", tab.status.value)

    def test_un_original_que_falta_no_se_sustituye_por_otro_del_mismo_nombre(self):
        self.write(ds.MUSIC_DIR, os.path.join("OtraCarpeta", "suelto.mp3"), b"no es este")
        self.add("suelto.mp3", exists=False, stored="Album/suelto.mp3")
        self.assertTrue(ds.resolve_path("Album/suelto.mp3"))      # el resto de la app sí lo encuentra
        tab = self.tab()
        self.assertEqual(self.labels(tab), ["Original no encontrado"])
        tab.sync()
        self.assertEqual(self.on_usb(), [])
        self.assertEqual(self.labels(tab), ["Original no encontrado"])
        self.assertIn("Copia terminada con problemas.", tab.status.value)
        self.assertIn("1 sin original", tab.status.value)

    def test_una_ruta_relativa_se_busca_en_la_carpeta_de_proyectos(self):
        self.write(ds.MUSIC_DIR, os.path.join("Album", "tema.mp3"), b"A" * 500)
        self.add("tema.mp3", exists=False, stored="Album/tema.mp3")
        self.tab().sync()
        self.assertEqual(self.on_usb(), ["tema.mp3"])

    def test_cada_entrada_tiene_su_fila_aunque_compartan_archivo_o_no_tengan_ruta(self):
        self.add("a.mp3")
        self.entries.append(dict(self.entries[0]))
        self.entries += [{"path": "", "title": "sin ruta 1"}, {"path": "", "title": "sin ruta 2"}]
        tab = self.tab()
        self.assertEqual(len(tab.list.controls), 4)
        tab.sync()
        self.assertEqual(self.labels(tab), ["✔ Copiado", "✔ Copiado",
                                            "Original no encontrado", "Original no encontrado"])

    def test_si_no_cabe_no_copia_nada_y_dice_cuanto_falta(self):
        self.add("a.mp3", b"A" * (3 * 1024 * 1024))
        tab = self.tab()
        usage = shutil.disk_usage(self.usb)._replace(free=2 * 1024 * 1024)
        with mock.patch.object(gig_sync.shutil, "disk_usage", return_value=usage):
            tab.sync()
        self.assertEqual(self.on_usb(), [])
        self.assertEqual(tab.status.value,
                         "No cabe: hacen falta 4 MB y quedan 2 MB libres. No se ha copiado nada.")
        self.assertEqual(self.snacks, [tab.status.value])
        self.assertEqual(self.labels(tab), ["Falta en el destino"])

    def test_un_fallo_se_ensena_con_su_motivo(self):
        self.add("a.mp3")
        tab = self.tab()
        real = usb._hash_file

        def corrupt(path, cancel=None):
            size, sha = real(path, cancel)
            return (size, "0" * 64) if path.endswith(".tmp") else (size, sha)
        with mock.patch.object(usb, "_hash_file", corrupt):
            tab.sync()
        self.assertEqual(self.chips(tab), [("No se ha copiado", "danger")])
        self.assertIn("Lo escrito no coincide con el original", texts(tab.list.controls[0]))
        self.assertIn("1 con error", tab.status.value)

    def test_avisa_si_no_puede_guardar_el_registro(self):
        self.add("a.mp3")
        tab = self.tab()
        with mock.patch.object(usb, "_save_registry", return_value=False):
            tab.sync()
        self.assertIn("No se ha podido guardar el registro", tab.status.value)

    def test_el_progreso_llega_al_final(self):
        self.add("a.mp3", b"A" * 1000)
        self.add("b.mp3", b"B" * 1000)
        tab = self.tab()
        seen = []
        tab._say = lambda text, fraction=None: seen.append((text, fraction))
        with mock.patch.object(usb, "CHUNK", 100):
            tab.sync()
        self.assertIn("Comparando el contenido: 2 de 2", [t for t, _f in seen])
        self.assertIn("Copiando y comprobando 2 de 2: b.mp3", [t for t, _f in seen])
        fractions = [f for _t, f in seen]
        self.assertEqual(max(fractions), 1)
        self.assertLessEqual(len(seen), 110, "un refresco por cada trozo sería demasiado")


class FindOriginalTests(Base):
    """«Buscar archivo» en los originales que faltan."""

    @staticmethod
    def find_buttons(tab):
        return [[line for line in row.content.controls[0].controls if line.text == "Buscar archivo"]
                for row in tab.list.controls]

    def setUp(self):
        super().setUp()
        self.asked = []
        self.add("esta.mp3")
        self.add("perdido.mp3", exists=False, stored="Album/perdido.mp3")
        self.entries.append({"path": "", "title": "sin ruta"})

    def test_solo_en_los_que_faltan_y_con_ruta(self):
        tab = self.tab(find_original=self.asked.append)
        for stage in (lambda: None, tab.check, tab.sync):      # revisión rápida, comparada y copiada
            stage()
            buttons = self.find_buttons(tab)
            self.assertEqual([len(b) for b in buttons], [0, 1, 0])
        buttons[1][0].on_click(None)
        self.assertEqual(self.asked, ["Album/perdido.mp3"])     # la ruta tal como está guardada

    def test_sin_quien_busque_no_hay_boton(self):
        self.assertEqual([len(b) for b in self.find_buttons(self.tab())], [0, 0, 0])

    def test_durante_una_copia_no_hace_nada(self):
        tab = self.tab(find_original=self.asked.append)
        button = self.find_buttons(tab)[1][0]
        self.run_now = False
        tab.sync()
        button.on_click(None)
        self.assertEqual(self.asked, [])
        self.jobs.pop()()


class FindAllTests(Base):
    def setUp(self):
        super().setUp()
        self.count, self.asked = 3, []
        self.add("a.mp3")

    def build(self):
        return self.tab(find_all=lambda: self.asked.append(True), missing_count=lambda: self.count)

    def test_se_ensena_con_la_cuenta_de_todas_las_listas(self):
        tab = self.build()
        self.assertTrue(tab.find_all_button.visible)
        self.assertEqual(tab.find_all_button.text, "Buscar todos los que faltan (3)")
        tab.find_all_button.on_click(None)
        self.assertEqual(self.asked, [True])
        self.count = 0
        tab.render()
        self.assertFalse(tab.find_all_button.visible)

    def test_tambien_sin_destino(self):
        self.cfg["sync_dest_dir"] = ""
        self.assertTrue(self.build().find_all_button.visible)

    def test_sin_quien_busque_no_se_ve(self):
        self.assertFalse(self.tab().find_all_button.visible)

    def test_se_bloquea_durante_una_copia(self):
        tab = self.build()
        self.run_now = False
        tab.sync()
        self.assertTrue(tab.find_all_button.disabled)
        tab.find_all_button.on_click(None)
        self.assertEqual(self.asked, [])
        self.jobs.pop()()
        self.assertFalse(tab.find_all_button.disabled)


class RunningTests(Base):
    """Mientras compara o copia (el trabajo se guarda y se ejecuta cuando la prueba quiere)."""

    def start(self, **kw):
        self.run_now = False
        self.add("a.mp3", b"A" * 500)
        self.add("b.mp3", b"B" * 500)
        tab = self.tab(**kw)
        tab.sync()
        return tab

    def controls(self, tab):
        return [tab.dropdown, tab.dest_button, tab.check_button, tab.sync_button]

    def test_bloquea_los_controles_y_ensena_cancelar(self):
        tab = self.start()
        self.assertTrue(all(c.disabled for c in self.controls(tab)))
        self.assertTrue(tab.cancel_button.visible and tab.bar.visible)
        tab.sync()
        tab.check()
        self.assertEqual(len(self.jobs), 1)
        self.jobs.pop()()
        self.assertFalse(any(c.disabled for c in self.controls(tab)))
        self.assertFalse(tab.cancel_button.visible or tab.bar.visible)
        self.assertEqual(self.on_usb(), ["a.mp3", "b.mp3"])

    def test_repintar_no_borra_lo_que_esta_en_marcha(self):
        tab = self.start()
        tab.status.value = "en marcha"
        tab.render()
        self.assertEqual(tab.status.value, "en marcha")
        self.jobs.pop()()

    def test_solo_una_operacion_en_toda_la_app(self):
        first = self.start()
        second = self.tab()
        second.sync()
        self.assertEqual(len(self.jobs), 1)
        self.assertIn("operación anterior", self.snacks[-1])
        self.assertFalse(second.running)
        self.jobs.pop()()
        self.assertFalse(first.running)

    def test_cancelar_antes_de_comparar(self):
        tab = self.start()
        tab.cancel()
        self.assertEqual(tab.status.value, "Cancelando…")
        self.jobs.pop()()
        self.assertEqual(tab.status.value, "Cancelado.")
        self.assertEqual(self.on_usb(), [])
        self.assertEqual(self.labels(tab), ["Falta en el destino"] * 2)

    def test_cancelar_a_mitad_de_la_copia(self):
        tab = self.start()
        real = usb.copy

        def cancel_after_first(plan, progress=None, cancel=None, on_item=None):
            def watch(item, number, total):
                on_item(item, number, total)
                if number == 2:
                    tab.cancel()
            return real(plan, progress=progress, cancel=cancel, on_item=watch)
        with mock.patch.object(usb, "copy", cancel_after_first):
            self.jobs.pop()()
        self.assertEqual(self.on_usb(), ["a.mp3"])
        self.assertEqual(self.labels(tab), ["✔ Copiado", "Sin copiar"])
        self.assertIn("Copia cancelada", tab.status.value)
        self.assertIn("1 copiado · 1 sin copiar", tab.status.value)

    def test_salir_cancela_y_no_toca_la_pantalla(self):
        tab = self.start()
        tab.close()
        before = (tab.status.value, list(tab.list.controls), list(self.snacks))
        self.jobs.pop()()
        self.assertEqual((tab.status.value, list(tab.list.controls), self.snacks), before)
        self.assertEqual(self.on_usb(), [])

    def test_si_el_destino_desaparece(self):
        tab = self.start()
        os.rmdir(self.usb)
        self.jobs.pop()()
        self.assertEqual(tab.status.value, "El destino ha dejado de estar disponible.")
        self.assertFalse(tab.running)

    def test_un_error_inesperado_no_deja_la_pantalla_bloqueada(self):
        tab = self.start()
        with mock.patch.object(usb, "make_plan", side_effect=RuntimeError("inesperado")), \
                self.assertLogs("artistos.gig_sync", "WARNING"):
            self.jobs.pop()()
        self.assertIn("No se ha podido completar", tab.status.value)
        self.assertFalse(tab.running or tab.sync_button.disabled)

    def test_si_falla_al_preparar_se_suelta_el_turno(self):
        self.add("a.mp3")
        tab = self.tab()
        tab.tracks_of = mock.Mock(side_effect=RuntimeError("inesperado"))
        with self.assertRaises(RuntimeError):
            tab.sync()
        self.assertFalse(tab.running or tab.sync_button.disabled)


if __name__ == "__main__":
    unittest.main(verbosity=2)
