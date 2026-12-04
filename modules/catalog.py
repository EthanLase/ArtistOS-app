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
- **Exportar e importar** (tarea 7): el archivo exportado es una copia de la propia base, así que
  cualquier tabla nueva viaja sin tocar este código. Importar valida una copia temporal
  (`integrity_check`, versión y forma de las tablas; una versión anterior se migra en esa copia) y
  solo entonces sustituye el catálogo entero, de una vez y dentro de SQLite, tras guardar el actual
  en `catalog_backups/artist_os_catalog.import-AAAAMMDD-HHMMSS.db` (se conservan las últimas).

Usa solo funciones de SQLite anteriores a la 3.45 (la del APK probado).
"""
import datetime
import os
import shutil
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


def _copy_db(conn, target):
    """Copia coherente de la base de `conn` en `target` (también lo que haya en el -wal).

    Se escribe en `target.tmp` y se renombra al final: si falla, `target` no cambia. La copia queda en
    modo de diario normal, en un solo archivo, sin `-wal` ni `-shm` al lado.
    """
    tmp = target + ".tmp"
    if os.path.exists(tmp):
        os.remove(tmp)
    dest = sqlite3.connect(tmp)
    try:
        conn.backup(dest)
        dest.execute("PRAGMA journal_mode=DELETE")
    finally:
        dest.close()
    os.replace(tmp, target)
    return target


def _backup(conn, version):
    """Copia completa antes de migrar. Si falla, lanza."""
    os.makedirs(backup_dir(), exist_ok=True)
    return _copy_db(conn, os.path.join(backup_dir(), f"artist_os_catalog.v{version}.db"))


def _remove_new_file():
    for name in (path(),) + tuple(path() + s for s in AUX_SUFFIXES):
        try:
            os.remove(name)
        except FileNotFoundError:
            pass
        except OSError:
            _log.warning("No se pudo borrar %s", name, exc_info=True)


def _pending(version):
    return [v for v in range(version, SCHEMA_VERSION) if v in _MIGRATIONS]


def _apply_migrations(conn, pending):
    """Aplica las migraciones `pending` y fija SCHEMA_VERSION, todo en una transacción."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        for v in pending:
            _MIGRATIONS[v](conn)
        conn.execute(f"PRAGMA user_version = {int(SCHEMA_VERSION)}")
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise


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
        pending = _pending(version)
        if not pending:
            return
        if existed and (version > 0 or _has_tables(conn)):
            target = _backup(conn, version)
            _log.info("Copia del catálogo antes de migrar: %s", target)
        _apply_migrations(conn, pending)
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


# ------------------------------------------------------------------ copia, exportación e importación

EXPORT_EXT = "db"
IMPORT_BACKUP_PREFIX = "artist_os_catalog.import-"
IMPORT_BACKUPS_KEPT = 5
_SQLITE_HEADER = b"SQLite format 3\x00"

_io_lock = threading.Lock()     # una exportación o importación cada vez


class CatalogFileError(ValueError):
    """Un archivo que no se puede exportar o importar. `reason` dice por qué, para el texto en pantalla:

    - unreadable: no se puede leer.
    - damaged: no es una base SQLite o está dañada.
    - not_catalog: es una base SQLite, pero no un catálogo de ArtistOS.
    - newer: es de una versión de esquema más nueva que la app.
    - migration_failed: es de una versión anterior y no se pudo poner al día.
    - read_only: el catálogo actual es de una versión más nueva que la app; no se sustituye.
    - same_file: es el propio catálogo.
    """

    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


def _is_live_file(file):
    file = os.path.normcase(os.path.abspath(file))
    return any(file == os.path.normcase(os.path.abspath(name))
               for name in (path(),) + tuple(path() + s for s in AUX_SUFFIXES))


def _remove_db_file(file):
    for name in (file,) + tuple(file + s for s in AUX_SUFFIXES):
        try:
            os.remove(name)
        except FileNotFoundError:
            pass
        except OSError:
            _log.warning("No se pudo borrar %s", name, exc_info=True)


