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


if __name__ == "__main__":
    unittest.main()
