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
import json
import os
import shutil
import sqlite3
import threading
import uuid

from modules import applog
from modules import data_store as ds

_log = applog.get_logger("catalog")

DB_NAME = "artist_os_catalog.db"
BACKUP_DIR_NAME = "catalog_backups"
# Lo que SQLite deja junto a la base mientras trabaja.
AUX_SUFFIXES = ("-wal", "-shm", "-journal")
BUSY_TIMEOUT = 10

SCHEMA_VERSION = 6


def _create_v1(conn):
    """Versión 1: solo la tabla de datos generales. Las fichas, carpetas y tracklists llegan en sus tareas."""
    conn.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    conn.execute("INSERT INTO meta (key, value) VALUES ('created_at', strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))")


def _create_v2(conn):
    """Versión 2 (tarea 8): carpetas y fichas.

    - `path_key` es la ruta normalizada con la que se compara (en Windows, sin mayúsculas); `path`, la
      que se enseña.
    - `size` y `mtime_ns` deciden si un archivo ha cambiado desde el último escaneo.
    - `fingerprint` es NULL si no se pudo calcular (solo enlace manual); `fp_version`, la versión del
      método con que se calculó (`fingerprint.METHOD_VERSION`).
    - `manual_fields`: lista JSON de los campos que el usuario cambió a mano; un escaneo no los pisa.
    - `missing`: 1 si el archivo (o la carpeta entera) no apareció en el último escaneo completo.
    """
    conn.execute("""CREATE TABLE folders (
        id INTEGER PRIMARY KEY,
        path TEXT NOT NULL,
        path_key TEXT NOT NULL UNIQUE,
        missing INTEGER NOT NULL DEFAULT 0,
        added_at TEXT NOT NULL,
        scanned_at TEXT)""")
    conn.execute("""CREATE TABLE tracks (
        id TEXT PRIMARY KEY,
        folder_id INTEGER NOT NULL REFERENCES folders(id) ON DELETE CASCADE,
        path TEXT NOT NULL,
        path_key TEXT NOT NULL UNIQUE,
        size INTEGER NOT NULL DEFAULT 0,
        mtime_ns INTEGER NOT NULL DEFAULT 0,
        fingerprint TEXT,
        fp_version INTEGER,
        title TEXT NOT NULL DEFAULT '',
        artist TEXT NOT NULL DEFAULT '',
        album TEXT NOT NULL DEFAULT '',
        genre TEXT NOT NULL DEFAULT '',
        bpm INTEGER,
        musical_key TEXT NOT NULL DEFAULT '',
        duration REAL NOT NULL DEFAULT 0,
        manual_fields TEXT NOT NULL DEFAULT '[]',
        missing INTEGER NOT NULL DEFAULT 0,
        added_at TEXT NOT NULL,
        changed_at TEXT NOT NULL)""")
    conn.execute("CREATE INDEX tracks_folder ON tracks (folder_id)")
    conn.execute("CREATE INDEX tracks_fingerprint ON tracks (fingerprint)")


def _create_v3(conn):
    """Versión 3 (tarea 10): tracklists y lo que se trae del JSON.

    - `playlists.id` es el del JSON (`pl_…`) para las importadas, así el registro que Gig Sync deja en
      el USB las sigue reconociendo; las nuevas llevarán un UUID.
    - Una entrada apunta a una ficha (`track_id`) y guarda además la ruta y los datos que tenía al
      añadirse. Si la ficha desaparece (se quita su carpeta), la entrada no se pierde: queda sin ficha
      y se vuelve a enlazar por la ruta (`path_key`) al escanear, o a mano.
    - `legacy_analysis`: el análisis del JSON cuyo archivo aún no tenía ficha. Se aplica al escanear y
      la fila se borra.
    """
    conn.execute("""CREATE TABLE playlists (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        position INTEGER NOT NULL,
        added_at TEXT NOT NULL,
        changed_at TEXT NOT NULL)""")
    conn.execute("""CREATE TABLE playlist_entries (
        playlist_id TEXT NOT NULL REFERENCES playlists(id) ON DELETE CASCADE,
        position INTEGER NOT NULL,
        track_id TEXT REFERENCES tracks(id) ON DELETE SET NULL,
        path TEXT NOT NULL,
        path_key TEXT NOT NULL,
        title TEXT NOT NULL DEFAULT '',
        artist TEXT NOT NULL DEFAULT '',
        album TEXT NOT NULL DEFAULT '',
        genre TEXT NOT NULL DEFAULT '',
        bpm INTEGER,
        musical_key TEXT NOT NULL DEFAULT '',
        duration REAL NOT NULL DEFAULT 0,
        PRIMARY KEY (playlist_id, position))""")
    conn.execute("CREATE INDEX entries_track ON playlist_entries (track_id)")
    conn.execute("CREATE INDEX entries_path ON playlist_entries (path_key)")
    conn.execute("""CREATE TABLE legacy_analysis (
        path_key TEXT PRIMARY KEY,
        path TEXT NOT NULL,
        bpm INTEGER,
        musical_key TEXT NOT NULL DEFAULT '',
        duration REAL NOT NULL DEFAULT 0)""")


# Los tipos iniciales (ADR 0013), por su marca interna. La marca no cambia al renombrarlos: es como la app sabe
# cuál es «Beat» aunque el usuario lo haya llamado de otra manera.
BUILTIN_TYPES = ("beat", "own_song", "dj_music", "sample")


def _create_v4(conn):
    """Versión 4 (tarea 12): tipos y etiquetas.

    - `types.builtin` es la marca de un tipo inicial (`BUILTIN_TYPES`) o NULL en los que crea el usuario.
      `name` vacío en un tipo inicial = su nombre de siempre, traducido por la interfaz; renombrarlo solo
      cambia `name`.
    - `tracks.type_id` solo cuenta si el usuario eligió el tipo a mano (`"type"` en `manual_fields`; NULL
      ahí es «sin tipo» a propósito). Si no, la ficha tiene el tipo por defecto de su carpeta
      (`folders.default_type_id`). Así un reescaneo no puede deshacer lo elegido a mano.
    - `tags.name_key` es el nombre normalizado (sin mayúsculas ni tildes): no puede haber dos etiquetas
      que solo se diferencien en eso.
    """
    conn.execute("""CREATE TABLE types (
        id INTEGER PRIMARY KEY,
        builtin TEXT UNIQUE,
        name TEXT NOT NULL DEFAULT '',
        position INTEGER NOT NULL,
        added_at TEXT NOT NULL,
        changed_at TEXT NOT NULL)""")
    conn.executemany(
        "INSERT INTO types (builtin, position, added_at, changed_at) "
        "VALUES (?, ?, strftime('%Y-%m-%dT%H:%M:%SZ', 'now'), strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))",
        [(b, i) for i, b in enumerate(BUILTIN_TYPES)])
    conn.execute("ALTER TABLE tracks ADD COLUMN type_id INTEGER REFERENCES types(id) ON DELETE SET NULL")
    conn.execute("ALTER TABLE folders ADD COLUMN default_type_id INTEGER REFERENCES types(id) ON DELETE SET NULL")
    conn.execute("""CREATE TABLE tags (
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL,
        name_key TEXT NOT NULL UNIQUE,
        added_at TEXT NOT NULL)""")
    conn.execute("""CREATE TABLE track_tags (
        track_id TEXT NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
        tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
        PRIMARY KEY (track_id, tag_id))""")
    conn.execute("CREATE INDEX track_tags_tag ON track_tags (tag_id)")


# Tipos de licencia de la ficha (tarea 16, ADR 0017). Se guarda la clave; la interfaz la traduce. "" = sin indicar.
LICENSE_TYPES = ("own", "exclusive", "lease", "free_credit", "non_commercial", "royalty_free", "commission", "other")
# Origen y licencia: los escribe el usuario, ningún escaneo los toca y nunca se escriben en los archivos.
LICENSE_FIELDS = ("origin", "license_type", "license_notes", "license_file", "license_url")