def _shape(conn):
    """{tabla: (columnas…)} de una base, sin las tablas internas de SQLite."""
    tables = [r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
    return {name: tuple(r[1] for r in conn.execute('PRAGMA table_info("%s")' % name.replace('"', '""')))
            for name in tables}


def _expected_shape(version):
    """La forma que tiene un catálogo de la versión `version`, creándolo en memoria."""
    mem = sqlite3.connect(":memory:", isolation_level=None)
    try:
        for v in range(version):
            if v in _MIGRATIONS:
                _MIGRATIONS[v](mem)
        return _shape(mem)
    finally:
        mem.close()


def backup_to(target):
    """Copia coherente del catálogo en `target` (un archivo; se sustituye si existe). Devuelve la ruta."""
    if _is_live_file(target):
        raise CatalogFileError("same_file")
    return _copy_db(connection(), target)


def export_to(target):
    """Exporta el catálogo a `target`, añadiendo `.db` si no lo lleva. Devuelve la ruta escrita."""
    if not target.lower().endswith("." + EXPORT_EXT):
        target = f"{target}.{EXPORT_EXT}"
    with _io_lock:
        target = backup_to(target)
    _log.info("Catálogo exportado a %s", target)
    return target


def _validated_copy(src):
    """Copia `src` a una carpeta temporal, la comprueba y la lleva a SCHEMA_VERSION.

    Devuelve la ruta de la copia (que hay que borrar después). Si algo falla, lanza CatalogFileError
    sin haber tocado `src` ni el catálogo.
    """
    if not os.path.isfile(src):
        raise CatalogFileError("unreadable")
    if _is_live_file(src):
        raise CatalogFileError("same_file")
    try:
        with open(src, "rb") as f:
            head = f.read(len(_SQLITE_HEADER))
    except OSError as ex:
        raise CatalogFileError("unreadable") from ex
    if head != _SQLITE_HEADER:
        raise CatalogFileError("damaged")
    os.makedirs(backup_dir(), exist_ok=True)
    tmp = os.path.join(backup_dir(), "import.tmp")
    _remove_db_file(tmp)
    try:
        try:
            shutil.copyfile(src, tmp)
        except OSError as ex:
            raise CatalogFileError("unreadable") from ex
        conn = sqlite3.connect(tmp, isolation_level=None)
        try:
            try:
                ok = conn.execute("PRAGMA integrity_check").fetchone()[0]
                conn.execute("PRAGMA journal_mode=DELETE")
                version = _version(conn)
                shape = _shape(conn)
            except sqlite3.DatabaseError as ex:
                raise CatalogFileError("damaged") from ex
            if ok != "ok":
                raise CatalogFileError("damaged")
            if version > SCHEMA_VERSION:
                raise CatalogFileError("newer")
            if version < 1 or shape != _expected_shape(version):
                raise CatalogFileError("not_catalog")
            pending = _pending(version)
            if pending:
                try:
                    _apply_migrations(conn, pending)
                except Exception as ex:
                    _log.warning("No se pudo poner al día el catálogo importado (versión %s)", version,
                                 exc_info=True)
                    raise CatalogFileError("migration_failed") from ex
        finally:
            conn.close()
    except BaseException:
        _remove_db_file(tmp)
        raise
    return tmp


def check_file(src):
    """Comprueba que `src` se puede importar, sin tocar nada. Lanza CatalogFileError si no."""
    with _io_lock:
        _remove_db_file(_validated_copy(src))


def _import_backup_target():
    stamp = f"{datetime.datetime.now():%Y%m%d-%H%M%S}"
    target = os.path.join(backup_dir(), f"{IMPORT_BACKUP_PREFIX}{stamp}.db")
    n = 1
    while os.path.exists(target):
        n += 1
        target = os.path.join(backup_dir(), f"{IMPORT_BACKUP_PREFIX}{stamp}-{n}.db")
    return target


def _prune_import_backups():
    folder = backup_dir()
    try:
        names = [n for n in os.listdir(folder) if n.startswith(IMPORT_BACKUP_PREFIX) and n.endswith(".db")]
        names.sort(key=lambda n: (os.path.getmtime(os.path.join(folder, n)), n))
    except OSError:
        _log.warning("No se pudieron revisar las copias del catálogo en %s", folder, exc_info=True)
        return
    for name in names[:-IMPORT_BACKUPS_KEPT]:
        try:
            os.remove(os.path.join(folder, name))
        except OSError:
            _log.warning("No se pudo borrar la copia antigua %s", name, exc_info=True)


def import_from(src):
    """Sustituye el catálogo entero por el de `src`, después de comprobarlo.

    Antes guarda el actual en `catalog_backups/` y devuelve la ruta de esa copia. Si el archivo no sirve,
    lanza CatalogFileError; si falla la copia o la sustitución, relanza el error. En los dos casos el
    catálogo queda como estaba.
    """
    with _io_lock:
        if is_read_only():
            raise CatalogFileError("read_only")
        tmp = _validated_copy(src)
        try:
            conn = connection()
            backup = _copy_db(conn, _import_backup_target())
            incoming = sqlite3.connect(tmp, isolation_level=None)
            try:
                size = conn.execute("PRAGMA page_size").fetchone()[0]
                if incoming.execute("PRAGMA page_size").fetchone()[0] != size:
                    # En modo WAL la copia solo entra si las páginas miden lo mismo
                    incoming.execute(f"PRAGMA page_size = {int(size)}")
                    incoming.execute("VACUUM")
                incoming.backup(conn)       # de una vez: si falla, el catálogo no cambia
            finally:
                incoming.close()
        finally:
            _remove_db_file(tmp)
    _prune_import_backups()
    _log.info("Catálogo importado de %s; copia del anterior en %s", src, backup)
    return backup
