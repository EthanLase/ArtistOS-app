"""Pruebas de la copia comprobada a un USB. Archivos inventados en carpetas temporales."""
import builtins
import errno
import json
import os
import random
import shutil
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from modules import usb_copy as usb  # noqa: E402

OLD = b"version antigua " * 100
NEW = b"version nueva, mas larga " * 100


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.pc = os.path.join(self.tmp, "pc")
        self.usb = os.path.join(self.tmp, "usb")
        os.makedirs(self.pc)
        os.makedirs(self.usb)

    # -- archivos
    def write(self, folder, name, data):
        path = os.path.join(folder, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)
        return path

    def original(self, name, data=OLD):
        return usb.Source(self.write(self.pc, name, data))

    def on_usb(self):
        """{nombre: contenido} del destino, sin el registro."""
        out = {}
        for name in os.listdir(self.usb):
            if name != usb.REGISTRY_NAME:
                with open(os.path.join(self.usb, name), "rb") as f:
                    out[name] = f.read()
        return out

    def registry(self):
        with open(os.path.join(self.usb, usb.REGISTRY_NAME), encoding="utf-8") as f:
            return {e["name"]: e for e in json.load(f)["files"]}

    # -- copia
    def plan(self, *sources):
        return usb.make_plan(sources, self.usb)

    def run_copy(self, *sources, **kw):
        return usb.copy(self.plan(*sources), **kw)

    @staticmethod
    def targets(items):
        return sorted(i.target for i in items)

    @staticmethod
    def reasons(result):
        return [reason for _item, reason in result.failed]


