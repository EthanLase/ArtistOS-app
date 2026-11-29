"""Pruebas de la exportación a Serato. Discos y canciones inventados en carpetas temporales."""
import os
import shutil
import sys
import tempfile
import time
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

from modules import serato  # noqa: E402
from modules import serato_ui  # noqa: E402

WHEN = time.struct_time((2026, 1, 2, 3, 4, 5, 0, 2, 0))
STAMP = "20260102-030405"


def read(path):
    with open(path, "rb") as f:
        return f.read()


def put(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)


def with_serato_columns(data):
    """Lo que añade Serato al reescribir una lista: bloques de columnas que no son canciones."""
    head = 8 + int.from_bytes(data[4:8], "big")
    return data[:head] + b"ovct" + (4).to_bytes(4, "big") + b"abcd" + data[head:]


class Disks(unittest.TestCase):
    """«C:» es el disco principal (su Serato está en Música); «D:» es un USB. Son carpetas temporales."""

    def setUp(self):
        self.base = tempfile.mkdtemp(dir=TMP)
        self.addCleanup(shutil.rmtree, self.base, True)
        self.main = os.path.join(self.base, "C", "Users", "ana", "Music", "_Serato_", "Subcrates")
        os.makedirs(self.main)
        self.roots = {d: os.path.join(self.base, d[0]) for d in ("C:", "D:", "E:")}

    def plan(self, paths, name="Sábado", drives=()):
        return serato.plan_export(paths, name, self.main, main_drive="C:", drives=drives,
                                  root=self.roots.__getitem__)

    def usb_crate(self, name="Sábado", drive="D:"):
        return os.path.join(self.roots[drive], "_Serato_", "Subcrates", name + ".crate")

    def main_crate(self, name="Sábado"):
        return os.path.join(self.main, name + ".crate")

    def copies(self, crate):
        folder = os.path.join(os.path.dirname(os.path.dirname(crate)), serato.BACKUPS_DIR)
        return sorted(os.listdir(folder)) if os.path.isdir(folder) else []


class FormatTests(unittest.TestCase):
    def test_la_ruta_va_sin_letra_y_con_barras_normales(self):
        self.assertEqual(serato.crate_path("D:\\Sets\\tema.mp3"), "Sets/tema.mp3")
        self.assertEqual(serato.crate_path("c:/Users/ana/tema.mp3"), "Users/ana/tema.mp3")

    def test_lo_escrito_se_lee_igual_y_en_orden(self):
        paths = ["D:/b (2).mp3", "D:/CACHÉ ｜ ＂uno＂ #3.mp3", "D:/a.wav"]
        self.assertEqual(serato.read_paths(serato.crate_bytes(paths)),
                         ["b (2).mp3", "CACHÉ ｜ ＂uno＂ #3.mp3", "a.wav"])

    def test_las_columnas_de_serato_no_cuentan_como_canciones(self):
        data = with_serato_columns(serato.crate_bytes(["D:/a.mp3"]))
        self.assertEqual(serato.read_paths(data), ["a.mp3"])

    def test_un_archivo_cortado_o_ajeno_no_se_lee(self):
        data = serato.crate_bytes(["D:/a.mp3"])
        for broken in (data[:-3], data[:5], b"", b"hola que tal estas hoy"):
            with self.assertRaises(ValueError):
                serato.read_paths(broken)

    def test_de_que_disco_es_cada_ruta(self):
        self.assertEqual(serato.drive_of("d:\\a.mp3"), "D:")
        self.assertEqual(serato.drive_of("C:/a.mp3"), "C:")
        self.assertEqual(serato.drive_of("/home/ana/a.mp3"), "")
        self.assertIsNone(serato.drive_of("\\\\servidor\\musica\\a.mp3"))


