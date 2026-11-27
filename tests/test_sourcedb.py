import sqlite3
import unittest
from datetime import date

from kotoba.core.sourcedb import STALE_AFTER_DAYS, DatabaseError, SourceDatabase
from support import TemporaryDirectoryTestCase


class SourceDatabaseTest(TemporaryDirectoryTestCase):
    def make(self, meta):
        path = self.directory / f"any-{len(list(self.directory.iterdir()))}.sqlite"
        connection = sqlite3.connect(path)
        connection.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        connection.executemany("INSERT INTO meta VALUES (?, ?)", list(meta.items()))
        connection.commit()
        connection.close()
        return path

    def open(self, meta, version=1):
        database = SourceDatabase(self.make(meta), version)
        self.addCleanup(database.close)
        return database

    def test_exposes_the_provenance(self):
        database = self.open({"schema_version": "1", "attribution": "texto"})
        self.assertEqual(database.meta, {"schema_version": "1", "attribution": "texto"})

    def test_meta_is_a_copy(self):
        database = self.open({"schema_version": "1"})
        database.meta["schema_version"] = "9"
        self.assertEqual(database.meta["schema_version"], "1")

    def test_source_key_defaults_to_jmdict_and_follows_the_source_row(self):
        self.assertEqual(self.open({"schema_version": "1"}).source_key, "jmdict")
        self.assertEqual(self.open({"schema_version": "1", "source": "kanjidic2"}).source_key, "kanjidic2")

    def test_age_uses_the_date_of_its_own_source(self):
        database = self.open({"schema_version": "1", "source": "kanjidic2", "kanjidic2_created": "2026-11-20"})
        self.assertEqual(database.source_age_days(date(2026, 11, 26)), 6)
        self.assertFalse(database.is_stale(date(2026, 12, 20)))  # 30 días
        self.assertTrue(database.is_stale(date(2026, 12, 21)))  # 31 días
        self.assertEqual(STALE_AFTER_DAYS, 30)

    def test_missing_file_asks_for_a_build(self):
        with self.assertRaisesRegex(DatabaseError, "kotoba build"):
            SourceDatabase(self.directory / "nothing.sqlite", 1)

    def test_a_schema_version_mismatch_is_reported(self):
        path = self.make({"schema_version": "1"})
        with self.assertRaisesRegex(DatabaseError, "versión de esquema 1 y este Kotoba espera la 2"):
            SourceDatabase(path, 2)

    def test_the_expected_version_is_a_parameter(self):
        self.open({"schema_version": "7"}, version=7)

    def test_a_file_without_meta_is_not_a_kotoba_database(self):
        path = self.directory / "other.sqlite"
        connection = sqlite3.connect(path)
        connection.execute("CREATE TABLE unrelated (x)")
        connection.commit()
        connection.close()
        with self.assertRaisesRegex(DatabaseError, "no es una base de datos de Kotoba"):
            SourceDatabase(path, 1)

    def test_works_as_a_context_manager(self):
        with SourceDatabase(self.make({"schema_version": "1"}), 1) as database:
            self.assertEqual(database.meta["schema_version"], "1")
        with self.assertRaises(sqlite3.ProgrammingError):
            database._connection.execute("SELECT 1")


if __name__ == "__main__":
    unittest.main()