class CopyTests(Base):
    def test_copia_y_repetir_no_copia_nada(self):
        songs = [self.original("a.mp3"), self.original("b.mp3", NEW)]
        first = self.run_copy(*songs)
        self.assertTrue(first.ok)
        self.assertEqual(self.targets(first.copied), ["a.mp3", "b.mp3"])
        self.assertEqual(self.on_usb(), {"a.mp3": OLD, "b.mp3": NEW})
        second = self.run_copy(*songs)
        self.assertTrue(second.ok)
        self.assertEqual((second.copied, second.updated), ([], []))
        self.assertEqual(self.targets(second.same), ["a.mp3", "b.mp3"])

    def test_la_misma_cancion_en_dos_listas_tiene_una_sola_copia(self):
        shared, other = self.original("comun.mp3"), self.original("otra.mp3", NEW)
        self.run_copy(shared)
        result = self.run_copy(shared, other)
        self.assertEqual(self.targets(result.copied), ["otra.mp3"])
        self.assertEqual(sorted(self.on_usb()), ["comun.mp3", "otra.mp3"])

    def test_pedida_dos_veces_a_la_vez_cuenta_una(self):
        song = self.original("a.mp3")
        self.assertEqual(len(self.plan(song, usb.Source(song.path)).items), 1)

    def test_mismo_contenido_con_dos_nombres_es_una_copia(self):
        result = self.run_copy(self.original("uno.mp3"), self.original("dos.mp3"))
        self.assertTrue(result.ok)
        self.assertEqual(self.on_usb(), {"uno.mp3": OLD})
        self.assertEqual(self.targets(result.same), ["uno.mp3"])
        again = self.run_copy(usb.Source(os.path.join(self.pc, "dos.mp3")))     # solo la segunda
        self.assertEqual((again.copied, self.targets(again.same)), ([], ["uno.mp3"]))

    def test_dos_temas_distintos_con_el_mismo_nombre(self):
        one = self.original(os.path.join("disco1", "intro.mp3"), OLD)
        two = self.original(os.path.join("disco2", "intro.mp3"), NEW)
        result = self.run_copy(one, two)
        self.assertTrue(result.ok)
        self.assertEqual(self.on_usb(), {"intro.mp3": OLD, "intro (2).mp3": NEW})
        for order in ((one, two), (two, one)):                  # repetir, en cualquier orden
            again = self.run_copy(*order)
            self.assertEqual((again.copied, again.updated, len(again.same)), ([], [], 2))
        self.assertEqual(len(self.on_usb()), 2)

    def test_una_copia_a_medias_no_cuenta_ni_se_pisa(self):
        song = self.original("a.mp3", NEW)
        self.write(self.usb, "a.mp3", NEW[:50])
        plan = self.plan(song)
        self.assertEqual([i.status for i in plan.items], [usb.RENAMED])
        self.assertTrue(usb.copy(plan).ok)
        self.assertEqual(self.on_usb(), {"a.mp3": NEW[:50], "a (2).mp3": NEW})
        self.assertEqual(self.targets(self.run_copy(song).same), ["a (2).mp3"])

    def test_mismo_tamano_y_distinto_contenido_no_es_igual(self):
        song = self.original("a.mp3", b"A" * 500)
        self.write(self.usb, "a.mp3", b"B" * 500)
        self.assertEqual([i.status for i in self.plan(song).items], [usb.RENAMED])

    def test_las_mayusculas_no_distinguen_nombres(self):
        self.write(self.usb, "TEMA.MP3", NEW)
        result = self.run_copy(self.original("tema.mp3", OLD))
        self.assertEqual(self.targets(result.copied), ["tema (2).mp3"])
        self.assertEqual(self.on_usb()["TEMA.MP3"], NEW)

    def test_una_carpeta_con_ese_nombre_tambien_lo_ocupa(self):
        os.mkdir(os.path.join(self.usb, "a.mp3"))
        result = self.run_copy(self.original("a.mp3"))
        self.assertEqual(self.targets(result.copied), ["a (2).mp3"])

    def test_original_no_encontrado_no_para_a_los_demas(self):
        gone = usb.Source(os.path.join(self.pc, "no-esta.mp3"))
        result = self.run_copy(gone, usb.Source(None, "perdido.mp3"), usb.Source(None, "perdido.mp3"),
                               self.original("a.mp3"))
        self.assertFalse(result.ok)
        self.assertEqual([i.source.file_name for i in result.missing],
                         ["no-esta.mp3", "perdido.mp3", "perdido.mp3"])
        self.assertEqual(self.on_usb(), {"a.mp3": OLD})

    def test_original_ilegible_no_para_a_los_demas(self):
        bad, good = self.original("mala.mp3"), self.original("buena.mp3", NEW)
        real = builtins.open

        def broken(path, mode="r", *a, **k):
            if str(path) == bad.path:
                raise PermissionError("sin permiso")
            return real(path, mode, *a, **k)
        with mock.patch("builtins.open", broken):
            result = self.run_copy(bad, good)
        self.assertEqual(self.reasons(result), [usb.SOURCE_UNREADABLE])
        self.assertEqual(self.on_usb(), {"buena.mp3": NEW})

    def test_el_progreso_suma_lo_que_se_va_a_escribir(self):
        plan = self.plan(self.original("a.mp3"), self.original("b.mp3", NEW))
        written = []
        usb.copy(plan, progress=written.append)
        self.assertEqual(sum(written), plan.copy_bytes)
        self.assertEqual(plan.copy_bytes, len(OLD) + len(NEW))

    def test_avisa_de_cada_archivo_que_empieza(self):
        seen = []
        self.run_copy(self.original("a.mp3"), self.original("b.mp3", NEW),
                      on_item=lambda item, number, total: seen.append((item.target, number, total)))
        self.assertEqual(seen, [("a.mp3", 1, 2), ("b.mp3", 2, 2)])

    def test_espacio_necesario(self):
        old, new = self.original("a.mp3", b"a" * 900), self.original("b.mp3", b"b" * 500)
        self.assertEqual(self.plan(old, new).space_needed(), 1400 + usb.MIN_FREE)
        self.run_copy(old, new)
        self.assertEqual(self.plan(old, new).space_needed(), 0)

    def test_al_actualizar_cuenta_el_hueco_que_deja_la_copia_anterior(self):
        songs = [self.original("a.mp3", b"a" * 1000), self.original("b.mp3", b"b" * 1000)]
        self.run_copy(*songs)
        self.write(self.pc, "a.mp3", b"c" * 1000)
        self.write(self.pc, "b.mp3", b"d" * 1000)
        # Una detrás de otra solo hace falta sitio para un temporal, no para los dos.
        self.assertEqual(self.plan(*songs).space_needed(), 1000 + usb.MIN_FREE)

    def test_planificar_no_escribe_nada(self):
        self.write(self.usb, "otro.mp3", NEW)
        self.write(self.usb, ".artistos-parte-0123abcd.tmp", b"resto")
        before = self.on_usb()
        self.plan(self.original("a.mp3"))
        self.assertEqual(self.on_usb(), before)
        self.assertFalse(os.path.exists(os.path.join(self.usb, usb.REGISTRY_NAME)))

    def test_destino_que_no_existe(self):
        for dest in (os.path.join(self.tmp, "no-hay"), ""):
            with self.assertRaises(usb.DestinationUnavailable):
                usb.make_plan([self.original("a.mp3")], dest)
            with self.assertRaises(usb.DestinationUnavailable):
                usb.quick_check([self.original("a.mp3")], dest)