class PlanTests(Disks):
    def test_una_parte_por_disco_y_en_el_orden_de_la_lista(self):
        plan = self.plan(["C:/m/1.mp3", "D:/2.mp3", "C:/m/3.mp3", "D:/4.mp3"])
        self.assertEqual({p.drive: (p.dest, p.paths) for p in plan.parts},
                         {"C:": (self.main_crate(), ["C:/m/1.mp3", "C:/m/3.mp3"]),
                          "D:": (self.usb_crate(), ["D:/2.mp3", "D:/4.mp3"])})
        self.assertEqual((plan.to_replace, plan.others, plan.network), ([], [], []))

    def test_planificar_no_escribe_nada(self):
        self.plan(["C:/1.mp3", "D:/2.mp3"])
        self.assertEqual(os.listdir(self.main), [])
        self.assertFalse(os.path.exists(self.roots["D:"]))

    def test_las_canciones_de_red_se_quedan_fuera(self):
        plan = self.plan(["\\\\servidor\\m\\1.mp3", "D:/2.mp3"])
        self.assertEqual(plan.network, ["\\\\servidor\\m\\1.mp3"])
        self.assertEqual([p.drive for p in plan.parts], ["D:"])

    def test_fuera_de_windows_todo_va_al_disco_principal(self):
        plan = serato.plan_export(["/home/ana/1.mp3"], "Set", self.main, main_drive="")
        self.assertEqual([(p.drive, p.dest) for p in plan.parts], [("", self.main_crate("Set"))])

    def test_ve_las_partes_que_quedan_en_otros_discos(self):
        put(self.main_crate(), serato.crate_bytes(["C:/vieja.mp3"]))
        put(self.usb_crate(drive="E:"), serato.crate_bytes(["E:/vieja.mp3"]))
        plan = self.plan(["D:/2.mp3"], drives=["C:", "D:", "E:", None])
        self.assertEqual(plan.others, [("C:", self.main_crate()), ("E:", self.usb_crate(drive="E:"))])