def _create_v5(conn):
    """Versión 5 (tarea 16): origen y licencia de cada ficha (ADR 0017).

    - Cinco columnas de texto, `''` por defecto: todas opcionales, y las fichas que ya había quedan sin indicar.
    - `license_type` es una clave de LICENSE_TYPES; `license_file`, la ruta de un archivo de este dispositivo (el
      catálogo no se sincroniza, ADR 0015); `license_url`, un enlace http(s).
    """
    for name in LICENSE_FIELDS:
        conn.execute(f"ALTER TABLE tracks ADD COLUMN {name} TEXT NOT NULL DEFAULT ''")


# Fuentes de samples y sus usos (tarea 17, ADR 0017). Todo texto opcional, `''` por defecto.
SOURCE_FIELDS = ("title", "artist", "obtained_from", "conditions")
USE_FIELDS = ("fragment", "permission", "proof")
# Estados del permiso de cada uso (decisión del usuario, 2026-12-06). Se guarda la clave; "" = sin indicar.
PERMISSION_STATES = ("not_needed", "pending", "granted", "denied")


def _create_v6(conn):
    """Versión 6 (tarea 17): fuentes de samples y sus usos en las fichas (ADR 0017).

    - `sample_sources`: obra o pack, artista, de dónde se consiguió y condiciones. Se escribe una vez.
    - `sample_uses`: cada vez que una ficha usa una fuente, con su fragmento, el estado del permiso y el
      justificante (texto libre: un enlace o una nota). El permiso va en el uso, no en la fuente.
    - Borrar una ficha borra sus usos. Borrar una fuente también (la pantalla avisa antes, con `source_usage`).
    """
    cols = "".join(f", {name} TEXT NOT NULL DEFAULT ''" for name in SOURCE_FIELDS)
    conn.execute(f"""CREATE TABLE sample_sources (
        id INTEGER PRIMARY KEY{cols},
        added_at TEXT NOT NULL,
        changed_at TEXT NOT NULL)""")
    cols = "".join(f", {name} TEXT NOT NULL DEFAULT ''" for name in USE_FIELDS)
    conn.execute(f"""CREATE TABLE sample_uses (
        id INTEGER PRIMARY KEY,
        track_id TEXT NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
        source_id INTEGER NOT NULL REFERENCES sample_sources(id) ON DELETE CASCADE{cols},
        added_at TEXT NOT NULL,
        changed_at TEXT NOT NULL)""")
    conn.execute("CREATE INDEX sample_uses_track ON sample_uses (track_id)")
    conn.execute("CREATE INDEX sample_uses_source ON sample_uses (source_id)")


_MIGRATIONS = {0: _create_v1, 1: _create_v2, 2: _create_v3, 3: _create_v4, 4: _create_v5, 5: _create_v6}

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


# ------------------------------------------------------------------ carpetas y fichas (tarea 8)
#
# El escaneo (modules/library_scan.py) recorre el disco; aquí solo se guarda lo que encuentra. Un
# reescaneo nunca borra fichas: lo que no aparece queda «no encontrado». Borrar es quitar la carpeta.

# Campos de la ficha que salen de las etiquetas del archivo y que el usuario puede cambiar a mano.
TAG_FIELDS = ("title", "artist", "album", "genre", "bpm", "musical_key", "duration")
_FILE_FIELDS = ("path", "size", "mtime_ns", "fingerprint", "fp_version")
# Lo que cambia sin que cambie la ficha: se guarda, pero no cuenta como cambio ni mueve changed_at.
_QUIET_FIELDS = ("size", "mtime_ns", "fp_version")


class FolderError(ValueError):
    """Una carpeta que no se puede añadir o quitar. `reason`:

    - not_found: no existe o no es una carpeta.
    - already_added: ya está en el catálogo.
    - inside_other: está dentro de otra que ya está (`other`, su ruta); sus archivos ya se escanean.
    - unknown: no hay ninguna carpeta con ese id.
    - read_only: el catálogo es de una versión más nueva que la app.
    """

    def __init__(self, reason, other=None):
        super().__init__(reason)
        self.reason = reason
        self.other = other


def _now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def path_key(file):
    """La ruta con la que se comparan carpetas y archivos: absoluta, normalizada y, en Windows, sin mayúsculas."""
    return os.path.normcase(os.path.normpath(os.path.abspath(file)))


def _inside(key, parent_key):
    return key.startswith(parent_key.rstrip("\\/") + os.sep)


def _writable():
    if is_read_only():
        raise FolderError("read_only")
    return connection()


def folders():
    """Las carpetas del catálogo: [{id, path, missing, added_at, scanned_at, default_type_id}], por ruta."""
    rows = connection().execute(
        "SELECT id, path, missing, added_at, scanned_at, default_type_id FROM folders ORDER BY path_key").fetchall()
    return [{"id": r[0], "path": r[1], "missing": bool(r[2]), "added_at": r[3], "scanned_at": r[4],
             "default_type_id": r[5]} for r in rows]


def add_folder(folder):
    """Añade una carpeta (sin escanearla). Devuelve {id, path, absorbed}.

    Una carpeta que está dentro de otra ya añadida se rechaza (`inside_other`): sus archivos ya entran al
    escanear la de fuera. Si la nueva contiene carpetas ya añadidas, las **absorbe**: sus fichas pasan a
    la nueva tal cual, y `absorbed` dice qué rutas dejan de ser carpetas aparte.
    """
    if not os.path.isdir(folder):
        raise FolderError("not_found")
    conn = _writable()
    key = path_key(folder)
    shown = os.path.normpath(os.path.abspath(folder))
    with transaction(conn):
        rows = conn.execute("SELECT id, path, path_key FROM folders").fetchall()
        for _id, other, other_key in rows:
            if other_key == key:
                raise FolderError("already_added", other)
            if _inside(key, other_key):
                raise FolderError("inside_other", other)
        new_id = conn.execute("INSERT INTO folders (path, path_key, added_at) VALUES (?, ?, ?)",
                              (shown, key, _now())).lastrowid
        children = [(i, p) for i, p, k in rows if _inside(k, key)]
        for child_id, _path in children:
            _fix_folder_type(conn, child_id)
            conn.execute("UPDATE tracks SET folder_id = ? WHERE folder_id = ?", (new_id, child_id))
            conn.execute("DELETE FROM folders WHERE id = ?", (child_id,))
    absorbed = sorted(p for _i, p in children)
    _log.info("Carpeta añadida al catálogo: %s%s", shown, f" (absorbe {len(absorbed)})" if absorbed else "")
    return {"id": new_id, "path": shown, "absorbed": absorbed}


def removal_impact(folder_id):
    """Lo que se pierde al quitar una carpeta: {tracks: fichas, manual: fichas con datos escritos a mano,
    también un tipo elegido, etiquetas, origen y licencia, o samples}."""
    license_set = "".join(f" OR {name} != ''" for name in LICENSE_FIELDS)
    row = connection().execute(
        "SELECT count(*), coalesce(sum(manual_fields != '[]' "
        "OR EXISTS (SELECT 1 FROM track_tags g WHERE g.track_id = tracks.id) "
        f"OR EXISTS (SELECT 1 FROM sample_uses u WHERE u.track_id = tracks.id){license_set}), 0) "
        "FROM tracks WHERE folder_id = ?",
        (folder_id,)).fetchone()
    return {"tracks": row[0], "manual": row[1]}


def remove_folder(folder_id):
    """Quita una carpeta **y sus fichas** (los archivos no se tocan). Devuelve lo que se ha perdido.

    Es un acto explícito: la pantalla debe enseñar antes `removal_impact` y pedir confirmación.
    """
    conn = _writable()
    with transaction(conn):
        impact = removal_impact(folder_id)
        if not conn.execute("DELETE FROM folders WHERE id = ?", (folder_id,)).rowcount:
            raise FolderError("unknown")
    _log.info("Carpeta %s quitada del catálogo con %s fichas", folder_id, impact["tracks"])
    return impact


_TRACK_COLUMNS = ("id", "folder_id", "path", "size", "mtime_ns", "fingerprint", "fp_version") + TAG_FIELDS + (
    "manual_fields", "missing", "added_at", "changed_at", "type_id") + LICENSE_FIELDS