class UpdateTests(Base):
    """Solo se actualiza una copia que hizo ArtistOS y que sigue como la dejó."""

    def change(self, source, data=NEW):
        with open(source.path, "wb") as f:
            f.write(data)

    def test_actualiza_su_propia_copia(self):
        song = self.original("a.mp3")
        self.run_copy(song)
        self.change(song)
        result = self.run_copy(song)
        self.assertEqual((self.targets(result.updated), result.copied), (["a.mp3"], []))
        self.assertEqual(self.on_usb(), {"a.mp3": NEW})
        self.assertEqual(len(self.run_copy(song).same), 1)

    def test_no_toca_la_copia_modificada_por_fuera(self):
        song = self.original("a.mp3")
        self.run_copy(song)
        self.write(self.usb, "a.mp3", b"puntos de cue de otro programa")
        self.change(song)
        result = self.run_copy(song)
        self.assertEqual(self.targets(result.copied), ["a (2).mp3"])
        self.assertEqual(self.on_usb(), {"a.mp3": b"puntos de cue de otro programa", "a (2).mp3": NEW})
        # La nueva sí es suya: el siguiente cambio la actualiza a ella y no acumula más.
        self.change(song, b"tercera version " * 50)
        third = self.run_copy(song)
        self.assertEqual(self.targets(third.updated), ["a (2).mp3"])
        self.assertEqual(sorted(self.on_usb()), ["a (2).mp3", "a.mp3"])
        self.assertEqual(self.on_usb()["a.mp3"], b"puntos de cue de otro programa")

    def test_no_adopta_un_archivo_que_ya_estaba(self):
        song = self.original("a.mp3")
        self.write(self.usb, "a.mp3", OLD)                       # copiado a mano
        self.assertEqual(len(self.run_copy(song).same), 1)
        self.change(song)
        self.assertEqual(self.targets(self.run_copy(song).copied), ["a (2).mp3"])
        self.assertEqual(self.on_usb()["a.mp3"], OLD)

    def test_copia_compartida_no_se_pisa_si_otro_la_necesita(self):
        one, two = self.original("uno.mp3"), self.original("dos.mp3")
        self.run_copy(one, two)                                  # una sola copia para los dos
        self.change(one)
        for sources in ((one,), (one, two), (two, one)):
            with self.subTest(sources=[s.file_name for s in sources]):
                self.assertTrue(self.run_copy(*sources).ok)
                self.assertEqual(self.on_usb(), {"uno.mp3": OLD, "uno (2).mp3": NEW})

    def test_copia_compartida_no_se_pisa_con_los_dos_en_la_lista(self):
        one, two = self.original("uno.mp3"), self.original("dos.mp3")
        self.run_copy(one, two)
        self.change(one)
        self.assertTrue(self.run_copy(one, two).ok)
        self.assertEqual(self.on_usb(), {"uno.mp3": OLD, "uno (2).mp3": NEW})

    def test_copia_compartida_se_actualiza_si_cambian_todos_igual(self):
        one, two = self.original("uno.mp3"), self.original("dos.mp3")
        self.run_copy(one, two)
        self.change(one)
        self.change(two)
        result = self.run_copy(one, two)
        self.assertEqual(self.targets(result.updated), ["uno.mp3"])
        self.assertEqual(self.on_usb(), {"uno.mp3": NEW})

    def test_no_actualiza_la_copia_que_otro_tema_necesita_tal_como_esta(self):
        song = self.original("a.mp3")
        self.run_copy(song)
        twin = self.original("gemela.mp3", OLD)                  # aún no consta en el registro
        self.change(song)
        result = self.run_copy(song, twin)
        self.assertTrue(result.ok)
        self.assertEqual(self.on_usb(), {"a.mp3": OLD, "a (2).mp3": NEW})
        # Desde ahora «a.mp3» es de la gemela, y cambiar la gemela sí la actualiza.
        self.change(twin, b"gemela nueva " * 30)
        self.assertEqual(self.targets(self.run_copy(twin).updated), ["a.mp3"])

    def test_si_borran_la_copia_se_vuelve_a_hacer_con_su_nombre(self):
        song = self.original("a.mp3")
        self.run_copy(song)
        os.remove(os.path.join(self.usb, "a.mp3"))
        self.change(song)
        self.assertEqual(self.targets(self.run_copy(song).copied), ["a.mp3"])

    def test_con_la_ficha_se_actualiza_aunque_el_original_se_mueva(self):
        old = usb.Source(self.write(self.pc, "a.mp3", OLD), ref="ficha-1")
        self.run_copy(old)
        moved = usb.Source(self.write(self.pc, os.path.join("otra", "renombrado.mp3"), NEW), ref="ficha-1")
        self.assertEqual(self.targets(self.run_copy(moved).updated), ["a.mp3"])

    def test_no_pisa_la_copia_si_cambia_despues_de_planificar(self):
        song = self.original("a.mp3")
        self.run_copy(song)
        self.change(song)
        plan = self.plan(song)
        self.assertEqual([i.status for i in plan.items], [usb.UPDATE])
        self.write(self.usb, "a.mp3", b"alguien lo ha cambiado")
        result = usb.copy(plan)
        self.assertEqual(self.reasons(result), [usb.TARGET_CHANGED])
        self.assertEqual(self.on_usb(), {"a.mp3": b"alguien lo ha cambiado"})

    def test_cancelar_una_actualizacion_deja_la_copia_anterior(self):
        song = self.original("a.mp3")
        self.run_copy(song)
        self.change(song)
        plan = self.plan(song)
        calls = iter([False, True])
        result = usb.copy(plan, cancel=lambda: next(calls, True))
        self.assertTrue(result.cancelled)
        self.assertEqual(self.on_usb(), {"a.mp3": OLD})
        self.assertEqual(self.targets(self.run_copy(song).updated), ["a.mp3"])   # sigue siendo suya