class WriteTests(Disks):
    def test_escribe_cada_parte_y_crea_la_carpeta_del_usb(self):
        self.assertEqual(serato.write(self.plan(["C:/m/1.mp3", "D:/2.mp3"])), [])
        self.assertEqual(serato.read_paths(read(self.main_crate())), ["m/1.mp3"])
        self.assertEqual(serato.read_paths(read(self.usb_crate())), ["2.mp3"])
        self.assertEqual(os.listdir(os.path.dirname(self.usb_crate())), ["Sábado.crate"])

    def test_antes_de_reemplazar_guarda_una_copia_exacta_fuera_de_subcrates(self):
        old = with_serato_columns(serato.crate_bytes(["D:/del dj.mp3"]))
        put(self.usb_crate(), old)
        plan = self.plan(["D:/nueva.mp3"])
        self.assertEqual([p.dest for p in plan.to_replace], [self.usb_crate()])
        [copy] = serato.write(plan, now=WHEN)
        self.assertEqual(read(copy), old)
        self.assertEqual(copy, os.path.join(self.roots["D:"], "_Serato_", "ArtistOS-copias",
                                            f"Sábado-{STAMP}.crate"))
        self.assertEqual(serato.read_paths(read(self.usb_crate())), ["nueva.mp3"])
        self.assertEqual(os.listdir(os.path.dirname(self.usb_crate())), ["Sábado.crate"])

    def test_dos_copias_en_el_mismo_segundo_no_se_pisan(self):
        put(self.usb_crate(), serato.crate_bytes(["D:/1.mp3"]))
        serato.write(self.plan(["D:/2.mp3"]), now=WHEN)
        serato.write(self.plan(["D:/3.mp3"]), now=WHEN)
        self.assertEqual(self.copies(self.usb_crate()), [f"Sábado-{STAMP}-2.crate", f"Sábado-{STAMP}.crate"])
        folder = os.path.join(self.roots["D:"], "_Serato_", "ArtistOS-copias")
        self.assertEqual(serato.read_paths(read(os.path.join(folder, f"Sábado-{STAMP}.crate"))), ["1.mp3"])
        self.assertEqual(serato.read_paths(read(os.path.join(folder, f"Sábado-{STAMP}-2.crate"))), ["2.mp3"])

    def test_las_mismas_canciones_en_el_mismo_orden_no_se_tocan(self):
        old = with_serato_columns(serato.crate_bytes(["D:/1.mp3", "D:/2.mp3"]))
        put(self.usb_crate(), old)
        plan = self.plan(["D:/1.mp3", "D:/2.mp3"])
        self.assertEqual((plan.to_write, plan.to_replace), ([], []))
        self.assertEqual(serato.write(plan), [])
        self.assertEqual(read(self.usb_crate()), old)          # Serato conserva sus columnas

    def test_otro_orden_si_cuenta_como_cambio(self):
        put(self.usb_crate(), serato.crate_bytes(["D:/1.mp3", "D:/2.mp3"]))
        self.assertEqual(len(self.plan(["D:/2.mp3", "D:/1.mp3"]).to_replace), 1)

    def test_una_lista_ilegible_tambien_se_copia_antes(self):
        put(self.usb_crate(), b"roto")
        [copy] = serato.write(self.plan(["D:/1.mp3"]))
        self.assertEqual(read(copy), b"roto")

    def test_una_lista_aparecida_despues_del_plan_tambien_se_copia(self):
        plan = self.plan(["D:/1.mp3"])
        old = serato.crate_bytes(["D:/otra.mp3"])
        put(self.usb_crate(), old)
        [copy] = serato.write(plan)
        self.assertEqual(read(copy), old)

    def test_si_falla_una_copia_no_se_reemplaza_nada(self):
        old_main, old_usb = serato.crate_bytes(["C:/a.mp3"]), serato.crate_bytes(["D:/b.mp3"])
        put(self.main_crate(), old_main)
        put(self.usb_crate(), old_usb)
        real = serato._backup

        def fails_on_usb(dest, stamp):
            if dest == self.usb_crate():
                raise OSError("disco lleno")
            return real(dest, stamp)
        with mock.patch.object(serato, "_backup", fails_on_usb), self.assertRaises(OSError):
            serato.write(self.plan(["C:/1.mp3", "D:/2.mp3"]))
        self.assertEqual((read(self.main_crate()), read(self.usb_crate())), (old_main, old_usb))

    def test_si_falla_al_escribir_la_lista_queda_como_estaba(self):
        old = serato.crate_bytes(["D:/b.mp3"])
        put(self.usb_crate(), old)
        with mock.patch.object(serato.os, "replace", side_effect=OSError("USB fuera")), \
                self.assertRaises(OSError):
            serato.write(self.plan(["D:/2.mp3"]))
        self.assertEqual(read(self.usb_crate()), old)
        self.assertEqual(os.listdir(os.path.dirname(self.usb_crate())), ["Sábado.crate"])

    def test_no_toca_las_partes_de_otros_discos(self):
        old = serato.crate_bytes(["E:/vieja.mp3"])
        put(self.usb_crate(drive="E:"), old)
        serato.write(self.plan(["D:/2.mp3"], drives=["E:"]))
        self.assertEqual(read(self.usb_crate(drive="E:")), old)


class Page:
    def __init__(self):
        self.dialogs, self.messages = [], []

    def open(self, control):
        if control.actions is None:                    # un SnackBar
            self.messages.append(control.content.value)
        else:
            self.dialogs.append(control)

    def close(self, dialog):
        self.dialogs.remove(dialog)


class Theme(dict):
    def __missing__(self, key):
        return key