# Lo que se lee de una ficha `t`: sus columnas y, al final, el tipo por defecto de su carpeta.
_TRACK_SELECT = ", ".join(f"t.{c}" for c in _TRACK_COLUMNS) + \
    ", (SELECT f.default_type_id FROM folders f WHERE f.id = t.folder_id)"


def _track(row):
    """Una ficha como diccionario. `type` es su tipo de verdad: el elegido a mano o el de su carpeta."""
    track = dict(zip(_TRACK_COLUMNS, row))
    track["manual_fields"] = json.loads(track["manual_fields"])
    track["missing"] = bool(track["missing"])
    track["type"] = track["type_id"] if "type" in track["manual_fields"] else row[len(_TRACK_COLUMNS)]
    return track


def tracks(folder_id=None):
    """Las fichas (todas o las de una carpeta), como diccionarios, por ruta."""
    sql = f"SELECT {_TRACK_SELECT} FROM tracks t"
    args = ()
    if folder_id is not None:
        sql, args = sql + " WHERE t.folder_id = ?", (folder_id,)
    return [_track(r) for r in connection().execute(sql + " ORDER BY t.path_key", args)]


def get_track(track_id):
    row = connection().execute(f"SELECT {_TRACK_SELECT} FROM tracks t WHERE t.id = ?", (track_id,)).fetchone()
    return _track(row) if row else None


def edit_track(track_id, **changes):
    """Cambia a mano campos de una ficha (de TAG_FIELDS). Ningún escaneo los volverá a pisar."""
    unknown = set(changes) - set(TAG_FIELDS)
    if unknown:
        raise ValueError(f"Campos que no se editan a mano: {sorted(unknown)}")
    conn = _writable()
    with transaction(conn):
        row = conn.execute("SELECT manual_fields FROM tracks WHERE id = ?", (track_id,)).fetchone()
        if row is None:
            raise KeyError(track_id)
        manual = sorted(set(json.loads(row[0])) | set(changes))
        sets = ", ".join(f"{name} = ?" for name in changes)
        conn.execute(f"UPDATE tracks SET {sets}, manual_fields = ?, changed_at = ? WHERE id = ?",
                     (*changes.values(), json.dumps(manual), _now(), track_id))


# --- lo que usa el escaneo

def scan_index(folder_id):
    """{path_key: (id, size, mtime_ns, fp_version, missing)} de las fichas de una carpeta."""
    rows = connection().execute(
        "SELECT path_key, id, size, mtime_ns, fp_version, missing FROM tracks WHERE folder_id = ?", (folder_id,))
    return {r[0]: (r[1], r[2], r[3], r[4], bool(r[5])) for r in rows}


def save_scanned(folder_id, new=(), changed=(), found=()):
    """Guarda una tanda del escaneo, todo o nada.

    - new: registros de archivos sin ficha → fichas nuevas con un UUID.
    - changed: (id, registro) de archivos que cambiaron → se actualizan, salvo los campos escritos a mano.
    - found: ids de fichas sin cambios que estaban «no encontradas» y han vuelto a aparecer.

    Un registro lleva `path`, `size`, `mtime_ns`, `fingerprint`, `fp_version` y los de TAG_FIELDS.
    Devuelve {added, updated, found, new_ids}: fichas nuevas, actualizadas de verdad y recuperadas, y
    los ids de las nuevas (para `relocate`).
    """
    conn = _writable()
    now, counts = _now(), {"added": 0, "updated": 0, "found": 0, "new_ids": []}
    with transaction(conn):
        for rec in new:
            values = [rec.get(f) for f in _FILE_FIELDS + TAG_FIELDS]
            new_id = str(uuid.uuid4())
            conn.execute(
                f"INSERT INTO tracks (id, folder_id, path_key, {', '.join(_FILE_FIELDS + TAG_FIELDS)}, added_at, "
                f"changed_at) VALUES (?, ?, ?, {', '.join('?' * len(values))}, ?, ?)",
                (new_id, folder_id, path_key(rec["path"]), *values, now, now))
            counts["added"] += 1
            counts["new_ids"].append(new_id)
        for track_id, rec in changed:
            names = _FILE_FIELDS + TAG_FIELDS
            row = conn.execute(f"SELECT {', '.join(names)}, manual_fields, missing FROM tracks WHERE id = ?",
                               (track_id,)).fetchone()
            if row is None:
                continue
            current, manual, missing = dict(zip(names, row)), set(json.loads(row[-2])), row[-1]
            diff = {n: rec.get(n) for n in names
                    if n not in manual and n in rec and rec.get(n) != current[n]}
            if diff or missing:
                sets = "".join(f"{n} = ?, " for n in diff)
                if missing or set(diff) - set(_QUIET_FIELDS):
                    conn.execute(f"UPDATE tracks SET {sets}missing = 0, changed_at = ? WHERE id = ?",
                                 (*diff.values(), now, track_id))
                    counts["updated"] += 1
                else:   # solo la fecha o el tamaño del archivo: la ficha no cambia
                    conn.execute(f"UPDATE tracks SET {sets.rstrip(', ')} WHERE id = ?", (*diff.values(), track_id))
        for track_id in found:
            counts["found"] += conn.execute(
                "UPDATE tracks SET missing = 0, changed_at = ? WHERE id = ? AND missing = 1", (now, track_id)).rowcount
    return counts


def finish_folder_scan(folder_id, seen_keys, keep=lambda key: False):
    """Cierra el escaneo **completo** de una carpeta: lo que no se ha visto queda «no encontrado».

    `seen_keys`: los `path_key` encontrados. `keep(path_key)` → True para no dar por perdido un archivo
    aunque no se haya visto (p. ej. los .webm sin el permiso de vídeo en Android). Devuelve cuántas
    fichas han pasado a «no encontrado».
    """
    conn = _writable()
    seen, now = set(seen_keys), _now()
    with transaction(conn):
        lost = [(now, track_id) for key, track_id in
                conn.execute("SELECT path_key, id FROM tracks WHERE folder_id = ? AND missing = 0", (folder_id,))
                .fetchall() if key not in seen and not keep(key)]
        conn.executemany("UPDATE tracks SET missing = 1, changed_at = ? WHERE id = ?", lost)
        conn.execute("UPDATE folders SET missing = 0, scanned_at = ? WHERE id = ?", (now, folder_id))
    return len(lost)


def mark_folder_missing(folder_id):
    """La carpeta no está (un disco desconectado): ella y todas sus fichas quedan «no encontradas».

    Devuelve cuántas fichas han pasado a «no encontrado».
    """
    conn = _writable()
    now = _now()
    with transaction(conn):
        conn.execute("UPDATE folders SET missing = 1 WHERE id = ?", (folder_id,))
        return conn.execute("UPDATE tracks SET missing = 1, changed_at = ? WHERE folder_id = ? AND missing = 0",
                            (now, folder_id)).rowcount


def missing_ids():
    """Los ids de las fichas que ahora mismo están «no encontradas»."""
    return {r[0] for r in connection().execute("SELECT id FROM tracks WHERE missing = 1")}


# ------------------------------------------------------------------ relocalizar (tarea 9)
#
# Un archivo movido o renombrado aparece en el escaneo como ficha nueva y la antigua queda «no
# encontrada». Relocalizar es que la **antigua** pase a apuntar al archivo y la nueva desaparezca: así
# se conservan su id (al que apuntarán las tracklists) y lo escrito a mano. Solo se compara la huella
# (con la misma versión del método): nunca el nombre del archivo, como hace `ds.resolve_path`.

class LinkError(ValueError):
    """Un enlace que no se puede hacer. `reason`:

    - unknown: no hay ninguna ficha con ese id.
    - not_missing: la ficha no está «no encontrada» (o la nueva sí lo está): no hay nada que relocalizar.
    - same: es la misma ficha.
    - not_found: el archivo no existe.
    - outside_folders: el archivo no está en ninguna carpeta del catálogo (hay que añadirla antes).
    - read_only: el catálogo es de una versión más nueva que la app.
    """

    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


