"""
El catálogo de LaSelecta en SQLite (ADR 0014, tarea 6 del backlog de LaSelecta).

- Un archivo, `artist_os_catalog.db`, en la carpeta de datos (`ds.BASE_DIR`). **Solo este módulo lo
  abre**, como solo `data_store` abre el JSON.
- Versión del esquema en el propio archivo (`PRAGMA user_version`). Las migraciones de `_MIGRATIONS`
  (`{versión_de_origen: función(conexión)}`) se aplican en orden y **todas en una sola transacción**:
  si una falla, el archivo queda exactamente como estaba. Antes de migrar un catálogo que ya tenía
  datos se copia a `catalog_backups/artist_os_catalog.vN.db`; si la copia falla, no se migra.
- Un catálogo de una versión **más nueva** que la app no se migra ni se escribe: se abre solo para
  leer (`PRAGMA query_only`) y se anota en el registro.
- **Una conexión por hilo** (`connection()`), en modo WAL y con espera de 10 s si otro hilo escribe:
  es lo que se probó en la tarea 4. `close_all()` las cierra todas (al salir y en las pruebas).
- **Nube:** si la carpeta de datos está dentro de OneDrive, Dropbox, Google Drive o iCloud, la base
  y sus archivos auxiliares (`-wal`, `-shm`) pueden copiarse a medias mientras están abiertos.
  `cloud_service()` dice cuál es (o None) y al abrir se anota un aviso; no se bloquea nada.
- Ni el catálogo, ni sus auxiliares, ni sus copias se versionan ni se empaquetan (`.gitignore` y
  `tool.flet.app.exclude`). `flet build` 0.25.0 solo excluye rutas exactas, sin comodines: por eso
  las copias van en una carpeta propia.

Usa solo funciones de SQLite anteriores a la 3.45 (la del APK probado).
"""
import os
import sqlite3
import threading

from modules import applog
from modules import data_store as ds

_log = applog.get_logger("catalog")

DB_NAME = "artist_os_catalog.db"
BACKUP_DIR_NAME = "catalog_backups"
# Lo que SQLite deja junto a la base mientras trabaja.
AUX_SUFFIXES = ("-wal", "-shm", "-journal")
BUSY_TIMEOUT = 10

SCHEMA_VERSION = 1


def _create_v1(conn):
    """Versión 1: solo la tabla de datos generales. Las fichas, carpetas y tracklists llegan en sus tareas."""
    conn.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    conn.execute("INSERT INTO meta (key, value) VALUES ('created_at', strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))")


_MIGRATIONS = {0: _create_v1}

_lock = threading.Lock()
_local = threading.local()
_open = []                 # todas las conexiones abiertas, para close_all
_state = {"ready_for": None, "read_only": False, "gen": 0}   # gen: cambia al cerrar o cambiar de archivo


def path():
    return os.path.join(ds.BASE_DIR, DB_NAME)


def backup_dir():
    return os.path.join(ds.BASE_DIR, BACKUP_DIR_NAME)


# ------------------------------------------------------------------ nube

# Nombre de una carpeta de la ruta → servicio. Se comparan sin mayúsculas.
_CLOUD_FOLDERS = {
    "onedrive": "OneDrive",
    "dropbox": "Dropbox",
    "google drive": "Google Drive",
    "googledrive": "Google Drive",
    "my drive": "Google Drive",
    "mi unidad": "Google Drive",
    "icloud drive": "iCloud",
    "iclouddrive": "iCloud",
    "mobile documents": "iCloud",
}


def cloud_service(folder=None):
    """El servicio en la nube que sincroniza la carpeta (por defecto, la de datos), o None.

    Se decide por la ruta: una carpeta de la ruta con el nombre de un servicio («OneDrive - Empresa»
    también cuenta) o la carpeta que indica la variable OneDrive de Windows.
    """
    folder = os.path.normcase(os.path.abspath(folder or ds.BASE_DIR))
    for var in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial"):
        root = os.environ.get(var)
        if root:
            root = os.path.normcase(os.path.abspath(root))
            if folder == root or folder.startswith(root.rstrip("\\/") + os.sep):
                return "OneDrive"
    for part in folder.replace("\\", "/").split("/"):
        name = part.strip().lower()
        if name in _CLOUD_FOLDERS:
            return _CLOUD_FOLDERS[name]
        if name.startswith("onedrive -"):
            return "OneDrive"
    return None