class ReusedCopyTests(Base):
    """Una copia que un original deja de usar sigue sirviendo a otro con ese contenido."""

    def prepare(self):
        """«p.mp3» queda con el contenido antiguo y su original pasa a usar «r.mp3»."""
        other, song = self.original("r.mp3", NEW), self.original("p.mp3", OLD)
        self.run_copy(other)
        self.run_copy(song)
        self.write(self.pc, "p.mp3", NEW)
        return song, self.original("q.mp3", OLD)

    def test_otro_tema_la_aprovecha_en_la_misma_copia(self):
        song, twin = self.prepare()
        for _ in range(3):
            result = self.run_copy(song, twin)
            self.assertEqual((result.copied, result.updated), ([], []))
            self.assertEqual(self.targets(result.same), ["p.mp3", "r.mp3"])
        self.assertEqual(self.targets(self.run_copy(twin).same), ["p.mp3"])
        self.assertEqual(sorted(self.on_usb()), ["p.mp3", "r.mp3"])

    def test_otro_tema_la_aprovecha_mas_tarde(self):
        song, twin = self.prepare()
        self.run_copy(song)
        result = self.run_copy(twin)
        self.assertEqual((result.copied, self.targets(result.same)), ([], ["p.mp3"]))


class FailureTests(Base):
    """Pase lo que pase, ningún archivo a medias se queda con el nombre definitivo."""

    def failing_write(self, after, error, disconnect=False):
        """`open` que falla al escribir el temporal número `after` (desde 0)."""
        real, count = builtins.open, iter(range(1000))
        test = self

        def fake(path, mode="r", *a, **k):
            f = real(path, mode, *a, **k)
            if mode == "xb" and next(count) == after:
                write = f.write

                def broken(chunk):
                    write(chunk[:10])
                    if disconnect:
                        patcher = mock.patch("os.path.isdir", lambda p: False if p == test.usb else True)
                        patcher.start()
                        test.addCleanup(patcher.stop)
                    raise error
                f.write = broken
            return f
        return mock.patch("builtins.open", fake)

    def three(self):
        return [self.original("a.mp3", b"a" * 900), self.original("b.mp3", b"b" * 900),
                self.original("c.mp3", b"c" * 900)]

    def test_disco_lleno_a_mitad_detiene_y_conserva_lo_copiado(self):
        with self.failing_write(1, OSError(errno.ENOSPC, "lleno")):
            result = self.run_copy(*self.three())
        self.assertEqual(result.stopped, usb.NO_SPACE)
        self.assertEqual(self.reasons(result), [usb.NO_SPACE])
        self.assertEqual(self.targets(result.copied), ["a.mp3"])
        self.assertEqual(self.targets(result.pending), ["c.mp3"])
        self.assertEqual(self.on_usb(), {"a.mp3": b"a" * 900})
        self.assertEqual(list(self.registry()), ["a.mp3"])

    def test_sin_hueco_no_se_empieza_el_archivo(self):
        usage = shutil.disk_usage(self.usb)._replace(free=100)
        with mock.patch("shutil.disk_usage", return_value=usage):
            result = self.run_copy(*self.three())
        self.assertEqual((result.stopped, result.copied, len(result.pending)), (usb.NO_SPACE, [], 2))
        self.assertEqual(self.on_usb(), {})

    def test_usb_desconectado_a_mitad(self):
        sources = self.three()
        plan = self.plan(*sources)
        with self.failing_write(1, OSError(errno.EIO, "fuera"), disconnect=True):
            result = usb.copy(plan)
        mock.patch.stopall()
        self.assertEqual(result.stopped, usb.DISCONNECTED)
        self.assertEqual(self.targets(result.pending), ["c.mp3"])
        self.assertNotIn("b.mp3", self.on_usb())
        self.assertNotIn("c.mp3", self.on_usb())

    def test_usb_desconectado_antes_de_copiar(self):
        plan = self.plan(*self.three())
        os.rmdir(self.usb)
        result = usb.copy(plan)
        self.assertEqual((result.stopped, len(result.pending), result.copied), (usb.DISCONNECTED, 3, []))

    def test_un_error_de_escritura_suelto_no_para_a_los_demas(self):
        with self.failing_write(1, OSError(errno.EIO, "sector malo")):
            result = self.run_copy(*self.three())
        self.assertEqual((result.stopped, self.reasons(result)), ("", [usb.WRITE_FAILED]))
        self.assertEqual(sorted(self.on_usb()), ["a.mp3", "c.mp3"])

    def test_lo_escrito_no_coincide(self):
        real = usb._hash_file

        def corrupt(path, cancel=None):
            size, sha = real(path, cancel)
            return (size, "0" * 64) if path.endswith(".tmp") else (size, sha)
        with mock.patch.object(usb, "_hash_file", corrupt):
            result = self.run_copy(self.original("a.mp3"))
        self.assertEqual(self.reasons(result), [usb.BAD_COPY])
        self.assertEqual(self.on_usb(), {})

    def test_el_original_cambia_despues_de_planificar(self):
        song = self.original("a.mp3")
        plan = self.plan(song)
        self.write(self.pc, "a.mp3", NEW)
        result = usb.copy(plan)
        self.assertEqual(self.reasons(result), [usb.SOURCE_CHANGED])
        self.assertEqual(self.on_usb(), {})

    def test_ocupan_el_nombre_despues_de_planificar(self):
        plan = self.plan(self.original("a.mp3"))
        self.write(self.usb, "A.mp3", NEW)
        result = usb.copy(plan)
        self.assertEqual(self.reasons(result), [usb.TARGET_TAKEN])
        self.assertEqual(self.on_usb(), {"A.mp3": NEW})

    def test_si_falla_la_copia_compartida_fallan_los_dos(self):
        with self.failing_write(0, OSError(errno.EIO, "sector malo")):
            result = self.run_copy(self.original("uno.mp3"), self.original("dos.mp3"))
        self.assertEqual(self.reasons(result), [usb.WRITE_FAILED] * 2)
        self.assertEqual((result.same, self.on_usb()), ([], {}))

    def test_cancelar_a_mitad_de_un_archivo(self):
        sources = self.three()
        plan = self.plan(*sources)
        written = []
        with mock.patch.object(usb, "CHUNK", 100):
            result = usb.copy(plan, progress=written.append, cancel=lambda: sum(written) >= 1200)
        self.assertTrue(result.cancelled)
        self.assertEqual(self.targets(result.copied), ["a.mp3"])
        self.assertEqual(self.targets(result.pending), ["b.mp3", "c.mp3"])
        self.assertEqual(self.on_usb(), {"a.mp3": b"a" * 900})

    def test_cancelar_mientras_se_compara(self):
        with self.assertRaises(usb.Cancelled):
            usb.make_plan([self.original("a.mp3")], self.usb, cancel=lambda: True)
        self.assertEqual(os.listdir(self.usb), [])

    def test_un_corte_brusco_no_deja_nada_con_el_nombre_definitivo(self):
        with self.failing_write(0, KeyboardInterrupt()), self.assertRaises(KeyboardInterrupt):
            self.run_copy(self.original("a.mp3"))
        self.assertEqual(self.on_usb(), {})

    def test_solo_borra_sus_propios_temporales(self):
        self.write(self.usb, ".artistos-parte-0123abcd.tmp", b"resto")
        keep = [".artistos-parte-mio.tmp", "grabacion.tmp", "otro.part-1234abcd",
                "x.artistos-parte-0123abcd.tmp"]
        for name in keep:
            self.write(self.usb, name, b"ajeno")
        self.run_copy(self.original("a.mp3"))
        self.assertEqual(sorted(self.on_usb()), sorted(keep + ["a.mp3"]))