def _attach(conn, old_id, folder_id, rec, now):
    """La ficha `old_id` pasa al archivo de `rec`; otra ficha que ya tuviera ese archivo se borra.

    Los datos del archivo se copian todos; de las etiquetas, solo las que no se escribieron a mano.
    """
    row = conn.execute("SELECT manual_fields, missing FROM tracks WHERE id = ?", (old_id,)).fetchone()
    if row is None:
        raise LinkError("unknown")
    if not row[1]:
        raise LinkError("not_missing")
    manual = set(json.loads(row[0]))
    key = path_key(rec["path"])
    # Las entradas de tracklist que ya apuntaban a la ficha que se borra pasan a la que se queda.
    conn.execute("UPDATE playlist_entries SET track_id = ? WHERE track_id IN "
                 "(SELECT id FROM tracks WHERE path_key = ? AND id != ?)", (old_id, key, old_id))
    conn.execute("DELETE FROM tracks WHERE path_key = ? AND id != ?", (key, old_id))
    names = [n for n in _FILE_FIELDS + TAG_FIELDS if n in rec and n not in manual]
    sets = "".join(f"{n} = ?, " for n in names)
    conn.execute(f"UPDATE tracks SET folder_id = ?, path_key = ?, {sets}missing = 0, changed_at = ? WHERE id = ?",
                 (folder_id, key, *(rec[n] for n in names), now, old_id))


def _row_record(conn, track_id):
    """(folder_id, registro, missing) de una ficha, con los campos que usa `_attach`."""
    names = _FILE_FIELDS + TAG_FIELDS
    row = conn.execute(f"SELECT folder_id, missing, {', '.join(names)} FROM tracks WHERE id = ?",
                       (track_id,)).fetchone()
    if row is None:
        return None
    return row[0], dict(zip(names, row[2:])), bool(row[1])


def relocate(new_ids):
    """Empareja por la huella las fichas recién creadas (`new_ids`) con las «no encontradas».

    Solo cuando no hay dudas: la ficha nueva tiene huella, y la **única** otra ficha con esa huella (y
    la misma versión del método) está «no encontrada» en una carpeta que sí está. Si la carpeta no está
    (un disco desconectado), el archivo puede ser una copia y no se empareja. Lo demás queda para
    `relocation_doubts`. Devuelve [(id_antiguo, id_nuevo_borrado)].
    """
    if not new_ids:
        return []
    conn = _writable()
    now, pairs = _now(), []
    with transaction(conn):
        for new_id in new_ids:
            row = conn.execute("SELECT fingerprint, fp_version, missing FROM tracks WHERE id = ?",
                               (new_id,)).fetchone()
            if row is None or row[0] is None or row[2]:
                continue
            same = conn.execute(
                "SELECT t.id, t.missing, f.missing FROM tracks t JOIN folders f ON f.id = t.folder_id "
                "WHERE t.fingerprint = ? AND t.fp_version = ? AND t.id != ?", (row[0], row[1], new_id)).fetchall()
            if len(same) != 1 or not same[0][1] or same[0][2]:
                continue
            folder_id, rec, _missing = _row_record(conn, new_id)
            _attach(conn, same[0][0], folder_id, rec, now)
            pairs.append((same[0][0], new_id))
    for old_id, _new in pairs:
        _log.info("Ficha %s relocalizada por su huella", old_id)
    return pairs


def relocation_doubts():
    """Las fichas «no encontradas» con huella que coincide con la de otras que sí están, para que decida
    el usuario: [{fingerprint, missing: [fichas], present: [fichas]}], una entrada por huella."""
    conn = connection()
    groups = {}
    rows = conn.execute(
        f"SELECT {_TRACK_SELECT} FROM tracks t JOIN tracks o ON o.fingerprint = t.fingerprint "
        "AND o.fp_version = t.fp_version AND o.missing != t.missing "
        "WHERE t.fingerprint IS NOT NULL GROUP BY t.id ORDER BY t.path_key").fetchall()
    for row in rows:
        track = _track(row)
        group = groups.setdefault((track["fingerprint"], track["fp_version"]),
                                  {"fingerprint": track["fingerprint"], "missing": [], "present": []})
        group["missing" if track["missing"] else "present"].append(track)
    return list(groups.values())


def relink(old_id, new_id):
    """El usuario decide que la ficha «no encontrada» `old_id` es el archivo de la ficha `new_id`.

    La antigua pasa a ese archivo y conserva lo escrito a mano; `new_id` se borra (con lo que tuviera
    escrito a mano). No se exige que coincida la huella: decide el usuario.
    """
    if old_id == new_id:
        raise LinkError("same")
    if is_read_only():
        raise LinkError("read_only")
    conn = connection()
    with transaction(conn):
        found = _row_record(conn, new_id)
        if found is None:
            raise LinkError("unknown")
        folder_id, rec, missing = found
        if missing:
            raise LinkError("not_missing")
        _attach(conn, old_id, folder_id, rec, _now())
    _log.info("Ficha %s enlazada a mano con el archivo de %s", old_id, new_id)


def folder_for(file):
    """El id de la carpeta del catálogo que contiene `file`, o None."""
    key = path_key(file)
    for folder_id, folder_key in connection().execute("SELECT id, path_key FROM folders"):
        if _inside(key, folder_key):
            return folder_id
    return None


def attach_record(old_id, rec):
    """Enlace manual con un archivo elegido (lo usa `library_scan.link_file`, que lee el archivo)."""
    if is_read_only():
        raise LinkError("read_only")
    folder_id = folder_for(rec["path"])
    if folder_id is None:
        raise LinkError("outside_folders")
    conn = connection()
    with transaction(conn):
        _attach(conn, old_id, folder_id, rec, _now())
    _log.info("Ficha %s enlazada a mano con %s", old_id, rec["path"])


# ------------------------------------------------------------------ tracklists y datos del JSON (tarea 10)
#
# Las tracklists y el análisis de `data["laselecta"]` se traen **una sola vez** (`modules/legacy_import.py`
# lee el JSON; aquí solo se guarda). El JSON no se toca: queda como vuelta atrás.

LEGACY_IMPORT_KEY = "legacy_import"
_ENTRY_FIELDS = ("path", "title", "artist", "album", "genre", "bpm", "musical_key", "duration")
# Del análisis, lo que no se recupera reescaneando: queda como escrito a mano para que un escaneo no lo pise.
_ANALYSIS_KEPT = ("bpm", "musical_key")


def legacy_import_done():
    """El resumen de la importación del JSON si ya se hizo (con su fecha en `at`), o None."""
    row = connection().execute("SELECT value FROM meta WHERE key = ?", (LEGACY_IMPORT_KEY,)).fetchone()
    return json.loads(row[0]) if row else None


def _link_pending(conn, now):
    """Enlaza por la ruta lo que esperaba una ficha: entradas sin ficha y análisis del JSON."""
    entries = conn.execute(
        "UPDATE playlist_entries SET track_id = (SELECT t.id FROM tracks t WHERE t.path_key = playlist_entries.path_key) "
        "WHERE track_id IS NULL AND path_key IN (SELECT path_key FROM tracks)").rowcount
    applied = 0
    rows = conn.execute(
        "SELECT a.path_key, a.bpm, a.musical_key, a.duration, t.id, t.bpm, t.musical_key, t.duration, t.manual_fields "
        "FROM legacy_analysis a JOIN tracks t ON t.path_key = a.path_key").fetchall()
    for key, bpm, mkey, duration, track_id, t_bpm, t_key, t_duration, manual in rows:
        changes = {}
        if bpm is not None and t_bpm is None:
            changes["bpm"] = bpm
        if mkey and not t_key:
            changes["musical_key"] = mkey
        if duration and not t_duration:
            changes["duration"] = duration
        if changes:
            kept = sorted(set(json.loads(manual)) | (set(changes) & set(_ANALYSIS_KEPT)))
            sets = "".join(f"{name} = ?, " for name in changes)
            conn.execute(f"UPDATE tracks SET {sets}manual_fields = ?, changed_at = ? WHERE id = ?",
                         (*changes.values(), json.dumps(kept), now, track_id))
            applied += 1
        conn.execute("DELETE FROM legacy_analysis WHERE path_key = ?", (key,))
    return {"entries": entries, "analysis": applied}