# ------------------------------------------------------------------ apertura y migraciones

def _connect():
    conn = sqlite3.connect(path(), timeout=BUSY_TIMEOUT, isolation_level=None, check_same_thread=False)
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
    except Exception:
        conn.close()
        raise
    return conn


def _version(conn):
    return conn.execute("PRAGMA user_version").fetchone()[0]


def _has_tables(conn):
    return conn.execute("SELECT count(*) FROM sqlite_master").fetchone()[0] > 0


def _backup(conn, version):
    """Copia completa (también lo que haya en el -wal) antes de migrar. Si falla, lanza."""
    os.makedirs(backup_dir(), exist_ok=True)
    target = os.path.join(backup_dir(), f"artist_os_catalog.v{version}.db")
    tmp = target + ".tmp"
    dest = sqlite3.connect(tmp)
    try:
        conn.backup(dest)
    finally:
        dest.close()
    os.replace(tmp, target)
    return target


def _remove_new_file():
    for name in (path(),) + tuple(path() + s for s in AUX_SUFFIXES):
        try:
            os.remove(name)
        except FileNotFoundError:
            pass
        except OSError:
            _log.warning("No se pudo borrar %s", name, exc_info=True)


def _prepare():
    """Abre el catálogo por primera vez en esta sesión y lo lleva a SCHEMA_VERSION."""
    existed = os.path.exists(path())
    os.makedirs(ds.BASE_DIR, exist_ok=True)
    service = cloud_service()
    if service:
        _log.warning("La carpeta de datos %s está en %s: sincronizarla mientras la app está abierta "
                     "puede estropear el catálogo", ds.BASE_DIR, service)
    conn = _connect()
    try:
        version = _version(conn)
        if version > SCHEMA_VERSION:
            _log.warning("El catálogo es de la versión de esquema %s y esta app solo conoce la %s: "
                         "se abre solo para leer", version, SCHEMA_VERSION)
            _state["read_only"] = True
            return
        _state["read_only"] = False
        pending = [v for v in range(version, SCHEMA_VERSION) if v in _MIGRATIONS]
        if not pending:
            return
        if existed and (version > 0 or _has_tables(conn)):
            target = _backup(conn, version)
            _log.info("Copia del catálogo antes de migrar: %s", target)
        conn.execute("BEGIN IMMEDIATE")
        try:
            for v in pending:
                _MIGRATIONS[v](conn)
            conn.execute(f"PRAGMA user_version = {int(SCHEMA_VERSION)}")
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        _log.info("Catálogo migrado de la versión de esquema %s a la %s", version, SCHEMA_VERSION)
    except BaseException:
        conn.close()
        if not existed:
            _remove_new_file()
        raise
    conn.close()


def connection():
    """La conexión de este hilo, abriendo y migrando el catálogo la primera vez.

    En autocommit: para escribir varias cosas juntas, usar `with transaction(conn):`.
    """
    with _lock:
        if _state["ready_for"] != path():
            _prepare()
            _state["ready_for"] = path()
            _state["gen"] += 1
        conn = getattr(_local, "conn", None)
        if conn is not None and getattr(_local, "gen", None) == _state["gen"]:
            return conn
        conn = _connect()
        if _state["read_only"]:
            conn.execute("PRAGMA query_only=ON")
        _local.conn, _local.gen = conn, _state["gen"]
        _open.append(conn)
        return conn


class transaction:
    """`with transaction(conn):` agrupa escrituras: todo o nada."""

    def __init__(self, conn):
        self.conn = conn

    def __enter__(self):
        self.conn.execute("BEGIN IMMEDIATE")
        return self.conn

    def __exit__(self, kind, value, tb):
        self.conn.execute("COMMIT" if kind is None else "ROLLBACK")
        return False


def is_read_only():
    """True si el catálogo es de una versión más nueva que la app (no se debe escribir)."""
    connection()
    return _state["read_only"]


def close_all():
    """Cierra todas las conexiones y olvida el estado (la siguiente llamada vuelve a abrir)."""
    with _lock:
        while _open:
            conn = _open.pop()
            try:
                conn.close()
            except Exception:
                _log.debug("No se pudo cerrar una conexión del catálogo", exc_info=True)
        _state.update(ready_for=None, read_only=False)