class RegistryTests(Base):
    def registry_path(self):
        return os.path.join(self.usb, usb.REGISTRY_NAME)

    def test_no_guarda_las_rutas_del_pc(self):
        self.run_copy(self.original(os.path.join("carpeta-privada", "a.mp3")))
        with open(self.registry_path(), encoding="utf-8") as f:
            text = f.read()
        self.assertNotIn("carpeta-privada", text)
        self.assertNotIn(os.path.basename(self.tmp), text)
        self.assertEqual(list(self.registry()), ["a.mp3"])

    def test_registro_danado_copia_sin_actualizar_ni_pisar(self):
        song = self.original("a.mp3")
        self.run_copy(song)
        for broken in (b"{no es json", b"[]", b'{"format": "otra cosa"}'):
            with self.subTest(broken=broken):
                self.write(self.usb, usb.REGISTRY_NAME, broken)
                self.assertEqual(len(self.run_copy(song).same), 1)
        with open(song.path, "wb") as f:
            f.write(NEW)
        self.assertEqual(self.targets(self.run_copy(song).copied), ["a (2).mp3"])
        self.assertEqual(self.on_usb()["a.mp3"], OLD)

    def test_sin_registro_no_actualiza(self):
        song = self.original("a.mp3")
        self.run_copy(song)
        os.remove(self.registry_path())
        with open(song.path, "wb") as f:
            f.write(NEW)
        self.assertEqual(self.targets(self.run_copy(song).copied), ["a (2).mp3"])

    def test_el_de_una_version_mas_nueva_no_se_toca(self):
        newer = json.dumps({"format": "artistos-usb", "version": 2, "files": []}).encode()
        self.write(self.usb, usb.REGISTRY_NAME, newer)
        result = self.run_copy(self.original("a.mp3"))
        self.assertEqual((self.targets(result.copied), result.registry_saved), (["a.mp3"], False))
        with open(self.registry_path(), "rb") as f:
            self.assertEqual(f.read(), newer)

    def test_un_registro_no_puede_apuntar_fuera_del_destino(self):
        outside = self.write(self.tmp, "fuera.mp3", OLD)
        song = self.original("a.mp3", NEW)
        entries = [{"name": name, "size": len(OLD), "sha256": usb._hash_file(outside)[1],
                    "sources": [song.key]}
                   for name in ("../fuera.mp3", "..\\fuera.mp3", outside, "..", usb.REGISTRY_NAME)]
        self.write(self.usb, usb.REGISTRY_NAME,
                   json.dumps({"format": "artistos-usb", "version": 1, "files": entries}).encode())
        result = self.run_copy(song)
        self.assertEqual((self.targets(result.copied), result.updated), (["a.mp3"], []))
        with open(outside, "rb") as f:
            self.assertEqual(f.read(), OLD)

    def test_entradas_mal_formadas_se_ignoran(self):
        entries = [None, 3, {}, {"name": "x.mp3"}, {"name": "x.mp3", "size": "1", "sha256": "", "sources": ["k"]},
                   {"name": "x.mp3", "size": 1, "sha256": "", "sources": "k"},
                   {"name": "x.mp3", "size": 1, "sha256": "", "sources": [3]}]
        self.write(self.usb, usb.REGISTRY_NAME,
                   json.dumps({"format": "artistos-usb", "version": 1, "files": entries}).encode())
        self.assertTrue(self.run_copy(self.original("a.mp3")).ok)
        self.assertEqual(list(self.registry()), ["a.mp3"])