def link_pending():
    """Enlaza por la ruta las entradas sin ficha y aplica el análisis del JSON que esperaba su ficha.

    Lo llama el escaneo al terminar. Del análisis solo se rellena lo que la ficha no tiene. Devuelve
    {entries, analysis}: entradas enlazadas y fichas que han recibido análisis.
    """
    if is_read_only():
        return {"entries": 0, "analysis": 0}
    conn = connection()
    with transaction(conn):
        return _link_pending(conn, _now())


def save_legacy_import(playlists, analysis, summary):
    """Guarda lo importado del JSON, todo o nada, y lo marca como hecho.

    - playlists: [{id, name, entries: [{path, title, artist, album, genre, bpm, musical_key, duration}]}],
      en orden y con las rutas ya absolutas.
    - analysis: [{path, bpm, musical_key, duration}].
    - summary: lo que se guarda en `meta` (se le añade la fecha).

    Devuelve {entries, analysis} (lo enlazado ya con una ficha), o None si ya se había importado o el
    catálogo es de una versión más nueva.
    """
    if is_read_only():
        _log.warning("El catálogo es de una versión más nueva: no se importan los datos del JSON")
        return None
    conn = connection()
    now = _now()
    with transaction(conn):
        if conn.execute("SELECT 1 FROM meta WHERE key = ?", (LEGACY_IMPORT_KEY,)).fetchone():
            return None
        base = conn.execute("SELECT coalesce(max(position) + 1, 0) FROM playlists").fetchone()[0]
        for index, playlist in enumerate(playlists):
            pid = playlist["id"]
            if not pid or conn.execute("SELECT 1 FROM playlists WHERE id = ?", (pid,)).fetchone():
                pid = str(uuid.uuid4())
            conn.execute("INSERT INTO playlists (id, name, position, added_at, changed_at) VALUES (?, ?, ?, ?, ?)",
                         (pid, playlist["name"], base + index, now, now))
            conn.executemany(
                f"INSERT INTO playlist_entries (playlist_id, position, path_key, {', '.join(_ENTRY_FIELDS)}) "
                f"VALUES (?, ?, ?, {', '.join('?' * len(_ENTRY_FIELDS))})",
                [(pid, pos, path_key(e["path"]), *(e[f] for f in _ENTRY_FIELDS))
                 for pos, e in enumerate(playlist["entries"])])
        conn.executemany(
            "INSERT OR REPLACE INTO legacy_analysis (path_key, path, bpm, musical_key, duration) VALUES (?, ?, ?, ?, ?)",
            [(path_key(a["path"]), a["path"], a["bpm"], a["musical_key"], a["duration"]) for a in analysis])
        linked = _link_pending(conn, now)
        conn.execute("INSERT INTO meta (key, value) VALUES (?, ?)",
                     (LEGACY_IMPORT_KEY, json.dumps(dict(summary, at=now), ensure_ascii=False)))
    return linked


def playlists():
    """Las tracklists, en orden: [{id, name, entries}] (`entries`: cuántas tiene)."""
    rows = connection().execute(
        "SELECT p.id, p.name, (SELECT count(*) FROM playlist_entries e WHERE e.playlist_id = p.id) "
        "FROM playlists p ORDER BY p.position").fetchall()
    return [{"id": r[0], "name": r[1], "entries": r[2]} for r in rows]


def playlist_entries(playlist_id):
    """Las entradas de una tracklist, en orden: [{position, track_id, path, title, …}].

    Son los datos guardados en la entrada; los de la ficha, si la tiene, se leen con `get_track`.
    """
    cols = ("position", "track_id") + _ENTRY_FIELDS
    rows = connection().execute(
        f"SELECT {', '.join(cols)} FROM playlist_entries WHERE playlist_id = ? ORDER BY position", (playlist_id,))
    return [dict(zip(cols, r)) for r in rows]


def playlists_full():
    """Todas las tracklists con sus entradas, en orden: [{id, name, entries: [entrada]}].

    La ruta de una entrada enlazada es la **actual** de su ficha (si se relocalizó, la nueva).
    """
    conn = connection()
    cols = ("track_id",) + _ENTRY_FIELDS
    out = []
    for pid, name in conn.execute("SELECT id, name FROM playlists ORDER BY position").fetchall():
        rows = conn.execute(
            "SELECT e.track_id, coalesce(t.path, e.path), e.title, e.artist, e.album, e.genre, e.bpm, "
            "e.musical_key, e.duration FROM playlist_entries e LEFT JOIN tracks t ON t.id = e.track_id "
            "WHERE e.playlist_id = ? ORDER BY e.position", (pid,)).fetchall()
        out.append({"id": pid, "name": name, "entries": [dict(zip(cols, r)) for r in rows]})
    return out


class ListsError(ValueError):
    """Las tracklists no se pueden guardar: el catálogo es de una versión más nueva (`reason` = read_only)."""

    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


def replace_playlists(playlists):
    """Guarda las tracklists **enteras**, todo o nada: las que no vienen se borran.

    playlists: [{id, name, entries: [{path, title, …, track_id?, keep_track?}]}] con rutas absolutas. Una
    entrada conserva su ficha si `keep_track` (la ruta no cambió desde que se leyó) o si su ruta sigue
    siendo la de esa ficha; si no, se busca la ficha de su ruta.
    """
    if is_read_only():
        raise ListsError("read_only")
    conn = connection()
    now = _now()
    with transaction(conn):
        before = {r[0]: r[1] for r in conn.execute("SELECT id, name FROM playlists")}
        keep = [p["id"] for p in playlists]
        for pid in set(before) - set(keep):
            conn.execute("DELETE FROM playlists WHERE id = ?", (pid,))
        for position, playlist in enumerate(playlists):
            pid = playlist["id"]
            if pid in before:
                changed = ", changed_at = ?" if before[pid] != playlist["name"] else ""
                conn.execute(f"UPDATE playlists SET name = ?, position = ?{changed} WHERE id = ?",
                             (playlist["name"], position, *((now,) if changed else ()), pid))
            else:
                conn.execute("INSERT INTO playlists (id, name, position, added_at, changed_at) VALUES (?, ?, ?, ?, ?)",
                             (pid, playlist["name"], position, now, now))
            conn.execute("DELETE FROM playlist_entries WHERE playlist_id = ?", (pid,))
            for pos, entry in enumerate(playlist["entries"]):
                key = path_key(entry["path"])
                track_id = entry.get("track_id")
                if track_id:
                    sql, args = "SELECT 1 FROM tracks WHERE id = ?", (track_id,)
                    if not entry.get("keep_track"):
                        sql, args = sql + " AND path_key = ?", (track_id, key)
                    if not conn.execute(sql, args).fetchone():
                        track_id = None
                if not track_id:
                    row = conn.execute("SELECT id FROM tracks WHERE path_key = ?", (key,)).fetchone()
                    track_id = row[0] if row else None
                conn.execute(
                    f"INSERT INTO playlist_entries (playlist_id, position, track_id, path_key, {', '.join(_ENTRY_FIELDS)}) "
                    f"VALUES (?, ?, ?, ?, {', '.join('?' * len(_ENTRY_FIELDS))})",
                    (pid, pos, track_id, key, *(entry[f] for f in _ENTRY_FIELDS)))


def set_analysis(track_id, bpm, musical_key, duration=None):
    """Guarda en la ficha el resultado del análisis de BPM y tonalidad.

    El BPM y la tonalidad quedan como escritos a mano (no se recuperan reescaneando, como el análisis
    importado del JSON); la duración solo se rellena si la ficha no la tenía, y entonces también queda así.
    """
    conn = _writable()
    with transaction(conn):
        row = conn.execute("SELECT manual_fields, duration FROM tracks WHERE id = ?", (track_id,)).fetchone()
        if row is None:
            raise KeyError(track_id)
        manual = set(json.loads(row[0])) | set(_ANALYSIS_KEPT)
        new_duration = row[1]
        if duration and not row[1]:            # el escaneo no supo leerla: que no la vuelva a dejar en 0
            new_duration = duration
            manual.add("duration")
        manual = sorted(manual)
        conn.execute("UPDATE tracks SET bpm = ?, musical_key = ?, duration = ?, manual_fields = ?, changed_at = ? "
                     "WHERE id = ?", (bpm, musical_key, new_duration, json.dumps(manual), _now(), track_id))


