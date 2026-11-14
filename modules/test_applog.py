"""Pruebas del registro de errores. Escriben solo en una carpeta temporal."""
import logging
import os
import sys
import tempfile
import threading
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from modules import applog  # noqa: E402


class AppLogTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self._saved = (applog.LOG_DIR, applog.LOG_FILE, sys.excepthook, threading.excepthook)
        applog.LOG_DIR = os.path.join(self.tmp, "logs")
        applog.LOG_FILE = os.path.join(applog.LOG_DIR, "artistos.log")
        applog._ready = False

    def tearDown(self):
        root = logging.getLogger(applog.ROOT)
        for h in list(root.handlers):
            if not isinstance(h, logging.NullHandler):
                root.removeHandler(h)
                h.close()
        applog.LOG_DIR, applog.LOG_FILE, sys.excepthook, threading.excepthook = self._saved
        applog._ready = False

    def read(self):
        for h in logging.getLogger(applog.ROOT).handlers:
            h.flush()
        if not os.path.exists(applog.LOG_FILE):
            return ""
        with open(applog.LOG_FILE, encoding="utf-8") as f:
            return f.read()

    def test_sin_setup_no_se_crea_ningun_archivo(self):
        applog.get_logger("x").warning("aviso antes de setup")
        self.assertFalse(os.path.exists(applog.LOG_DIR))

    def test_warning_con_traza_llega_al_archivo(self):
        self.assertEqual(applog.setup(), applog.LOG_FILE)
        try:
            raise ValueError("fallo de prueba ñ")
        except ValueError:
            applog.get_logger("player").warning("No se pudo %s", "algo", exc_info=True)
        text = self.read()
        self.assertIn("WARNING artistos.player: No se pudo algo", text)
        self.assertIn("ValueError: fallo de prueba ñ", text)

    def test_debug_no_se_escribe_por_defecto(self):
        applog.setup()
        applog.get_logger("x").debug("ruido de refresco")
        applog.get_logger("x").info("visible")
        text = self.read()
        self.assertNotIn("ruido de refresco", text)
        self.assertIn("visible", text)

    def test_nivel_debug_si_se_pide(self):
        applog.setup(level="debug")
        applog.get_logger("x").debug("detalle")
        self.assertIn("detalle", self.read())

    def test_nivel_desconocido_cae_en_info(self):
        applog.setup(level="no-existe")
        self.assertEqual(logging.getLogger(applog.ROOT).level, logging.INFO)

    def test_setup_repetido_no_duplica_lineas(self):
        applog.setup()
        applog.setup()
        applog.get_logger("x").warning("una sola vez")
        self.assertEqual(self.read().count("una sola vez"), 1)

    def test_carpeta_no_escribible_no_lanza(self):
        blocker = os.path.join(self.tmp, "archivo")
        with open(blocker, "w") as f:
            f.write("x")
        applog.LOG_DIR = os.path.join(blocker, "logs")  # un archivo no puede contener carpetas
        applog.LOG_FILE = os.path.join(applog.LOG_DIR, "artistos.log")
        self.assertIsNone(applog.setup())
        applog.get_logger("x").warning("no debe romper")

    def test_excepcion_no_capturada_en_un_hilo_queda_anotada(self):
        seen = []
        threading.excepthook = lambda args: seen.append(args.exc_type)  # gestor previo, silencioso
        applog.setup()

        def boom():
            raise RuntimeError("hilo roto")

        t = threading.Thread(target=boom, name="hilo-prueba")
        t.start()
        t.join()
        text = self.read()
        self.assertIn("CRITICAL artistos.uncaught", text)
        self.assertIn("hilo-prueba", text)
        self.assertIn("RuntimeError: hilo roto", text)
        self.assertEqual(seen, [RuntimeError])  # el gestor anterior se sigue llamando

    def test_el_archivo_rota_al_llegar_al_limite(self):
        saved = applog.MAX_BYTES
        applog.MAX_BYTES = 2000
        try:
            applog.setup()
            log = applog.get_logger("x")
            for i in range(200):
                log.warning("línea de relleno número %d", i)
        finally:
            applog.MAX_BYTES = saved
        files = sorted(os.listdir(applog.LOG_DIR))
        self.assertIn("artistos.log", files)
        self.assertLessEqual(len(files), 1 + applog.BACKUPS)
        self.assertGreater(len(files), 1)


if __name__ == "__main__":
    unittest.main()