class RandomOperationsTests(Base):
    """Copias entre cambios al azar (semillas fijas: siempre las mismas secuencias).

    Encontró un fallo que las pruebas escritas a mano no cubrían. Tras cada copia comprueba:
    solo se sobrescribe lo que escribió ArtistOS y seguía igual, no desaparece ningún archivo,
    todo lo pedido está en el destino y repetir la copia no cambia nada.
    """
    NAMES = ["a.mp3", "b.mp3", "A.mp3", "a (2).mp3"]
    CONTENT = [b"uno" * 40, b"dos" * 40, b"tres" * 40, b"cuatro" * 40]
    # Las tres últimas son las que destapaban aquel fallo; las primeras, una muestra general.
    SEEDS, STEPS = (*range(30), 519, 1090, 1754), 14

    def test_secuencias_al_azar(self):
        for seed in self.SEEDS:
            with self.subTest(seed=seed):
                shutil.rmtree(self.pc)
                shutil.rmtree(self.usb)
                os.makedirs(self.usb)
                self.run_sequence(random.Random(seed))

    def usb_files(self):
        return sorted(n for n in os.listdir(self.usb) if n != usb.REGISTRY_NAME)

    def run_sequence(self, rnd):
        songs = [self.original(os.path.join(str(i), rnd.choice(self.NAMES)), rnd.choice(self.CONTENT))
                 for i in range(4)]
        ours = {}                                  # nombre -> contenido que dejó ArtistOS
        for step in range(self.STEPS):
            action = rnd.choice(["copy", "copy", "copy", "change", "foreign", "delete", "drop"])
            if action == "change":
                with open(rnd.choice(songs).path, "wb") as f:
                    f.write(rnd.choice(self.CONTENT))
            elif action == "foreign":
                name = rnd.choice(self.usb_files() or self.NAMES)
                self.write(self.usb, name, b"ajeno-%d" % rnd.randrange(10 ** 6))
                ours.pop(name, None)
            elif action == "delete" and self.usb_files():
                name = rnd.choice(self.usb_files())
                os.remove(os.path.join(self.usb, name))
                ours.pop(name, None)
            elif action == "drop" and os.path.exists(os.path.join(self.usb, usb.REGISTRY_NAME)):
                os.remove(os.path.join(self.usb, usb.REGISTRY_NAME))
            elif action == "copy":
                chosen = rnd.sample(songs, rnd.randint(1, 4))
                before = self.on_usb()
                result = self.run_copy(*chosen)
                after = self.on_usb()
                self.assertTrue(result.ok, (step, result.failed))
                for name, data in before.items():
                    self.assertIn(name, after, (step, "ha desaparecido"))
                    if after[name] != data:
                        self.assertEqual(ours.get(name), data, (step, name, "pisa un archivo ajeno"))
                ours.update({i.target: after[i.target] for i in result.copied + result.updated})
                for song in chosen:
                    with open(song.path, "rb") as f:
                        self.assertIn(f.read(), after.values(), (step, "falta en el destino"))
                again = self.run_copy(*chosen)
                self.assertEqual((again.copied, again.updated, self.on_usb()), ([], [], after),
                                 (step, "repetir cambia el destino"))


class QuickCheckTests(Base):
    def test_estados_sin_leer_ningun_archivo(self):
        songs = [self.original("falta.mp3"), self.original("quiza.mp3"), self.original("otro.mp3"),
                 usb.Source(None, "perdido.mp3")]
        self.write(self.usb, "quiza.mp3", b"z" * len(OLD))        # mismo tamaño, sin comparar
        self.write(self.usb, "otro.mp3", b"corto")
        with mock.patch.object(usb, "_hash_file", side_effect=AssertionError("no debe leer")):
            items = usb.quick_check(songs, self.usb)
        self.assertEqual([i.status for i in items],
                         [usb.NEW, usb.UNCHECKED, usb.OCCUPIED, usb.MISSING])

    def test_nunca_dice_que_esta_copiado(self):
        song = self.original("a.mp3")
        self.run_copy(song)
        self.assertEqual([i.status for i in usb.quick_check([song], self.usb)], [usb.UNCHECKED])


if __name__ == "__main__":
    unittest.main(verbosity=2)