# ------------------------------------------------------------------ tipos y etiquetas (tarea 12, ADR 0013)

class LabelError(ValueError):
    """Un tipo o una etiqueta que no se puede crear, renombrar o borrar. `reason`:

    - empty: el nombre está vacío (un tipo inicial sí puede volver a su nombre con "").
    - duplicate: ya hay otro con ese nombre (sin contar mayúsculas ni tildes).
    - builtin: los tipos iniciales no se borran (la app los necesita, p. ej. «Beat» en ControlRoom).
    - unknown: no existe.
    - read_only: el catálogo es de una versión más nueva que la app.
    """

    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


def _label_writable():
    if is_read_only():
        raise LabelError("read_only")
    return connection()


def _name_key(name):
    from modules.library_list import normalize      # sin Flet; aquí para no cargarlo al abrir el catálogo
    return " ".join(normalize(name).split())


def _clean_name(name):
    return " ".join((name or "").split())


def _set_manual(conn, track_id, field_name, on):
    """Añade o quita `field_name` de los campos escritos a mano de una ficha."""
    row = conn.execute("SELECT manual_fields FROM tracks WHERE id = ?", (track_id,)).fetchone()
    if row is None:
        raise KeyError(track_id)
    manual = set(json.loads(row[0]))
    manual = manual | {field_name} if on else manual - {field_name}
    return json.dumps(sorted(manual))


def _fix_folder_type(conn, folder_id):
    """Antes de que las fichas de una carpeta pasen a otra (al absorberla): las que tenían el tipo por
    defecto de la carpeta lo guardan como propio, para no perderlo con el cambio."""
    row = conn.execute("SELECT default_type_id FROM folders WHERE id = ?", (folder_id,)).fetchone()
    if not row or row[0] is None:
        return
    rows = conn.execute("SELECT id, manual_fields FROM tracks WHERE folder_id = ?", (folder_id,)).fetchall()
    for track_id, manual in rows:
        if "type" not in json.loads(manual):
            conn.execute("UPDATE tracks SET type_id = ?, manual_fields = ? WHERE id = ?",
                         (row[0], _set_manual(conn, track_id, "type", True), track_id))


# --- tipos

def types():
    """Los tipos, en su orden: [{id, builtin, name, position, tracks}].

    `name` es "" en un tipo inicial que no se ha renombrado (la interfaz enseña su nombre traducido).
    `tracks`: cuántas fichas tienen ese tipo, a mano o por su carpeta.
    """
    conn = connection()
    counts = dict(conn.execute(
        "SELECT ty, count(*) FROM (SELECT CASE WHEN t.manual_fields LIKE '%\"type\"%' "
        "THEN t.type_id ELSE f.default_type_id END AS ty "
        "FROM tracks t JOIN folders f ON f.id = t.folder_id) WHERE ty IS NOT NULL GROUP BY ty").fetchall())
    rows = conn.execute("SELECT id, builtin, name, position FROM types ORDER BY position, id").fetchall()
    return [{"id": r[0], "builtin": r[1], "name": r[2], "position": r[3], "tracks": counts.get(r[0], 0)}
            for r in rows]


def builtin_type_id(builtin):
    """El id del tipo inicial con esa marca (p. ej. "beat"), se llame como se llame ahora."""
    row = connection().execute("SELECT id FROM types WHERE builtin = ?", (builtin,)).fetchone()
    return row[0] if row else None


def _check_type_name(conn, name, other_than=None):
    key = _name_key(name)
    for type_id, stored in conn.execute("SELECT id, name FROM types WHERE name != ''"):
        if type_id != other_than and _name_key(stored) == key:
            raise LabelError("duplicate")


def add_type(name):
    """Crea un tipo propio al final de la lista. Devuelve su id."""
    name = _clean_name(name)
    if not name:
        raise LabelError("empty")
    conn = _label_writable()
    with transaction(conn):
        _check_type_name(conn, name)
        position = conn.execute("SELECT coalesce(max(position), -1) + 1 FROM types").fetchone()[0]
        now = _now()
        type_id = conn.execute("INSERT INTO types (name, position, added_at, changed_at) VALUES (?, ?, ?, ?)",
                               (name, position, now, now)).lastrowid
    _log.info("Tipo creado: %s", type_id)
    return type_id


def rename_type(type_id, name):
    """Cambia el nombre de un tipo. En un tipo inicial, "" le devuelve su nombre de siempre; la marca interna
    no cambia, así que la app lo sigue reconociendo."""
    name = _clean_name(name)
    conn = _label_writable()
    with transaction(conn):
        row = conn.execute("SELECT builtin FROM types WHERE id = ?", (type_id,)).fetchone()
        if row is None:
            raise LabelError("unknown")
        if not name and row[0] is None:
            raise LabelError("empty")
        if name:
            _check_type_name(conn, name, other_than=type_id)
        conn.execute("UPDATE types SET name = ?, changed_at = ? WHERE id = ?", (name, _now(), type_id))


def type_usage(type_id):
    """Lo que hay que enseñar antes de borrar un tipo: {tracks: fichas con ese tipo, folders: carpetas que
    lo tienen por defecto}."""
    conn = connection()
    tracks_n = next((t["tracks"] for t in types() if t["id"] == type_id), 0)
    folders_n = conn.execute("SELECT count(*) FROM folders WHERE default_type_id = ?", (type_id,)).fetchone()[0]
    return {"tracks": tracks_n, "folders": folders_n}


def delete_type(type_id):
    """Borra un tipo propio. Devuelve `type_usage` de antes de borrarlo.

    Comportamiento definido (tarea 12): las fichas que lo tenían a mano dejan de tenerlo a mano y vuelven al
    tipo por defecto de su carpeta; las carpetas que lo tenían por defecto se quedan sin tipo por defecto, y
    sus fichas, sin tipo. Los tipos iniciales no se borran (`builtin`).
    """
    conn = _label_writable()
    with transaction(conn):
        row = conn.execute("SELECT builtin FROM types WHERE id = ?", (type_id,)).fetchone()
        if row is None:
            raise LabelError("unknown")
        if row[0] is not None:
            raise LabelError("builtin")
        usage = type_usage(type_id)
        for (track_id,) in conn.execute("SELECT id FROM tracks WHERE type_id = ?", (type_id,)).fetchall():
            conn.execute("UPDATE tracks SET type_id = NULL, manual_fields = ?, changed_at = ? WHERE id = ?",
                         (_set_manual(conn, track_id, "type", False), _now(), track_id))
        conn.execute("DELETE FROM types WHERE id = ?", (type_id,))     # las carpetas: ON DELETE SET NULL
    _log.info("Tipo %s borrado (%s fichas, %s carpetas)", type_id, usage["tracks"], usage["folders"])
    return usage


def set_tracks_type(track_ids, type_id, follow_folder=False):
    """Elige a mano el tipo de unas fichas (`None` = sin tipo a propósito). Con `follow_folder`, dejan de
    tenerlo a mano y pasan a tener el de su carpeta. Ningún escaneo lo deshace."""
    conn = _label_writable()
    now = _now()
    with transaction(conn):
        if type_id is not None and not follow_folder and \
                not conn.execute("SELECT 1 FROM types WHERE id = ?", (type_id,)).fetchone():
            raise LabelError("unknown")
        for track_id in track_ids:
            manual = _set_manual(conn, track_id, "type", not follow_folder)
            conn.execute("UPDATE tracks SET type_id = ?, manual_fields = ?, changed_at = ? WHERE id = ?",
                         (None if follow_folder else type_id, manual, now, track_id))


def set_folder_type(folder_id, type_id):
    """El tipo por defecto de una carpeta (`None` = ninguno). Cambia el de sus fichas que no lo tienen a mano."""
    conn = _label_writable()
    with transaction(conn):
        if type_id is not None and not conn.execute("SELECT 1 FROM types WHERE id = ?", (type_id,)).fetchone():
            raise LabelError("unknown")
        if not conn.execute("UPDATE folders SET default_type_id = ? WHERE id = ?", (type_id, folder_id)).rowcount:
            raise LabelError("unknown")


