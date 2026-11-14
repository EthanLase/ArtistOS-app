"""
Registro de errores de ArtistOS.

- Un único archivo rotativo, logs/artistos.log, en la carpeta de datos de la app
  (almacenamiento privado en Android; junto al proyecto en escritorio).
- Solo librería estándar y sin importar otros módulos de la app: así cualquier módulo,
  incluido data_store, puede usarlo sin importaciones circulares.
- Hasta que main.py llama a setup() no se escribe nada: las pruebas no crean archivos.
- Nivel por defecto INFO. Los fallos de refresco de pantalla van a DEBUG para no llenar
  el archivo; se activan con la variable de entorno ARTISTOS_LOG_LEVEL=DEBUG.
"""
import os
import sys
import logging
import threading
from logging.handlers import RotatingFileHandler

ROOT = "artistos"
APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOG_DIR = os.path.join(os.getenv("FLET_APP_STORAGE_DATA") or APP_DIR, "logs")
LOG_FILE = os.path.join(LOG_DIR, "artistos.log")
MAX_BYTES = 512 * 1024   # medio MB por archivo...
BACKUPS = 2              # ...y dos copias antiguas: 1,5 MB como mucho

# Sin esto, un aviso emitido antes de setup() acabaría impreso en la consola.
logging.getLogger(ROOT).addHandler(logging.NullHandler())

_ready = False


def get_logger(name):
    """Logger de un módulo: get_logger("player") -> artistos.player."""
    return logging.getLogger(f"{ROOT}.{name}")


def setup(level=None):
    """Activa la escritura a archivo. Devuelve la ruta del log, o None si no se puede escribir.

    Se puede llamar varias veces; solo la primera hace algo. Nunca lanza excepciones:
    un fallo del registro no debe impedir que arranque la app.
    """
    global _ready
    if _ready:
        return LOG_FILE
    root = logging.getLogger(ROOT)
    wanted = str(level or os.getenv("ARTISTOS_LOG_LEVEL") or "INFO").upper()
    num = getattr(logging, wanted, None)
    root.setLevel(num if isinstance(num, int) else logging.INFO)
    root.propagate = False
    try:
        os.makedirs(LOG_DIR, exist_ok=True)
        handler = RotatingFileHandler(LOG_FILE, maxBytes=MAX_BYTES, backupCount=BACKUPS,
                                      encoding="utf-8", delay=True)
    except OSError:
        return None
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root.addHandler(handler)
    _install_hooks()
    _ready = True
    return LOG_FILE


def _install_hooks():
    """Anota también las excepciones que nadie captura (hilo principal y resto de hilos).

    Después llama al gestor que hubiera antes, así que el comportamiento no cambia:
    solo queda además una copia en el archivo.
    """
    log = get_logger("uncaught")
    prev_main, prev_thread = sys.excepthook, threading.excepthook

    def on_main(exc_type, exc, tb):
        if not issubclass(exc_type, KeyboardInterrupt):
            log.critical("Excepción no capturada", exc_info=(exc_type, exc, tb))
        prev_main(exc_type, exc, tb)

    def on_thread(args):
        if args.exc_type is not SystemExit:
            log.critical("Excepción no capturada en el hilo %s", getattr(args.thread, "name", "?"),
                         exc_info=(args.exc_type, args.exc_value, args.exc_traceback))
        prev_thread(args)

    sys.excepthook, threading.excepthook = on_main, on_thread
