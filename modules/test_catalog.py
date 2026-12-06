"""Pruebas del catálogo en SQLite (modules/catalog.py). Solo librería estándar; nunca el catálogo real."""
import os
import sqlite3
import sys
import tempfile
import threading
import tomllib
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp()
os.environ["FLET_APP_STORAGE_DATA"] = os.path.join(TMP, "store")

from modules import catalog  # noqa: E402
from modules import data_store as ds  # noqa: E402


def _shape_of(file):
    conn = sqlite3.connect(file)
    try:
        return catalog._shape(conn)
    finally:
        conn.close()


def version_of(file):
    conn = sqlite3.connect(file)
    try:
        return conn.execute("PRAGMA user_version").fetchone()[0]
    finally:
        conn.close()


def tables_of(file):
    conn = sqlite3.connect(file)
    try:
        return sorted(r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'"))
    finally:
        conn.close()


class CatalogCase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(dir=TMP)
        patcher = mock.patch.object(ds, "BASE_DIR", self.dir)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(catalog.close_all)
        catalog.close_all()

    def reopen(self):
        catalog.close_all()
        return catalog.connection()


class NewCatalogTests(CatalogCase):
    def test_a_new_catalog_is_created_in_the_data_folder_at_the_current_version(self):
        conn = catalog.connection()
        self.assertEqual(catalog.path(), os.path.join(self.dir, "artist_os_catalog.db"))
        self.assertTrue(os.path.exists(catalog.path()))
        self.assertEqual(catalog._version(conn), catalog.SCHEMA_VERSION)
        self.assertEqual(conn.execute("PRAGMA journal_mode").fetchone()[0], "wal")
        self.assertEqual(conn.execute("PRAGMA foreign_keys").fetchone()[0], 1)
        self.assertIsNotNone(conn.execute("SELECT value FROM meta WHERE key='created_at'").fetchone())
        self.assertFalse(catalog.is_read_only())

    def test_a_new_catalog_needs_no_backup(self):
        catalog.connection()
        self.assertFalse(os.path.exists(catalog.backup_dir()))

    def test_reopening_keeps_the_data_and_makes_no_backup(self):
        conn = catalog.connection()
        conn.execute("INSERT INTO meta (key, value) VALUES ('nota', 'hola')")
        conn = self.reopen()
        self.assertEqual(conn.execute("SELECT value FROM meta WHERE key='nota'").fetchone()[0], "hola")
        self.assertFalse(os.path.exists(catalog.backup_dir()))

    def test_the_same_thread_gets_the_same_connection(self):
        self.assertIs(catalog.connection(), catalog.connection())

    def test_a_transaction_is_all_or_nothing(self):
        conn = catalog.connection()
        with self.assertRaises(ZeroDivisionError):
            with catalog.transaction(conn):
                conn.execute("INSERT INTO meta (key, value) VALUES ('a', '1')")
                1 / 0
        self.assertIsNone(conn.execute("SELECT value FROM meta WHERE key='a'").fetchone())
        with catalog.transaction(conn):
            conn.execute("INSERT INTO meta (key, value) VALUES ('a', '1')")
        self.assertEqual(conn.execute("SELECT value FROM meta WHERE key='a'").fetchone()[0], "1")


def _add_notes(conn):
    conn.execute("CREATE TABLE notes (id INTEGER PRIMARY KEY, text TEXT)")
    conn.execute("INSERT INTO notes (text) VALUES ('migrada')")


def _fails_halfway(conn):
    conn.execute("CREATE TABLE half (id INTEGER)")
    raise RuntimeError("fallo a mitad de la migración")


class MigrationTests(CatalogCase):
    def setUp(self):
        super().setUp()
        conn = catalog.connection()
        conn.execute("INSERT INTO meta (key, value) VALUES ('nota', 'de antes')")
        catalog.close_all()

    def upgrade(self, migration):
        migrations = dict(catalog._MIGRATIONS)
        migrations[catalog.SCHEMA_VERSION] = migration
        return mock.patch.multiple(catalog, SCHEMA_VERSION=catalog.SCHEMA_VERSION + 1, _MIGRATIONS=migrations)

    def test_a_migration_backs_up_first(self):
        before = catalog.SCHEMA_VERSION
        with self.upgrade(_add_notes):
            conn = catalog.connection()
            self.assertEqual(catalog._version(conn), before + 1)
            self.assertEqual(conn.execute("SELECT text FROM notes").fetchone()[0], "migrada")
        backup = os.path.join(catalog.backup_dir(), f"artist_os_catalog.v{before}.db")
        self.assertTrue(os.path.exists(backup))
        self.assertEqual(version_of(backup), before)
        self.assertNotIn("notes", tables_of(backup))
        conn = sqlite3.connect(backup)
        self.assertEqual(conn.execute("SELECT value FROM meta WHERE key='nota'").fetchone()[0], "de antes")
        conn.close()

    def test_a_failed_migration_leaves_everything_as_it_was(self):
        before = catalog.SCHEMA_VERSION
        with self.upgrade(_fails_halfway):
            with self.assertRaises(RuntimeError):
                catalog.connection()
            catalog.close_all()
        self.assertEqual(version_of(catalog.path()), before)
        self.assertNotIn("half", tables_of(catalog.path()))
        conn = catalog.connection()                      # la app sin la migración sigue funcionando
        self.assertEqual(conn.execute("SELECT value FROM meta WHERE key='nota'").fetchone()[0], "de antes")

    def test_a_failed_migration_is_retried_next_time(self):
        with self.upgrade(_fails_halfway):
            with self.assertRaises(RuntimeError):
                catalog.connection()
            with self.assertRaises(RuntimeError):
                catalog.connection()                     # no se queda como «preparado»

    def test_if_the_backup_fails_nothing_is_migrated(self):
        before = catalog.SCHEMA_VERSION
        with self.upgrade(_add_notes), mock.patch.object(catalog, "_backup", side_effect=OSError("disco lleno")):
            with self.assertRaises(OSError):
                catalog.connection()
            catalog.close_all()
        self.assertEqual(version_of(catalog.path()), before)
        self.assertNotIn("notes", tables_of(catalog.path()))

    def test_a_failure_creating_a_new_catalog_leaves_no_file(self):
        empty = tempfile.mkdtemp(dir=TMP)
        with mock.patch.object(ds, "BASE_DIR", empty), \
                mock.patch.dict(catalog._MIGRATIONS, {0: _fails_halfway}):
            catalog.close_all()
            with self.assertRaises(RuntimeError):
                catalog.connection()
        self.assertEqual([f for f in os.listdir(empty) if f.startswith("artist_os_catalog")], [])


class SchemaTests(CatalogCase):
    def test_a_version_1_catalog_gets_folders_and_tracks_keeping_its_data(self):
        """El catálogo de las tareas 6 y 7 (versión 1) pasa a la 2 con copia previa."""
        conn = sqlite3.connect(catalog.path())
        catalog._create_v1(conn)
        conn.execute("INSERT INTO meta (key, value) VALUES ('nota', 'de la versión 1')")
        conn.execute("PRAGMA user_version = 1")
        conn.commit()
        conn.close()
        conn = catalog.connection()
        self.assertEqual(catalog._version(conn), catalog.SCHEMA_VERSION)
        self.assertEqual(conn.execute("SELECT value FROM meta WHERE key='nota'").fetchone()[0], "de la versión 1")
        self.assertEqual(catalog.folders(), [])
        self.assertEqual(catalog.tracks(), [])
        backup = os.path.join(catalog.backup_dir(), "artist_os_catalog.v1.db")
        self.assertEqual(version_of(backup), 1)
        self.assertEqual(tables_of(backup), ["meta"])

    def test_a_version_2_catalog_gets_tracklists_keeping_its_tracks(self):
        """El catálogo de las tareas 8 y 9 (versión 2) pasa a la 3 con copia previa."""
        conn = sqlite3.connect(catalog.path())
        catalog._create_v1(conn)
        catalog._create_v2(conn)
        _add_folder_and_tracks(conn)
        conn.execute("PRAGMA user_version = 2")
        conn.commit()
        conn.close()
        conn = catalog.connection()
        self.assertEqual(catalog._version(conn), catalog.SCHEMA_VERSION)
        self.assertEqual(len(catalog.tracks()), 2)
        self.assertEqual(catalog.playlists(), [])
        self.assertIsNone(catalog.legacy_import_done())
        backup = os.path.join(catalog.backup_dir(), "artist_os_catalog.v2.db")
        self.assertEqual(version_of(backup), 2)
        self.assertEqual(tables_of(backup), ["folders", "meta", "tracks"])

    def test_a_version_3_catalog_gets_types_and_tags_keeping_everything(self):
        """El catálogo de la tarea 10 (versión 3) pasa a la 4 con copia previa: tipos iniciales, ninguna
        ficha con tipo ni etiquetas, y las tracklists intactas."""
        conn = sqlite3.connect(catalog.path())
        for create in (catalog._create_v1, catalog._create_v2, catalog._create_v3):
            create(conn)
        _add_folder_and_tracks(conn)
        _add_playlist(conn)
        conn.execute("PRAGMA user_version = 3")
        conn.commit()
        conn.close()
        conn = catalog.connection()
        self.assertEqual(catalog._version(conn), catalog.SCHEMA_VERSION)
        self.assertEqual([(t["builtin"], t["name"]) for t in catalog.types()],
                         [(b, "") for b in catalog.BUILTIN_TYPES])
        self.assertEqual(catalog.tags(), [])
        self.assertEqual([t["type"] for t in catalog.tracks()], [None, None])
        self.assertEqual([f["default_type_id"] for f in catalog.folders()], [None])
        self.assertEqual(len(catalog.playlist_entries("pl_1")), 1)
        backup = os.path.join(catalog.backup_dir(), "artist_os_catalog.v3.db")
        self.assertEqual(version_of(backup), 3)
        self.assertNotIn("types", tables_of(backup))

    def test_a_version_4_catalog_gets_origin_and_license_keeping_everything(self):
        """El catálogo de la tarea 12 (versión 4) pasa a la 5 con copia previa: las fichas quedan sin origen ni
        licencia y conservan su tipo, sus etiquetas y sus tracklists."""
        conn = sqlite3.connect(catalog.path())
        for create in (catalog._create_v1, catalog._create_v2, catalog._create_v3, catalog._create_v4):
            create(conn)
        _add_folder_and_tracks(conn)
        _add_playlist(conn)
        conn.execute("INSERT INTO tags (name, name_key, added_at) VALUES ('directo', 'directo', 'x')")
        conn.execute("INSERT INTO track_tags (track_id, tag_id) SELECT id, 1 FROM tracks")
        conn.execute("PRAGMA user_version = 4")
        conn.commit()
        conn.close()
        conn = catalog.connection()
        self.assertEqual(catalog._version(conn), catalog.SCHEMA_VERSION)
        for track in catalog.tracks():
            self.assertEqual([track[n] for n in catalog.LICENSE_FIELDS], [""] * 5)
        self.assertEqual(len(catalog.track_tag_ids()), 2)
        self.assertEqual(len(catalog.playlist_entries("pl_1")), 1)
        backup = os.path.join(catalog.backup_dir(), "artist_os_catalog.v4.db")
        self.assertEqual(version_of(backup), 4)
        self.assertNotIn("license_type", _shape_of(backup)["tracks"])

    def test_removing_a_folder_keeps_the_tracklist_entries_without_their_track(self):
        conn = catalog.connection()
        _add_folder_and_tracks(conn)
        _add_playlist(conn)
        conn.execute("DELETE FROM folders WHERE id = 7")
        [entry] = catalog.playlist_entries("pl_1")
        self.assertIsNone(entry["track_id"])
        self.assertEqual(entry["title"], "Guardado «ñ»")

    def test_removing_a_tracklist_removes_its_entries(self):
        conn = catalog.connection()
        _add_folder_and_tracks(conn)
        _add_playlist(conn)
        conn.execute("DELETE FROM playlists WHERE id = 'pl_1'")
        self.assertEqual(conn.execute("SELECT count(*) FROM playlist_entries").fetchone()[0], 0)
        self.assertEqual(len(catalog.tracks()), 2)

    def test_removing_a_folder_removes_its_tracks(self):
        conn = catalog.connection()
        _add_folder_and_tracks(conn)
        self.assertEqual(catalog.removal_impact(7), {"tracks": 2, "manual": 1})
        conn.execute("DELETE FROM folders WHERE id = 7")
        self.assertEqual(conn.execute("SELECT count(*) FROM tracks").fetchone()[0], 0)

    def test_two_tracks_cannot_share_a_path(self):
        conn = catalog.connection()
        _add_folder_and_tracks(conn)
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute("UPDATE tracks SET path_key = 'd:\\música «ñ»\\a.mp3'")


class NewerCatalogTests(CatalogCase):
    def test_a_catalog_from_a_newer_app_is_not_touched(self):
        conn = sqlite3.connect(catalog.path())
        conn.execute("CREATE TABLE futuro (x TEXT)")
        conn.execute("INSERT INTO futuro VALUES ('dato')")
        conn.execute(f"PRAGMA user_version = {catalog.SCHEMA_VERSION + 5}")
        conn.commit()
        conn.close()
        conn = catalog.connection()
        self.assertTrue(catalog.is_read_only())
        self.assertEqual(conn.execute("SELECT x FROM futuro").fetchone()[0], "dato")
        with self.assertRaises(sqlite3.OperationalError):
            conn.execute("INSERT INTO futuro VALUES ('no')")
        catalog.close_all()
        self.assertEqual(version_of(catalog.path()), catalog.SCHEMA_VERSION + 5)
        self.assertEqual(tables_of(catalog.path()), ["futuro"])
        self.assertFalse(os.path.exists(catalog.backup_dir()))


class ThreadTests(CatalogCase):
    def test_each_thread_has_its_own_connection_and_they_see_each_other(self):
        main = catalog.connection()
        main.execute("CREATE TABLE n (v INTEGER)")
        seen, errors = [], []

        def writer(start):
            try:
                conn = catalog.connection()
                seen.append(conn)
                for i in range(start, start + 50):
                    conn.execute("INSERT INTO n VALUES (?)", (i,))
            except Exception as exc:          # pragma: no cover - se comprueba abajo
                errors.append(exc)

        threads = [threading.Thread(target=writer, args=(k * 100,)) for k in range(4)]
        for t in threads:
            t.start()
        for _ in range(50):                   # se lee a la vez que escriben
            main.execute("SELECT count(*) FROM n").fetchone()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        self.assertEqual(len({id(c) for c in seen} | {id(main)}), 5)
        self.assertEqual(main.execute("SELECT count(*) FROM n").fetchone()[0], 200)

    def test_after_closing_other_threads_get_a_new_connection(self):
        got = []
        worker = threading.Thread(target=lambda: got.append(catalog.connection()))
        worker.start(); worker.join()
        old = got[0]
        catalog.close_all()
        with self.assertRaises(sqlite3.ProgrammingError):
            old.execute("SELECT 1")
        self.assertIsNot(catalog.connection(), old)


class CloudTests(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.dict(os.environ, {}, clear=False)
        patcher.start()
        self.addCleanup(patcher.stop)
        for var in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial"):
            os.environ.pop(var, None)

    def test_folders_of_known_services(self):
        cases = {
            os.path.join("C:", os.sep, "Users", "ana", "OneDrive", "Documentos", "flet", "artistos"): "OneDrive",
            os.path.join("C:", os.sep, "Users", "ana", "OneDrive - Empresa", "Documentos"): "OneDrive",
            os.path.join("C:", os.sep, "Users", "ana", "Dropbox", "datos"): "Dropbox",
            os.path.join("G:", os.sep, "Mi unidad", "datos"): "Google Drive",
            os.path.join("C:", os.sep, "Users", "ana", "iCloudDrive", "datos"): "iCloud",
        }
        for folder, service in cases.items():
            self.assertEqual(catalog.cloud_service(folder), service, folder)

    def test_ordinary_folders(self):
        for folder in (os.path.join("C:", os.sep, "Proyectos", "ArtistOS"),
                       os.path.join("C:", os.sep, "Users", "ana", "Documents", "flet", "artistos"),
                       os.path.join(os.sep, "data", "user", "0", "io.github.ethanlase.artistos", "files"),
                       os.path.join("C:", os.sep, "Users", "ana", "MisOneDriveViejos")):
            self.assertIsNone(catalog.cloud_service(folder), folder)

    def test_the_onedrive_variable_counts_even_with_another_name(self):
        root = os.path.join(TMP, "Nube de Ana")
        os.environ["OneDrive"] = root
        self.assertEqual(catalog.cloud_service(os.path.join(root, "Documentos")), "OneDrive")
        self.assertIsNone(catalog.cloud_service(root + "2"))

    def test_opening_in_the_cloud_warns_but_works(self):
        folder = os.path.join(tempfile.mkdtemp(dir=TMP), "Dropbox", "datos")
        with mock.patch.object(ds, "BASE_DIR", folder), self.assertLogs("artistos.catalog", "WARNING") as logs:
            catalog.close_all()
            self.addCleanup(catalog.close_all)
            catalog.connection()
        self.assertTrue(os.path.exists(os.path.join(folder, "artist_os_catalog.db")))
        self.assertIn("Dropbox", "\n".join(logs.output))


class PackagingTests(unittest.TestCase):
    """El catálogo, sus auxiliares y sus copias nunca viajan en la app (flet build solo excluye rutas exactas)."""

    def test_flet_build_excludes_them(self):
        with open(os.path.join(ROOT, "pyproject.toml"), "rb") as fh:
            exclude = tomllib.load(fh)["tool"]["flet"]["app"]["exclude"]
        expected = [catalog.DB_NAME, catalog.BACKUP_DIR_NAME] + [catalog.DB_NAME + s for s in catalog.AUX_SUFFIXES]
        for name in expected:
            self.assertIn(name, exclude)
        for v in range(ds.SCHEMA_VERSION):            # copias previas a migrar el JSON
            self.assertIn(f"artist_os_data.json.v{v}.bak", exclude)

    def test_git_ignores_them(self):
        with open(os.path.join(ROOT, ".gitignore"), encoding="utf-8") as fh:
            lines = fh.read().splitlines()
        self.assertIn("artist_os_catalog.db*", lines)
        self.assertIn(catalog.BACKUP_DIR_NAME + "/", lines)


# ------------------------------------------------------------------ copia, exportación e importación

def dump(file):
    """Todo lo que hay en una base: versión, tablas con sus columnas y todas sus filas, ordenadas."""
    conn = sqlite3.connect(file)
    try:
        out = {"version": conn.execute("PRAGMA user_version").fetchone()[0]}
        for (name,) in conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"):
            cols = [r[1] for r in conn.execute(f'PRAGMA table_info("{name}")')]
            rows = sorted(conn.execute(f'SELECT * FROM "{name}"').fetchall(), key=repr)
            out[name] = (cols, rows)
        return out
    finally:
        conn.close()


def live_dump():
    """Lo que ve la app ahora mismo (con lo que haya en el -wal)."""
    conn = catalog.connection()
    out = {"version": catalog._version(conn)}
    for (name,) in conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall():
        cols = [r[1] for r in conn.execute(f'PRAGMA table_info("{name}")')]
        rows = sorted(conn.execute(f'SELECT * FROM "{name}"').fetchall(), key=repr)
        out[name] = (cols, rows)
    return out


def _add_extra(conn):
    """Una tabla más, como las que irán añadiendo las tareas siguientes."""
    conn.execute("CREATE TABLE extra (id INTEGER PRIMARY KEY, name TEXT NOT NULL, weight REAL, raw BLOB)")


def _add_folder_and_tracks(conn):
    """Filas de las tablas de la tarea 8, con valores de todo tipo (también NULL y textos raros)."""
    conn.execute("INSERT INTO folders (id, path, path_key, missing, added_at, scanned_at) "
                 "VALUES (7, 'D:\\Música «ñ»', 'd:\\música «ñ»', 1, '2026-12-04T10:00:00Z', NULL)")
    conn.executemany(
        "INSERT INTO tracks (id, folder_id, path, path_key, size, mtime_ns, fingerprint, fp_version, title, artist, "
        "album, genre, bpm, musical_key, duration, manual_fields, missing, added_at, changed_at) "
        "VALUES (?, 7, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '2026-12-04T10:00:00Z', '2026-12-04T11:00:00Z')",
        [("6f1c0d7e-0000-4000-8000-000000000001", "D:\\Música «ñ»\\a.mp3", "d:\\música «ñ»\\a.mp3", 2**40,
          1_700_000_000_123_456_789, "ab" * 32, 1, "Título «ñ»", "Artista", "", "Trap", 92, "Am", 183.25,
          '["title"]', 0),
         ("6f1c0d7e-0000-4000-8000-000000000002", "D:\\Música «ñ»\\roto.flac", "d:\\música «ñ»\\roto.flac", 0,
          0, None, 1, "", "", "", "", None, "", 0.0, "[]", 1)])


def _add_playlist(conn):
    """Filas de las tablas de la tarea 10 (necesita las de `_add_folder_and_tracks`)."""
    conn.execute("INSERT INTO playlists (id, name, position, added_at, changed_at) "
                 "VALUES ('pl_1', 'Bolo «ñ»', 0, '2026-12-04T10:00:00Z', '2026-12-04T10:00:00Z')")
    conn.execute(
        "INSERT INTO playlist_entries (playlist_id, position, track_id, path, path_key, title, artist, album, genre, "
        "bpm, musical_key, duration) VALUES ('pl_1', 0, '6f1c0d7e-0000-4000-8000-000000000001', "
        "'D:\\Música «ñ»\\a.mp3', 'd:\\música «ñ»\\a.mp3', 'Guardado «ñ»', '', '', '', NULL, 'Am', 183.25)")
    conn.execute("INSERT INTO legacy_analysis (path_key, path, bpm, musical_key, duration) "
                 "VALUES ('e:\\otro.wav', 'E:\\otro.wav', 140, '', 0)")


class TransferCase(CatalogCase):
    def setUp(self):
        super().setUp()
        self.out = tempfile.mkdtemp(dir=TMP)          # donde el usuario guarda y elige archivos

    def file(self, name):
        return os.path.join(self.out, name)

    def fill(self, label):
        conn = catalog.connection()
        with catalog.transaction(conn):
            conn.execute("DELETE FROM meta WHERE key LIKE 'k%'")
            conn.executemany("INSERT INTO meta (key, value) VALUES (?, ?)",
                             [(f"k{i}", f"{label} {i} · ñ á «»") for i in range(50)])

    def export(self, name="copia.db"):
        return catalog.export_to(self.file(name))

    def import_backups(self):
        if not os.path.isdir(catalog.backup_dir()):
            return []
        return sorted(n for n in os.listdir(catalog.backup_dir()) if n.startswith(catalog.IMPORT_BACKUP_PREFIX))

    def assert_unchanged(self, before, reason, src):
        with self.assertRaises(catalog.CatalogFileError) as cm:
            catalog.import_from(src)
        self.assertEqual(cm.exception.reason, reason)
        self.assertEqual(live_dump(), before)
        self.assertEqual(self.import_backups(), [])
        if os.path.isdir(catalog.backup_dir()):
            self.assertEqual([n for n in os.listdir(catalog.backup_dir()) if n.startswith("import.tmp")], [])


class ExportTests(TransferCase):
    def test_the_export_is_one_self_contained_file_with_everything(self):
        self.fill("a")
        dest = self.export()
        self.assertEqual(dest, self.file("copia.db"))
        self.assertEqual(dump(dest), live_dump())
        for suffix in catalog.AUX_SUFFIXES:
            self.assertFalse(os.path.exists(dest + suffix))
        conn = sqlite3.connect(dest)
        try:
            self.assertEqual(conn.execute("PRAGMA journal_mode").fetchone()[0], "delete")
        finally:
            conn.close()

    def test_the_extension_is_added_if_missing(self):
        self.assertEqual(catalog.export_to(self.file("sin_extension")), self.file("sin_extension.db"))
        self.assertTrue(os.path.exists(self.file("sin_extension.db")))

    def test_it_includes_what_has_not_reached_the_main_file(self):
        conn = catalog.connection()
        conn.execute("PRAGMA wal_autocheckpoint=0")       # todo se queda en el -wal
        conn.execute("INSERT INTO meta (key, value) VALUES ('solo_en_wal', 'sí')")
        self.assertIn(("solo_en_wal", "sí"), dump(self.export())["meta"][1])

    def test_it_never_writes_over_the_catalog(self):
        catalog.connection()
        with self.assertRaises(catalog.CatalogFileError) as cm:
            catalog.export_to(catalog.path())
        self.assertEqual(cm.exception.reason, "same_file")
        with self.assertRaises(catalog.CatalogFileError):
            catalog.backup_to(catalog.path() + "-wal")


class RoundTripTests(TransferCase):
    def test_export_then_import_loses_nothing(self):
        self.fill("original")
        exported = dump(self.export())
        self.fill("cambiado")
        catalog.connection().execute("INSERT INTO meta (key, value) VALUES ('sobra', 'x')")
        catalog.import_from(self.file("copia.db"))
        self.assertEqual(live_dump(), exported)

    def test_every_table_travels_with_every_kind_of_value(self):
        """La regla de la tarea 7: toda tabla nueva entra en la exportación sin tocar nada."""
        migrations = dict(catalog._MIGRATIONS)
        migrations[catalog.SCHEMA_VERSION] = _add_extra
        with mock.patch.multiple(catalog, SCHEMA_VERSION=catalog.SCHEMA_VERSION + 1, _MIGRATIONS=migrations):
            catalog.close_all()
            conn = catalog.connection()
            conn.executemany("INSERT INTO extra (name, weight, raw) VALUES (?, ?, ?)",
                             [("trap", 0.5, b"\x00\xff"), ("boom bap", None, None), ("lo-fi «ñ»", -1e300, b"")])
            _add_folder_and_tracks(conn)
            _add_playlist(conn)
            exported = dump(self.export())
            conn.execute("DELETE FROM extra")
            conn.execute("DELETE FROM folders")
            conn.execute("DELETE FROM playlists")
            conn.execute("DELETE FROM legacy_analysis")
            catalog.import_from(self.file("copia.db"))
            self.assertEqual(live_dump(), exported)
            self.assertEqual(len(exported["extra"][1]), 3)
            self.assertEqual((len(exported["folders"][1]), len(exported["tracks"][1])), (1, 2))
            self.assertEqual((len(exported["playlists"][1]), len(exported["playlist_entries"][1]),
                              len(exported["legacy_analysis"][1])), (1, 1, 1))
            catalog.close_all()

    def test_the_previous_catalog_is_kept(self):
        self.fill("original")
        self.export()
        self.fill("el de antes")
        before = live_dump()
        backup = catalog.import_from(self.file("copia.db"))
        self.assertEqual(os.path.dirname(backup), catalog.backup_dir())
        self.assertEqual(dump(backup), before)

    def test_the_catalog_stays_in_wal_and_other_threads_see_the_import(self):
        self.fill("original")
        self.export()
        self.fill("cambiado")
        seen = {}

        def other():
            conn = catalog.connection()
            seen["before"] = conn.execute("SELECT value FROM meta WHERE key='k1'").fetchone()[0]
            ready.set()
            imported.wait(5)
            seen["after"] = conn.execute("SELECT value FROM meta WHERE key='k1'").fetchone()[0]

        ready, imported = threading.Event(), threading.Event()
        thread = threading.Thread(target=other)
        thread.start()
        ready.wait(5)
        catalog.import_from(self.file("copia.db"))
        imported.set()
        thread.join(5)
        self.assertEqual(seen, {"before": "cambiado 1 · ñ á «»", "after": "original 1 · ñ á «»"})
        conn = catalog.connection()
        self.assertEqual(conn.execute("PRAGMA journal_mode").fetchone()[0], "wal")
        self.assertEqual(conn.execute("PRAGMA integrity_check").fetchone()[0], "ok")

    def test_the_chosen_file_is_not_modified(self):
        self.fill("original")
        self.export()
        with open(self.file("copia.db"), "rb") as fh:
            before = fh.read()
        catalog.import_from(self.file("copia.db"))
        with open(self.file("copia.db"), "rb") as fh:
            self.assertEqual(fh.read(), before)

    def test_only_the_last_import_backups_are_kept(self):
        self.export()
        for _ in range(catalog.IMPORT_BACKUPS_KEPT + 3):
            catalog.import_from(self.file("copia.db"))
        self.assertEqual(len(self.import_backups()), catalog.IMPORT_BACKUPS_KEPT)

    def test_check_file_changes_nothing(self):
        self.fill("original")
        self.export()
        self.fill("cambiado")
        before = live_dump()
        catalog.check_file(self.file("copia.db"))
        self.assertEqual(live_dump(), before)
        self.assertEqual(self.import_backups(), [])
        with self.assertRaises(catalog.CatalogFileError):
            catalog.check_file(self.file("no_existe.db"))


class BadFileTests(TransferCase):
    def setUp(self):
        super().setUp()
        self.fill("mío")
        self.before = live_dump()

    def write(self, name, data):
        with open(self.file(name), "wb") as fh:
            fh.write(data)
        return self.file(name)

    def test_a_missing_file(self):
        self.assert_unchanged(self.before, "unreadable", self.file("no_existe.db"))

    def test_a_file_that_is_not_sqlite(self):
        self.assert_unchanged(self.before, "damaged", self.write("texto.db", "no soy una base".encode()))
        self.assert_unchanged(self.before, "damaged", self.write("vacio.db", b""))

    def test_a_cut_file(self):
        with open(self.export(), "rb") as fh:
            data = fh.read()
        self.assert_unchanged(self.before, "damaged", self.write("cortado.db", data[:len(data) // 2]))

    def test_a_file_with_damaged_pages(self):
        conn = catalog.connection()
        conn.executemany("INSERT INTO meta (key, value) VALUES (?, ?)", [(f"z{i}", "x" * 200) for i in range(200)])
        self.before = live_dump()
        with open(self.export(), "rb") as fh:
            data = bytearray(fh.read())
        size = int.from_bytes(data[16:18], "big")
        data[size + 8:size * 3] = b"\xa5" * (size * 2 - 8)      # pisa casi todo de las páginas 2 y 3
        self.assert_unchanged(self.before, "damaged", self.write("danado.db", bytes(data)))

    def test_a_sqlite_file_from_another_program(self):
        conn = sqlite3.connect(self.file("otra.db"))
        conn.execute("CREATE TABLE contactos (nombre TEXT)")
        conn.execute("PRAGMA user_version = 1")
        conn.commit()
        conn.close()
        self.assert_unchanged(self.before, "not_catalog", self.file("otra.db"))

    def test_a_catalog_with_extra_tables_is_not_accepted(self):
        dest = self.export()
        conn = sqlite3.connect(dest)
        conn.execute("CREATE TABLE intrusa (x)")
        conn.commit()
        conn.close()
        self.assert_unchanged(self.before, "not_catalog", dest)

    def test_a_file_without_version(self):
        dest = self.export()
        conn = sqlite3.connect(dest)
        conn.execute("PRAGMA user_version = 0")
        conn.close()
        self.assert_unchanged(self.before, "not_catalog", dest)

    def test_a_catalog_from_a_newer_app(self):
        dest = self.export()
        conn = sqlite3.connect(dest)
        conn.execute(f"PRAGMA user_version = {catalog.SCHEMA_VERSION + 1}")
        conn.close()
        self.assert_unchanged(self.before, "newer", dest)

    def test_the_catalog_itself(self):
        self.assert_unchanged(self.before, "same_file", catalog.path())

    def test_if_the_backup_fails_nothing_changes(self):
        src = self.export()
        self.fill("otro")
        before = live_dump()
        real = catalog._copy_db

        def fail_on_backup(conn, target):
            if os.path.basename(target).startswith(catalog.IMPORT_BACKUP_PREFIX):
                raise OSError("disco lleno")
            return real(conn, target)

        with mock.patch.object(catalog, "_copy_db", side_effect=fail_on_backup), self.assertRaises(OSError):
            catalog.import_from(src)
        self.assertEqual(live_dump(), before)


class OtherVersionTests(TransferCase):
    def upgrade(self, migration):
        migrations = dict(catalog._MIGRATIONS)
        migrations[catalog.SCHEMA_VERSION] = migration
        return mock.patch.multiple(catalog, SCHEMA_VERSION=catalog.SCHEMA_VERSION + 1, _MIGRATIONS=migrations)

    def test_an_older_export_is_brought_up_to_date(self):
        self.fill("antiguo")
        src = self.export()
        catalog.close_all()
        with self.upgrade(_add_notes):
            catalog.connection().execute("DELETE FROM notes")
            catalog.import_from(src)
            now = live_dump()
            self.assertEqual(now["version"], catalog.SCHEMA_VERSION)
            self.assertEqual(now["notes"][1], [(1, "migrada")])
            self.assertIn(("k3", "antiguo 3 · ñ á «»"), now["meta"][1])
            catalog.close_all()
        self.assertEqual(version_of(src), catalog.SCHEMA_VERSION)   # el archivo elegido sigue igual

    def test_an_older_export_that_cannot_be_migrated_changes_nothing(self):
        src = self.export()
        catalog.close_all()
        with self.upgrade(_add_notes):
            catalog.connection()                      # el catálogo ya está en la versión nueva
            catalog.close_all()
        with self.upgrade(_fails_halfway):
            before = live_dump()
            with self.assertLogs("artistos.catalog", "WARNING"):
                self.assert_unchanged(before, "migration_failed", src)
            catalog.close_all()

    def test_nothing_is_imported_over_a_catalog_from_a_newer_app(self):
        src = self.export()
        conn = catalog.connection()
        conn.execute(f"PRAGMA user_version = {catalog.SCHEMA_VERSION + 3}")
        catalog.close_all()
        with self.assertRaises(catalog.CatalogFileError) as cm:
            catalog.import_from(src)
        self.assertEqual(cm.exception.reason, "read_only")
        self.assertEqual(version_of(catalog.path()), catalog.SCHEMA_VERSION + 3)


if __name__ == "__main__":
    unittest.main()


# ------------------------------------------------------------------ tipos y etiquetas (tarea 12)

def _rec(path, title="", genre="", fingerprint=None):
    return {"path": path, "size": 100, "mtime_ns": 1, "fingerprint": fingerprint, "fp_version": 1,
            "title": title, "artist": "", "album": "", "genre": genre, "bpm": None, "musical_key": "",
            "duration": 0.0}


class LabelCase(CatalogCase):
    def setUp(self):
        super().setUp()
        self.music = tempfile.mkdtemp(dir=TMP)
        self.folder = catalog.add_folder(self.music)["id"]
        res = catalog.save_scanned(self.folder, new=[_rec(os.path.join(self.music, f"{n}.mp3"), title=n)
                                                     for n in ("uno", "dos", "tres")])
        self.ids = dict(zip(("uno", "dos", "tres"), res["new_ids"]))
        self.beat = catalog.builtin_type_id("beat")
        self.song = catalog.builtin_type_id("own_song")

    def type_of(self, name):
        return catalog.get_track(self.ids[name])["type"]

    def rescan(self):
        """Un reescaneo en el que los archivos han cambiado (otra fecha y otro género)."""
        changed = [(self.ids[n], dict(_rec(os.path.join(self.music, f"{n}.mp3"), title=n, genre="trap"),
                                      mtime_ns=2)) for n in self.ids]
        return catalog.save_scanned(self.folder, changed=changed)


class TypeTests(LabelCase):
    def test_the_initial_types_are_there_in_order(self):
        self.assertEqual([t["builtin"] for t in catalog.types()], list(catalog.BUILTIN_TYPES))
        self.assertTrue(all(t["tracks"] == 0 for t in catalog.types()))

    def test_renaming_an_initial_type_keeps_how_the_app_recognizes_it(self):
        catalog.rename_type(self.beat, "Instrumentales")
        self.assertEqual(catalog.builtin_type_id("beat"), self.beat)
        [beat] = [t for t in catalog.types() if t["id"] == self.beat]
        self.assertEqual((beat["builtin"], beat["name"]), ("beat", "Instrumentales"))
        catalog.set_tracks_type([self.ids["uno"]], self.beat)
        self.assertEqual(self.type_of("uno"), catalog.builtin_type_id("beat"))

    def test_an_initial_type_goes_back_to_its_name_with_an_empty_one(self):
        catalog.rename_type(self.beat, "Instrumentales")
        catalog.rename_type(self.beat, "  ")
        self.assertEqual(catalog.types()[0]["name"], "")

    def test_a_custom_type_needs_a_name_and_a_new_one(self):
        own = catalog.add_type("  Acapellas  ")
        self.assertEqual(catalog.types()[-1], {"id": own, "builtin": None, "name": "Acapellas", "position": 4,
                                                "tracks": 0})
        for bad, reason in (("", "empty"), ("ACAPELLAS", "duplicate"), ("acápellas", "duplicate")):
            with self.subTest(bad=bad), self.assertRaises(catalog.LabelError) as cm:
                catalog.add_type(bad)
            self.assertEqual(cm.exception.reason, reason)
        with self.assertRaises(catalog.LabelError) as cm:
            catalog.rename_type(own, "")
        self.assertEqual(cm.exception.reason, "empty")
        catalog.rename_type(own, "acapellas")             # el mismo, con otras mayúsculas: vale
        catalog.rename_type(self.beat, "Bases")
        with self.assertRaises(catalog.LabelError) as cm:
            catalog.rename_type(own, "bases")
        self.assertEqual(cm.exception.reason, "duplicate")

    def test_a_folder_type_reaches_its_tracks_unless_chosen_by_hand(self):
        catalog.set_tracks_type([self.ids["uno"]], self.song)
        catalog.set_folder_type(self.folder, self.beat)
        self.assertEqual([self.type_of(n) for n in ("uno", "dos", "tres")], [self.song, self.beat, self.beat])
        self.assertEqual(catalog.folders()[0]["default_type_id"], self.beat)
        counts = {t["id"]: t["tracks"] for t in catalog.types()}
        self.assertEqual((counts[self.beat], counts[self.song]), (2, 1))
        catalog.set_folder_type(self.folder, None)
        self.assertEqual([self.type_of(n) for n in ("uno", "dos", "tres")], [self.song, None, None])

    def test_without_type_on_purpose_and_back_to_the_folder_type(self):
        catalog.set_folder_type(self.folder, self.beat)
        catalog.set_tracks_type([self.ids["uno"]], None)
        self.assertIsNone(self.type_of("uno"))
        self.assertIn("type", catalog.get_track(self.ids["uno"])["manual_fields"])
        catalog.set_tracks_type([self.ids["uno"]], None, follow_folder=True)
        self.assertEqual(self.type_of("uno"), self.beat)
        self.assertNotIn("type", catalog.get_track(self.ids["uno"])["manual_fields"])

    def test_a_rescan_does_not_undo_types_chosen_by_hand(self):
        catalog.set_folder_type(self.folder, self.beat)
        catalog.set_tracks_type([self.ids["uno"]], self.song)
        catalog.set_tracks_type([self.ids["dos"]], None)
        self.assertEqual(self.rescan()["updated"], 3)
        self.assertEqual([self.type_of(n) for n in ("uno", "dos", "tres")], [self.song, None, self.beat])
        self.assertEqual(catalog.get_track(self.ids["tres"])["genre"], "trap")

    def test_deleting_a_type_in_use(self):
        """Comportamiento definido: las fichas que lo tenían a mano vuelven al tipo de su carpeta; las carpetas
        que lo tenían por defecto se quedan sin, y sus fichas también."""
        own = catalog.add_type("Acapellas")
        other = tempfile.mkdtemp(dir=TMP)
        other_id = catalog.add_folder(other)["id"]
        catalog.save_scanned(other_id, new=[_rec(os.path.join(other, "cuatro.mp3"))])
        catalog.set_folder_type(self.folder, self.beat)
        catalog.set_folder_type(other_id, own)
        catalog.set_tracks_type([self.ids["uno"]], own)
        self.assertEqual(catalog.type_usage(own), {"tracks": 2, "folders": 1})
        self.assertEqual(catalog.delete_type(own), {"tracks": 2, "folders": 1})
        self.assertEqual(self.type_of("uno"), self.beat)
        self.assertNotIn("type", catalog.get_track(self.ids["uno"])["manual_fields"])
        self.assertIsNone(catalog.tracks(other_id)[0]["type"])
        self.assertEqual([f["default_type_id"] for f in catalog.folders() if f["id"] == other_id], [None])
        self.assertNotIn(own, [t["id"] for t in catalog.types()])

    def test_initial_types_cannot_be_deleted_and_unknown_ones_fail(self):
        for type_id, reason in ((self.beat, "builtin"), (999, "unknown")):
            with self.subTest(reason=reason), self.assertRaises(catalog.LabelError) as cm:
                catalog.delete_type(type_id)
            self.assertEqual(cm.exception.reason, reason)
        for call in (lambda: catalog.set_tracks_type([self.ids["uno"]], 999),
                     lambda: catalog.set_folder_type(self.folder, 999),
                     lambda: catalog.set_folder_type(999, self.beat),
                     lambda: catalog.rename_type(999, "x")):
            with self.assertRaises(catalog.LabelError):
                call()
        self.assertEqual(len(catalog.types()), 4)

    def test_absorbing_a_folder_keeps_its_default_type_on_its_tracks(self):
        catalog.set_folder_type(self.folder, self.beat)
        catalog.set_tracks_type([self.ids["uno"]], self.song)
        parent = os.path.dirname(self.music)
        catalog.add_folder(parent)
        self.assertEqual([self.type_of(n) for n in ("uno", "dos", "tres")], [self.song, self.beat, self.beat])

    def test_a_relocated_track_keeps_its_type_and_tags(self):
        tag = catalog.add_tag("directo")
        catalog.set_tracks_type([self.ids["uno"]], self.song)
        catalog.tag_tracks([self.ids["uno"]], tag)
        catalog.finish_folder_scan(self.folder, {catalog.path_key(os.path.join(self.music, n + ".mp3"))
                                                 for n in ("dos", "tres")})
        moved = catalog.save_scanned(self.folder, new=[_rec(os.path.join(self.music, "uno (1).mp3"))])["new_ids"][0]
        catalog.relink(self.ids["uno"], moved)
        track = catalog.get_track(self.ids["uno"])
        self.assertTrue(track["path"].endswith("uno (1).mp3"))
        self.assertEqual(track["type"], self.song)
        self.assertEqual(catalog.track_tag_ids(), {self.ids["uno"]: {tag}})

    def test_a_manual_type_counts_as_lost_when_removing_the_folder(self):
        catalog.set_tracks_type([self.ids["uno"]], self.song)
        catalog.tag_tracks([self.ids["dos"]], catalog.add_tag("x"))
        self.assertEqual(catalog.removal_impact(self.folder), {"tracks": 3, "manual": 2})


class TagTests(LabelCase):
    def test_tags_are_unique_without_case_or_accents(self):
        first = catalog.add_tag("  Directo  ")
        self.assertEqual(catalog.add_tag("DIRÉCTO"), first)
        self.assertEqual(catalog.tags(), [{"id": first, "name": "Directo", "tracks": 0}])
        with self.assertRaises(catalog.LabelError) as cm:
            catalog.add_tag(" ")
        self.assertEqual(cm.exception.reason, "empty")
        self.assertNotEqual(catalog.add_tag("año"), catalog.add_tag("ano"))    # la ñ cuenta

    def test_tagging_and_untagging_several_tracks(self):
        tag = catalog.add_tag("directo")
        both = [self.ids["uno"], self.ids["dos"]]
        self.assertEqual(catalog.tag_tracks(both, tag), 2)
        self.assertEqual(catalog.tag_tracks(both, tag), 0)          # ya la tenían
        self.assertEqual(catalog.tags()[0]["tracks"], 2)
        self.assertEqual(catalog.tag_tracks([self.ids["uno"], "no-existe"], tag, on=False), 1)
        self.assertEqual(catalog.track_tag_ids(), {self.ids["dos"]: {tag}})
        with self.assertRaises(catalog.LabelError):
            catalog.tag_tracks(both, 999)

    def test_renaming_a_tag(self):
        a, b = catalog.add_tag("calle"), catalog.add_tag("noche")
        catalog.rename_tag(a, "Calle")
        with self.assertRaises(catalog.LabelError) as cm:
            catalog.rename_tag(a, "NOCHE")
        self.assertEqual(cm.exception.reason, "duplicate")
        self.assertEqual([t["name"] for t in catalog.tags()], ["Calle", "noche"])
        with self.assertRaises(catalog.LabelError):
            catalog.rename_tag(999, "otra")
        self.assertEqual(b, catalog.add_tag("Noche"))

    def test_deleting_a_tag_in_use_takes_it_off_its_tracks(self):
        tag, keep = catalog.add_tag("directo"), catalog.add_tag("calle")
        catalog.tag_tracks(list(self.ids.values()), tag)
        catalog.tag_tracks([self.ids["uno"]], keep)
        self.assertEqual(catalog.delete_tag(tag), 3)
        self.assertEqual(catalog.track_tag_ids(), {self.ids["uno"]: {keep}})
        with self.assertRaises(catalog.LabelError):
            catalog.delete_tag(tag)

    def test_a_rescan_keeps_tags(self):
        tag = catalog.add_tag("directo")
        catalog.tag_tracks([self.ids["uno"]], tag)
        self.rescan()
        self.assertEqual(catalog.track_tag_ids(), {self.ids["uno"]: {tag}})

    def test_removing_a_folder_removes_the_tags_of_its_tracks_but_not_the_tags(self):
        tag = catalog.add_tag("directo")
        catalog.tag_tracks([self.ids["uno"]], tag)
        catalog.remove_folder(self.folder)
        self.assertEqual(catalog.track_tag_ids(), {})
        self.assertEqual(catalog.tags(), [{"id": tag, "name": "directo", "tracks": 0}])

    def test_a_catalog_from_a_newer_app_cannot_be_labelled(self):
        with mock.patch.object(catalog, "is_read_only", return_value=True):
            for call in (lambda: catalog.add_tag("x"), lambda: catalog.add_type("x"),
                         lambda: catalog.set_tracks_type([self.ids["uno"]], self.beat)):
                with self.assertRaises(catalog.LabelError) as cm:
                    call()
                self.assertEqual(cm.exception.reason, "read_only")


class LicenseTests(LabelCase):
    """Origen y licencia de la ficha (tarea 16, ADR 0017)."""

    def lic(self, name):
        track = catalog.get_track(self.ids[name])
        return {n: track[n] for n in catalog.LICENSE_FIELDS}

    def test_new_tracks_have_no_origin_or_license(self):
        self.assertEqual(self.lic("uno"), dict.fromkeys(catalog.LICENSE_FIELDS, ""))

    def test_saving_only_changes_what_is_given_and_trims_it(self):
        catalog.set_license(self.ids["uno"], origin="  BeatStars – Prod. X ", license_type="lease",
                            license_url="https://example.com/pedido/1")
        catalog.set_license(self.ids["uno"], license_notes="Hasta 10 000 streams", license_file="C:/lic/x.pdf")
        self.assertEqual(self.lic("uno"), {"origin": "BeatStars – Prod. X", "license_type": "lease",
                                           "license_notes": "Hasta 10 000 streams", "license_file": "C:/lic/x.pdf",
                                           "license_url": "https://example.com/pedido/1"})
        self.assertEqual(self.lic("dos"), dict.fromkeys(catalog.LICENSE_FIELDS, ""))
        catalog.set_license(self.ids["uno"], license_type="", license_url="")
        self.assertEqual((self.lic("uno")["license_type"], self.lic("uno")["license_url"]), ("", ""))

    def test_they_are_not_tag_fields_written_by_hand(self):
        catalog.set_license(self.ids["uno"], origin="Propio")
        self.assertEqual(catalog.get_track(self.ids["uno"])["manual_fields"], [])

    def test_wrong_values_change_nothing(self):
        for changes, reason in (({"license_type": "gratis"}, "bad_type"),
                                ({"license_url": "javascript:alert(1)"}, "bad_url"),
                                ({"license_url": "file:///C:/lic.pdf"}, "bad_url"),
                                ({"license_url": "https://"}, "bad_url")):
            with self.assertRaises(catalog.LicenseError) as cm:
                catalog.set_license(self.ids["uno"], origin="no debe quedar", **changes)
            self.assertEqual(cm.exception.reason, reason)
        self.assertEqual(self.lic("uno"), dict.fromkeys(catalog.LICENSE_FIELDS, ""))
        with self.assertRaises(ValueError):
            catalog.set_license(self.ids["uno"], title="no es de licencia")
        with self.assertRaises(catalog.LicenseError) as cm:
            catalog.set_license("no-existe", origin="x")
        self.assertEqual(cm.exception.reason, "unknown")

    def test_every_license_type_is_accepted(self):
        for key in catalog.LICENSE_TYPES:
            catalog.set_license(self.ids["uno"], license_type=key)
            self.assertEqual(self.lic("uno")["license_type"], key)

    def test_a_rescan_keeps_them(self):
        catalog.set_license(self.ids["uno"], origin="Pack Y", license_type="royalty_free")
        self.rescan()
        self.assertEqual((self.lic("uno")["origin"], self.lic("uno")["license_type"]), ("Pack Y", "royalty_free"))

    def test_a_relocated_track_keeps_them(self):
        catalog.set_license(self.ids["uno"], license_type="exclusive", license_url="http://example.com/c")
        catalog.finish_folder_scan(self.folder, {catalog.path_key(os.path.join(self.music, n + ".mp3"))
                                                 for n in ("dos", "tres")})
        moved = catalog.save_scanned(self.folder, new=[_rec(os.path.join(self.music, "uno (1).mp3"))])["new_ids"][0]
        catalog.relink(self.ids["uno"], moved)
        self.assertEqual((self.lic("uno")["license_type"], self.lic("uno")["license_url"]),
                         ("exclusive", "http://example.com/c"))

    def test_they_count_as_lost_when_removing_the_folder(self):
        catalog.set_license(self.ids["tres"], license_notes="contrato firmado")
        self.assertEqual(catalog.removal_impact(self.folder), {"tracks": 3, "manual": 1})

    def test_they_travel_in_the_export(self):
        catalog.set_license(self.ids["uno"], origin="Prod. X", license_type="lease", license_file="C:/l.pdf")
        out = os.path.join(tempfile.mkdtemp(dir=TMP), "copia.db")
        catalog.export_to(out)
        catalog.set_license(self.ids["uno"], origin="", license_type="", license_file="")
        catalog.import_from(out)
        self.assertEqual(self.lic("uno"), {"origin": "Prod. X", "license_type": "lease", "license_notes": "",
                                           "license_file": "C:/l.pdf", "license_url": ""})

    def test_a_catalog_from_a_newer_app_cannot_be_changed(self):
        with mock.patch.object(catalog, "is_read_only", return_value=True):
            with self.assertRaises(catalog.LicenseError) as cm:
                catalog.set_license(self.ids["uno"], origin="x")
        self.assertEqual(cm.exception.reason, "read_only")


# ------------------------------------------------------------------ fuentes de samples (tarea 17)

class SampleSchemaTests(CatalogCase):
    def test_a_version_5_catalog_gets_sample_tables_keeping_everything(self):
        """El catálogo de la tarea 16 (versión 5) pasa a la 6 con copia previa, sin fuentes ni usos."""
        conn = sqlite3.connect(catalog.path())
        for create in (catalog._create_v1, catalog._create_v2, catalog._create_v3, catalog._create_v4,
                       catalog._create_v5):
            create(conn)
        _add_folder_and_tracks(conn)
        _add_playlist(conn)
        conn.execute("UPDATE tracks SET license_type = 'lease'")
        conn.execute("PRAGMA user_version = 5")
        conn.commit()
        conn.close()
        conn = catalog.connection()
        self.assertEqual(catalog._version(conn), 6)
        self.assertEqual(catalog.sample_sources(), [])
        self.assertEqual(catalog.track_permissions(), {})
        self.assertEqual({t["license_type"] for t in catalog.tracks()}, {"lease"})
        self.assertEqual(len(catalog.playlist_entries("pl_1")), 1)
        backup = os.path.join(catalog.backup_dir(), "artist_os_catalog.v5.db")
        self.assertEqual(version_of(backup), 5)
        self.assertNotIn("sample_sources", tables_of(backup))


class SampleTests(LabelCase):
    """Fuentes de samples y sus usos (tarea 17, ADR 0017)."""

    def source(self, **fields):
        return catalog.add_source(**({"title": "Disco Z", "artist": "Grupo"} | fields))

    def test_a_source_is_written_once_and_trimmed(self):
        sid = catalog.add_source(title="  Pack Soul Vol. 2 ", artist="", obtained_from="Splice",
                                 conditions="Libre de derechos salvo reventa")
        [src] = catalog.sample_sources()
        self.assertEqual(src, {"id": sid, "title": "Pack Soul Vol. 2", "artist": "", "obtained_from": "Splice",
                               "conditions": "Libre de derechos salvo reventa", "uses": 0})

    def test_a_source_needs_a_title_or_an_artist(self):
        for fields in ({}, {"title": "  ", "obtained_from": "eBay"}):
            with self.assertRaises(catalog.SampleError) as cm:
                catalog.add_source(**fields)
            self.assertEqual(cm.exception.reason, "empty")
        sid = catalog.add_source(artist="Solo artista")
        with self.assertRaises(catalog.SampleError) as cm:
            catalog.edit_source(sid, artist="")
        self.assertEqual(cm.exception.reason, "empty")
        catalog.edit_source(sid, title="Ahora con título", artist="")
        self.assertEqual(catalog.sample_sources()[0]["title"], "Ahora con título")
        with self.assertRaises(ValueError):
            catalog.add_source(title="x", notes="no existe")

    def test_sources_are_sorted_without_case_or_accents(self):
        for title in ("zeta", "Ábaco", "beta"):
            catalog.add_source(title=title)
        self.assertEqual([s["title"] for s in catalog.sample_sources()], ["Ábaco", "beta", "zeta"])

    def test_the_same_source_can_have_different_permissions_in_two_tracks(self):
        sid = self.source()
        catalog.add_sample_use(self.ids["uno"], sid, fragment="0:12–0:20, bajo", permission="granted",
                               proof="https://example.com/correo")
        catalog.add_sample_use(self.ids["dos"], sid, fragment="intro", permission="pending")
        [a] = catalog.track_samples(self.ids["uno"])
        [b] = catalog.track_samples(self.ids["dos"])
        self.assertEqual((a["permission"], a["fragment"], a["proof"]),
                         ("granted", "0:12–0:20, bajo", "https://example.com/correo"))
        self.assertEqual((b["permission"], b["proof"]), ("pending", ""))
        self.assertEqual(a["source"]["title"], "Disco Z")
        self.assertEqual(catalog.track_permissions(), {self.ids["uno"]: {"granted"}, self.ids["dos"]: {"pending"}})
        self.assertEqual(catalog.sample_sources()[0]["uses"], 2)
        self.assertEqual([u["title"] for u in catalog.source_usage(sid)], ["dos", "uno"])

    def test_editing_a_source_shows_in_every_track(self):
        sid = self.source()
        catalog.add_sample_use(self.ids["uno"], sid)
        catalog.add_sample_use(self.ids["dos"], sid)
        catalog.edit_source(sid, title="Disco Z (reedición)")
        self.assertEqual({catalog.track_samples(self.ids[n])[0]["source"]["title"] for n in ("uno", "dos")},
                         {"Disco Z (reedición)"})

    def test_editing_and_removing_a_use(self):
        sid, other = self.source(), self.source(title="Otro")
        use = catalog.add_sample_use(self.ids["uno"], sid, permission="pending")
        catalog.edit_sample_use(use, permission="granted", proof="Correo del 3 de mayo", source_id=other)
        [u] = catalog.track_samples(self.ids["uno"])
        self.assertEqual((u["permission"], u["proof"], u["source_id"]), ("granted", "Correo del 3 de mayo", other))
        catalog.edit_sample_use(use, permission="")
        self.assertEqual(catalog.track_permissions(), {self.ids["uno"]: {""}})
        catalog.remove_sample_use(use)
        self.assertEqual(catalog.track_samples(self.ids["uno"]), [])
        self.assertEqual(len(catalog.sample_sources()), 2)               # la fuente se queda

    def test_wrong_values_change_nothing(self):
        sid = self.source()
        with self.assertRaises(catalog.SampleError) as cm:
            catalog.add_sample_use(self.ids["uno"], sid, permission="quizá")
        self.assertEqual(cm.exception.reason, "bad_permission")
        for track_id, source_id in (("no-existe", sid), (self.ids["uno"], 999)):
            with self.assertRaises(catalog.SampleError) as cm:
                catalog.add_sample_use(track_id, source_id)
            self.assertEqual(cm.exception.reason, "unknown")
        self.assertEqual(catalog.track_permissions(), {})
        use = catalog.add_sample_use(self.ids["uno"], sid, permission="pending")
        for changes, reason in (({"permission": "x"}, "bad_permission"), ({"source_id": 999}, "unknown")):
            with self.assertRaises(catalog.SampleError) as cm:
                catalog.edit_sample_use(use, fragment="no debe quedar", **changes)
            self.assertEqual(cm.exception.reason, reason)
        self.assertEqual(catalog.track_samples(self.ids["uno"])[0]["fragment"], "")
        for action in (lambda: catalog.edit_sample_use(999, fragment="x"), lambda: catalog.remove_sample_use(999),
                       lambda: catalog.edit_source(999, title="x"), lambda: catalog.delete_source(999)):
            with self.assertRaises(catalog.SampleError) as cm:
                action()
            self.assertEqual(cm.exception.reason, "unknown")

    def test_every_permission_state_is_accepted(self):
        sid = self.source()
        use = catalog.add_sample_use(self.ids["uno"], sid)
        for state in catalog.PERMISSION_STATES:
            catalog.edit_sample_use(use, permission=state)
            self.assertEqual(catalog.track_samples(self.ids["uno"])[0]["permission"], state)

    def test_deleting_a_source_in_use_says_how_many_uses_it_had(self):
        sid, kept = self.source(), self.source(title="Se queda")
        catalog.add_sample_use(self.ids["uno"], sid)
        catalog.add_sample_use(self.ids["uno"], sid, fragment="otro trozo")
        catalog.add_sample_use(self.ids["dos"], sid)
        catalog.add_sample_use(self.ids["dos"], kept)
        self.assertEqual(len(catalog.source_usage(sid)), 3)
        self.assertEqual(catalog.delete_source(sid), 3)
        self.assertEqual(catalog.track_samples(self.ids["uno"]), [])
        self.assertEqual([u["source"]["title"] for u in catalog.track_samples(self.ids["dos"])], ["Se queda"])
        self.assertEqual(catalog.delete_source(kept), 1)
        self.assertEqual(catalog.delete_source(self.source()), 0)

    def test_a_rescan_and_a_relocation_keep_them(self):
        sid = self.source()
        catalog.add_sample_use(self.ids["uno"], sid, permission="granted")
        self.rescan()
        catalog.finish_folder_scan(self.folder, {catalog.path_key(os.path.join(self.music, n + ".mp3"))
                                                 for n in ("dos", "tres")})
        moved = catalog.save_scanned(self.folder, new=[_rec(os.path.join(self.music, "uno (1).mp3"))])["new_ids"][0]
        catalog.relink(self.ids["uno"], moved)
        self.assertEqual(catalog.track_permissions(), {self.ids["uno"]: {"granted"}})

    def test_removing_the_folder_counts_them_and_removes_the_uses_but_not_the_sources(self):
        catalog.add_sample_use(self.ids["tres"], self.source())
        self.assertEqual(catalog.removal_impact(self.folder), {"tracks": 3, "manual": 1})
        catalog.remove_folder(self.folder)
        self.assertEqual(catalog.track_permissions(), {})
        self.assertEqual(catalog.sample_sources()[0]["uses"], 0)

    def test_they_travel_in_the_export(self):
        sid = self.source(conditions="Solo con crédito")
        catalog.add_sample_use(self.ids["uno"], sid, fragment="loop", permission="denied", proof="no contestan")
        out = os.path.join(tempfile.mkdtemp(dir=TMP), "copia.db")
        catalog.export_to(out)
        catalog.delete_source(sid)
        catalog.import_from(out)
        [src] = catalog.sample_sources()
        self.assertEqual((src["conditions"], src["uses"]), ("Solo con crédito", 1))
        [use] = catalog.track_samples(self.ids["uno"])
        self.assertEqual((use["fragment"], use["permission"], use["proof"]), ("loop", "denied", "no contestan"))

    def test_a_catalog_from_a_newer_app_cannot_be_changed(self):
        sid = self.source()
        with mock.patch.object(catalog, "is_read_only", return_value=True):
            for action in (lambda: catalog.add_source(title="x"), lambda: catalog.edit_source(sid, title="y"),
                           lambda: catalog.delete_source(sid), lambda: catalog.add_sample_use(self.ids["uno"], sid)):
                with self.assertRaises(catalog.SampleError) as cm:
                    action()
                self.assertEqual(cm.exception.reason, "read_only")