# --- etiquetas

def tags():
    """Las etiquetas, por nombre: [{id, name, tracks}]."""
    rows = connection().execute(
        "SELECT g.id, g.name, (SELECT count(*) FROM track_tags tt WHERE tt.tag_id = g.id) "
        "FROM tags g ORDER BY g.name_key").fetchall()
    return [{"id": r[0], "name": r[1], "tracks": r[2]} for r in rows]


def add_tag(name):
    """Crea una etiqueta y devuelve su id. Si ya hay una que se llama igual (sin contar mayúsculas ni tildes),
    devuelve la que había."""
    name = _clean_name(name)
    if not name:
        raise LabelError("empty")
    key = _name_key(name)
    conn = _label_writable()
    with transaction(conn):
        row = conn.execute("SELECT id FROM tags WHERE name_key = ?", (key,)).fetchone()
        if row:
            return row[0]
        return conn.execute("INSERT INTO tags (name, name_key, added_at) VALUES (?, ?, ?)",
                            (name, key, _now())).lastrowid


def rename_tag(tag_id, name):
    name = _clean_name(name)
    if not name:
        raise LabelError("empty")
    key = _name_key(name)
    conn = _label_writable()
    with transaction(conn):
        other = conn.execute("SELECT id FROM tags WHERE name_key = ?", (key,)).fetchone()
        if other and other[0] != tag_id:
            raise LabelError("duplicate")
        if not conn.execute("UPDATE tags SET name = ?, name_key = ? WHERE id = ?", (name, key, tag_id)).rowcount:
            raise LabelError("unknown")


def delete_tag(tag_id):
    """Borra una etiqueta y la quita de todas sus fichas. Devuelve en cuántas estaba."""
    conn = _label_writable()
    with transaction(conn):
        used = [r[0] for r in conn.execute("SELECT track_id FROM track_tags WHERE tag_id = ?", (tag_id,))]
        if not conn.execute("DELETE FROM tags WHERE id = ?", (tag_id,)).rowcount:
            raise LabelError("unknown")
        now = _now()
        conn.executemany("UPDATE tracks SET changed_at = ? WHERE id = ?", [(now, t) for t in used])
    _log.info("Etiqueta %s borrada de %s fichas", tag_id, len(used))
    return len(used)


def tag_tracks(track_ids, tag_id, on=True):
    """Pone (`on`) o quita una etiqueta a unas fichas. Devuelve cuántas han cambiado."""
    conn = _label_writable()
    now, changed = _now(), 0
    with transaction(conn):
        if not conn.execute("SELECT 1 FROM tags WHERE id = ?", (tag_id,)).fetchone():
            raise LabelError("unknown")
        for track_id in track_ids:
            if on:
                n = conn.execute("INSERT OR IGNORE INTO track_tags (track_id, tag_id) "
                                 "SELECT id, ? FROM tracks WHERE id = ?", (tag_id, track_id)).rowcount
            else:
                n = conn.execute("DELETE FROM track_tags WHERE track_id = ? AND tag_id = ?",
                                 (track_id, tag_id)).rowcount
            if n:
                conn.execute("UPDATE tracks SET changed_at = ? WHERE id = ?", (now, track_id))
                changed += 1
    return changed


def track_tag_ids():
    """{id de ficha: {ids de etiqueta}} de las fichas que tienen alguna, para cargar la lista de una vez."""
    out = {}
    for track_id, tag_id in connection().execute("SELECT track_id, tag_id FROM track_tags"):
        out.setdefault(track_id, set()).add(tag_id)
    return out


# ------------------------------------------------------------------ origen y licencia (tarea 16, ADR 0017)

class LicenseError(ValueError):
    """Origen o licencia que no se pueden guardar. `reason`:

    - bad_type: el tipo de licencia no es de LICENSE_TYPES.
    - bad_url: el enlace no es http:// ni https:// (otro esquema podría abrir cualquier cosa).
    - unknown: la ficha no existe.
    - read_only: el catálogo es de una versión más nueva que la app.
    """

    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


def is_web_link(url):
    """True si `url` es un enlace http(s) con servidor: lo único que la ficha guarda y abre como enlace."""
    from urllib.parse import urlsplit
    try:
        parts = urlsplit((url or "").strip())
    except ValueError:
        return False
    return parts.scheme.lower() in ("http", "https") and bool(parts.netloc)


def set_license(track_id, **changes):
    """Cambia el origen y la licencia de una ficha (campos de LICENSE_FIELDS; `""` = sin indicar).

    No cuentan como etiquetas escritas a mano (`manual_fields`): ningún escaneo los toca y nunca llegan al archivo.
    """
    unknown = set(changes) - set(LICENSE_FIELDS)
    if unknown:
        raise ValueError(f"Campos que no son de origen y licencia: {sorted(unknown)}")
    if is_read_only():
        raise LicenseError("read_only")
    changes = {name: (value or "").strip() for name, value in changes.items()}
    if changes.get("license_type") and changes["license_type"] not in LICENSE_TYPES:
        raise LicenseError("bad_type")
    if changes.get("license_url") and not is_web_link(changes["license_url"]):
        raise LicenseError("bad_url")
    if not changes:
        return
    conn = connection()
    with transaction(conn):
        sets = ", ".join(f"{name} = ?" for name in changes)
        if not conn.execute(f"UPDATE tracks SET {sets}, changed_at = ? WHERE id = ?",
                            (*changes.values(), _now(), track_id)).rowcount:
            raise LicenseError("unknown")


# ------------------------------------------------------------------ fuentes de samples (tarea 17, ADR 0017)

class SampleError(ValueError):
    """Una fuente o un uso que no se puede guardar. `reason`:

    - empty: una fuente sin título ni artista (no se distinguiría en la lista).
    - bad_permission: el estado del permiso no es de PERMISSION_STATES.
    - unknown: la fuente, el uso o la ficha no existen.
    - read_only: el catálogo es de una versión más nueva que la app.
    """

    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


def _sample_writable():
    if is_read_only():
        raise SampleError("read_only")
    return connection()


def _clean_fields(changes, allowed):
    unknown = set(changes) - set(allowed)
    if unknown:
        raise ValueError(f"Campos desconocidos: {sorted(unknown)}")
    return {name: (value or "").strip() for name, value in changes.items()}


def sample_sources():
    """Las fuentes, por título y artista: [{id, title, artist, obtained_from, conditions, uses}].
    `uses`: en cuántos usos (de cualquier ficha) aparece."""
    rows = connection().execute(
        f"SELECT s.id, {', '.join('s.' + n for n in SOURCE_FIELDS)}, "
        "(SELECT count(*) FROM sample_uses u WHERE u.source_id = s.id) FROM sample_sources s").fetchall()
    out = [dict(zip(("id",) + SOURCE_FIELDS + ("uses",), r)) for r in rows]
    out.sort(key=lambda s: (_name_key(s["title"]), _name_key(s["artist"]), s["id"]))
    return out


def add_source(**fields):
    """Crea una fuente con los campos de SOURCE_FIELDS. Necesita título o artista. Devuelve su id."""
    fields = _clean_fields(fields, SOURCE_FIELDS)
    if not (fields.get("title") or fields.get("artist")):
        raise SampleError("empty")
    conn = _sample_writable()
    now = _now()
    names = list(fields)
    with transaction(conn):
        source_id = conn.execute(
            f"INSERT INTO sample_sources ({''.join(n + ', ' for n in names)}added_at, changed_at) "
            f"VALUES ({''.join('?, ' for _ in names)}?, ?)", (*fields.values(), now, now)).lastrowid
    _log.info("Fuente de sample creada: %s", source_id)
    return source_id


def edit_source(source_id, **changes):
    """Cambia campos de una fuente. No puede quedarse sin título ni artista."""
    changes = _clean_fields(changes, SOURCE_FIELDS)
    conn = _sample_writable()
    with transaction(conn):
        row = conn.execute("SELECT title, artist FROM sample_sources WHERE id = ?", (source_id,)).fetchone()
        if row is None:
            raise SampleError("unknown")
        after = {"title": row[0], "artist": row[1], **changes}
        if not (after["title"] or after["artist"]):
            raise SampleError("empty")
        if changes:
            sets = "".join(f"{n} = ?, " for n in changes)
            conn.execute(f"UPDATE sample_sources SET {sets}changed_at = ? WHERE id = ?",
                         (*changes.values(), _now(), source_id))