class DialogTests(Disks):
    def export(self, paths, notes=(), **kw):
        self.page = Page()
        serato_ui.export(self.page, Theme(radius=None), self.plan(paths, **kw), notes)

    def press(self, index):
        button = self.page.dialogs[-1].actions[index]
        button.on_click(None)

    def question(self):
        return self.page.dialogs[-1].content.value

    def test_una_lista_nueva_se_guarda_sin_preguntar(self):
        self.export(["D:/1.mp3"], notes=["Aviso aparte."])
        self.assertEqual(self.page.dialogs, [])
        self.assertTrue(os.path.isfile(self.usb_crate()))
        self.assertEqual(self.page.messages,
                         ["«Sábado» guardada para Serato: 1 tema en D:.\nAviso aparte."])

    def test_no_reemplaza_nada_hasta_confirmar(self):
        old = serato.crate_bytes(["D:/del dj.mp3"])
        put(self.usb_crate(), old)
        self.export(["D:/1.mp3"])
        self.assertIn("D:", self.question())
        self.assertIn("ArtistOS-copias", self.question())
        self.assertEqual((read(self.usb_crate()), self.page.messages, self.copies(self.usb_crate())),
                         (old, [], []))
        self.press(1)                                   # «Guardar copia y reemplazar»
        self.assertEqual(serato.read_paths(read(self.usb_crate())), ["1.mp3"])
        self.assertEqual(len(self.copies(self.usb_crate())), 1)
        self.assertIn("La lista anterior está en", self.page.messages[0])
        self.assertEqual(self.page.dialogs, [])

    def test_cancelar_lo_deja_todo_igual(self):
        old = serato.crate_bytes(["D:/del dj.mp3"])
        put(self.usb_crate(), old)
        self.export(["C:/m/1.mp3", "D:/2.mp3"])
        self.press(0)
        self.assertEqual(read(self.usb_crate()), old)
        self.assertEqual((os.listdir(self.main), self.copies(self.usb_crate()), self.page.messages), ([], [], []))

    def test_varios_discos_una_sola_pregunta(self):
        put(self.main_crate(), serato.crate_bytes(["C:/a.mp3"]))
        put(self.usb_crate(), serato.crate_bytes(["D:/b.mp3"]))
        self.export(["C:/1.mp3", "D:/2.mp3"])
        self.assertEqual(len(self.page.dialogs), 1)
        self.assertIn("C:, D:", self.question())
        self.press(1)
        self.assertEqual(self.page.dialogs, [])
        self.assertIn("2 temas en C:, D:", self.page.messages[0])
        self.assertIn("comprueba el orden", self.page.messages[0])

    def test_avisa_antes_de_juntarse_con_una_parte_ajena(self):
        put(self.usb_crate(drive="E:"), serato.crate_bytes(["E:/vieja.mp3"]))
        self.export(["D:/1.mp3"], drives=["E:"])
        self.assertIn("E:", self.question())
        self.assertEqual(self.page.dialogs[-1].actions[1].args[0], "Exportar")
        self.assertFalse(os.path.exists(self.usb_crate()))
        self.press(1)
        self.assertTrue(os.path.isfile(self.usb_crate()))

    def test_si_ya_estaba_igual_lo_dice_y_no_pregunta(self):
        put(self.usb_crate(), serato.crate_bytes(["D:/1.mp3"]))
        self.export(["D:/1.mp3"])
        self.assertEqual(self.page.dialogs, [])
        self.assertEqual(self.page.messages, ["«Sábado» ya estaba igual en Serato: no se ha cambiado nada."])

    def test_solo_canciones_de_red(self):
        self.export(["\\\\servidor\\m\\1.mp3"])
        self.assertEqual(os.listdir(self.main), [])
        self.assertIn("carpetas de red no sirven", self.page.messages[0])

    def test_dice_cuantas_de_red_se_han_quedado_fuera(self):
        self.export(["\\\\servidor\\m\\1.mp3", "D:/2.mp3"])
        self.assertIn("No se ha incluido 1 tema de una carpeta de red.", self.page.messages[0])

    def test_un_error_de_disco_se_cuenta_sin_cerrar_la_app(self):
        with mock.patch.object(serato, "write", side_effect=OSError("USB fuera")):
            self.export(["D:/1.mp3"])
        self.assertIn("USB fuera", self.page.messages[0])


if __name__ == "__main__":
    unittest.main(verbosity=2)