def source_usage(source_id):
    """Dónde se usa una fuente: [{use_id, track_id, title, path, missing, fragment, permission}], por título."""
    rows = connection().execute(
        "SELECT u.id, t.id, t.title, t.path, t.missing, u.fragment, u.permission FROM sample_uses u "
        "JOIN tracks t ON t.id = u.track_id WHERE u.source_id = ? ORDER BY t.title COLLATE NOCASE, t.path, u.id",
        (source_id,)).fetchall()
    return [{"use_id": r[0], "track_id": r[1], "title": r[2], "path": r[3], "missing": bool(r[4]),
             "fragment": r[5], "permission": r[6]} for r in rows]


def delete_source(source_id):
    """Borra una fuente **y sus usos**. Devuelve cuántos usos tenía (la pantalla lo enseña antes y pide
    confirmación si son más de cero)."""
    conn = _sample_writable()
    with transaction(conn):
        used = [r[0] for r in conn.execute("SELECT DISTINCT track_id FROM sample_uses WHERE source_id = ?",
                                           (source_id,))]
        uses = conn.execute("SELECT count(*) FROM sample_uses WHERE source_id = ?", (source_id,)).fetchone()[0]
        if not conn.execute("DELETE FROM sample_sources WHERE id = ?", (source_id,)).rowcount:
            raise SampleError("unknown")
        now = _now()
        conn.executemany("UPDATE tracks SET changed_at = ? WHERE id = ?", [(now, t) for t in used])
    _log.info("Fuente de sample %s borrada con %s usos", source_id, uses)
    return uses


def _check_use(changes):
    if changes.get("permission") and changes["permission"] not in PERMISSION_STATES:
        raise SampleError("bad_permission")


def track_samples(track_id):
    """Los samples de una ficha, en el orden en que se añadieron: [{id, source_id, fragment, permission, proof,
    source: {campos de la fuente}}]."""
    rows = connection().execute(
        f"SELECT u.id, u.source_id, {', '.join('u.' + n for n in USE_FIELDS)}, "
        f"{', '.join('s.' + n for n in SOURCE_FIELDS)} FROM sample_uses u "
        "JOIN sample_sources s ON s.id = u.source_id WHERE u.track_id = ? ORDER BY u.id", (track_id,)).fetchall()
    n = len(USE_FIELDS)
    return [{"id": r[0], "source_id": r[1], **dict(zip(USE_FIELDS, r[2:2 + n])),
             "source": dict(zip(SOURCE_FIELDS, r[2 + n:]))} for r in rows]


def add_sample_use(track_id, source_id, **fields):
    """Enlaza una fuente con una ficha (campos de USE_FIELDS). La misma fuente puede estar dos veces en una
    ficha (dos fragmentos distintos). Devuelve el id del uso."""
    fields = _clean_fields(fields, USE_FIELDS)
    _check_use(fields)
    conn = _sample_writable()
    now = _now()
    names = list(fields)
    with transaction(conn):
        if not conn.execute("SELECT 1 FROM tracks WHERE id = ?", (track_id,)).fetchone() or \
                not conn.execute("SELECT 1 FROM sample_sources WHERE id = ?", (source_id,)).fetchone():
            raise SampleError("unknown")
        use_id = conn.execute(
            f"INSERT INTO sample_uses (track_id, source_id, {''.join(n + ', ' for n in names)}added_at, changed_at) "
            f"VALUES (?, ?, {''.join('?, ' for _ in names)}?, ?)",
            (track_id, source_id, *fields.values(), now, now)).lastrowid
        conn.execute("UPDATE tracks SET changed_at = ? WHERE id = ?", (now, track_id))
    return use_id


def edit_sample_use(use_id, **changes):
    """Cambia el fragmento, el permiso o el justificante de un uso (`source_id` cambia la fuente)."""
    source_id = changes.pop("source_id", None)
    changes = _clean_fields(changes, USE_FIELDS)
    _check_use(changes)
    conn = _sample_writable()
    now = _now()
    with transaction(conn):
        row = conn.execute("SELECT track_id FROM sample_uses WHERE id = ?", (use_id,)).fetchone()
        if row is None:
            raise SampleError("unknown")
        if source_id is not None:
            if not conn.execute("SELECT 1 FROM sample_sources WHERE id = ?", (source_id,)).fetchone():
                raise SampleError("unknown")
            changes["source_id"] = source_id
        if changes:
            sets = "".join(f"{n} = ?, " for n in changes)
            conn.execute(f"UPDATE sample_uses SET {sets}changed_at = ? WHERE id = ?", (*changes.values(), now, use_id))
            conn.execute("UPDATE tracks SET changed_at = ? WHERE id = ?", (now, row[0]))


def remove_sample_use(use_id):
    """Quita un uso de su ficha (la fuente se queda)."""
    conn = _sample_writable()
    with transaction(conn):
        row = conn.execute("SELECT track_id FROM sample_uses WHERE id = ?", (use_id,)).fetchone()
        if row is None:
            raise SampleError("unknown")
        conn.execute("DELETE FROM sample_uses WHERE id = ?", (use_id,))
        conn.execute("UPDATE tracks SET changed_at = ? WHERE id = ?", (_now(), row[0]))


def track_permissions():
    """{id de ficha: {estados del permiso de sus usos}} de las fichas con samples ("" = sin indicar), para el
    filtro de la Biblioteca."""
    out = {}
    for track_id, permission in connection().execute("SELECT track_id, permission FROM sample_uses"):
        out.setdefault(track_id, set()).add(permission)
    return out


# ------------------------------------------------------------------ géneros y orden en carpetas (ADR 0031)

def set_tracks_genre(track_ids, genre):
    """Pone el género de unas fichas ("" = sin género), todo o nada. Queda como escrito a mano: ningún escaneo lo
    pisa, y al archivo solo llega con «Escribir en los archivos»."""
    genre = _clean_name(genre)
    conn = _writable()
    now = _now()
    with transaction(conn):
        for track_id in track_ids:
            conn.execute("UPDATE tracks SET genre = ?, manual_fields = ?, changed_at = ? WHERE id = ?",
                         (genre, _set_manual(conn, track_id, "genre", True), now, track_id))


def move_track(track_id, new_path):
    """El archivo de una ficha ha cambiado de sitio (lo movió `modules/organize.py`): la ficha y sus entradas de
    tracklist pasan a `new_path`, con su id y sus datos. Devuelve False si la ficha ya no existe.

    Lanza sqlite3.IntegrityError si otra ficha ya tiene esa ruta.
    """
    conn = _writable()
    key = path_key(new_path)
    with transaction(conn):
        row = conn.execute("SELECT path_key FROM tracks WHERE id = ?", (track_id,)).fetchone()
        if row is None:
            return False
        conn.execute("UPDATE tracks SET path = ?, path_key = ?, missing = 0, changed_at = ? WHERE id = ?",
                     (new_path, key, _now(), track_id))
        conn.execute("UPDATE playlist_entries SET path = ?, path_key = ?, track_id = ? "
                     "WHERE track_id = ? OR (track_id IS NULL AND path_key = ?)",
                     (new_path, key, track_id, track_id, row[0]))
    return True


ORGANIZE_KEY = "organize_log"


def organize_log():
    """Lo que ha movido «Ordenar carpetas», del más antiguo al último (lo escribe `modules/organize.py`). Va en
    `meta` y no en una tabla nueva: así no sube el esquema y una versión anterior de la app puede seguir escribiendo."""
    row = connection().execute("SELECT value FROM meta WHERE key = ?", (ORGANIZE_KEY,)).fetchone()
    return json.loads(row[0]) if row else []


def save_organize_log(batches):
    conn = _writable()
    with transaction(conn):
        conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
                     (ORGANIZE_KEY, json.dumps(batches, ensure_ascii=False)))
