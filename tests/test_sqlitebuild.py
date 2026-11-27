import sqlite3
import unittest

from kotoba import __version__
from kotoba.build import download, sqlitebuild
from kotoba.build.sources import JMDICT, JMNEDICT
from support import TemporaryDirectoryTestCase


def manifest(**changes):
    values = dict(
        url="https://example.invalid/file.gz",
        filename="file.gz",
        sha256="ab" * 32,
        size=1234,
        last_modified="Thu, 26 Nov 2026 03:30:25 GMT",
        etag=None,
        downloaded_at="2026-11-26T12:00:00+00:00",
        checked_at="2026-11-26T12:00:00+00:00",
    )
    values.update(changes)
    return download.Manifest(**values)


class CreateDatabaseTest(TemporaryDirectoryTestCase):
    def setUp(self):
        super().setUp()
        self.path = self.directory / "nested" / "out.sqlite"

    def rows(self, path):
        connection = sqlite3.connect(path)
        self.addCleanup(connection.close)
        return list(connection.execute("SELECT x FROM t ORDER BY x"))

    def test_the_database_appears_only_after_a_successful_build(self):
        with sqlitebuild.create_database(self.path) as connection:
            connection.execute("CREATE TABLE t (x)")
            connection.execute("INSERT INTO t VALUES (1)")
            connection.commit()
            self.assertFalse(self.path.exists())
            self.assertTrue(self.path.with_name("out.sqlite.part").exists())
        self.assertEqual(self.rows(self.path), [(1,)])
        self.assertFalse(self.path.with_name("out.sqlite.part").exists())

    def test_creates_the_missing_parent_directories(self):
        with sqlitebuild.create_database(self.path) as connection:
            connection.execute("CREATE TABLE t (x)")
        self.assertTrue(self.path.is_file())

    def test_a_failed_build_keeps_the_previous_database_and_leaves_no_part_file(self):
        with sqlitebuild.create_database(self.path) as connection:
            connection.execute("CREATE TABLE t (x)")
            connection.execute("INSERT INTO t VALUES ('antes')")
            connection.commit()
        with self.assertRaisesRegex(RuntimeError, "fallo"):
            with sqlitebuild.create_database(self.path) as connection:
                connection.execute("CREATE TABLE t (x)")
                raise RuntimeError("fallo")
        self.assertEqual(self.rows(self.path), [("antes",)])
        self.assertEqual(sorted(item.name for item in self.path.parent.iterdir()), ["out.sqlite"])

    def test_a_leftover_part_file_is_discarded(self):
        self.path.parent.mkdir()
        self.path.with_name("out.sqlite.part").write_bytes(b"basura")
        with sqlitebuild.create_database(self.path) as connection:
            connection.execute("CREATE TABLE t (x)")
        self.assertEqual(self.rows(self.path), [])


class SourceMetaTest(unittest.TestCase):
    def meta(self, source, **changes):
        values = dict(
            schema_version=3, languages=None, entry_count=5, created="2026-11-26", manifest=manifest()
        )
        values.update(changes)
        return sqlitebuild.source_meta(source, **values)

    def test_a_words_database_has_the_jmdict_keys_and_no_source_row(self):
        meta = self.meta(JMDICT)
        self.assertNotIn("source", meta)
        self.assertEqual(meta["schema_version"], "3")
        self.assertEqual(meta["kotoba_version"], __version__)
        self.assertEqual(meta["languages"], "all")
        self.assertEqual(meta["entry_count"], "5")
        self.assertEqual(meta["attribution"], JMDICT.attribution)
        self.assertEqual(meta["jmdict_created"], "2026-11-26")
        self.assertEqual(meta["jmdict_url"], "https://example.invalid/file.gz")
        self.assertEqual(meta["jmdict_sha256"], "ab" * 32)
        self.assertEqual(meta["jmdict_size"], "1234")
        self.assertEqual(meta["jmdict_downloaded_at"], "2026-11-26T12:00:00+00:00")
        self.assertEqual(meta["jmdict_last_modified"], "Thu, 26 Nov 2026 03:30:25 GMT")
        self.assertIn("T", meta["built_at"])

    def test_other_sources_name_themselves_and_prefix_their_keys(self):
        meta = self.meta(JMNEDICT)
        self.assertEqual(meta["source"], "jmnedict")
        self.assertEqual(meta["jmnedict_sha256"], "ab" * 32)
        self.assertNotIn("jmdict_sha256", meta)

    def test_languages_are_listed_when_filtered(self):
        self.assertEqual(self.meta(JMDICT, languages=["eng", "spa"])["languages"], "eng,spa")

    def test_without_manifest_or_date_those_keys_are_absent(self):
        meta = self.meta(JMDICT, manifest=None, created=None)
        self.assertEqual({key for key in meta if key.startswith("jmdict_")}, set())

    def test_without_last_modified_that_key_is_absent(self):
        self.assertNotIn("jmdict_last_modified", self.meta(JMDICT, manifest=manifest(last_modified=None)))


class WriteMetaTest(unittest.TestCase):
    def test_stores_every_pair(self):
        connection = sqlite3.connect(":memory:")
        self.addCleanup(connection.close)
        connection.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        sqlitebuild.write_meta(connection, {"b": "2", "a": "1"})
        self.assertEqual(list(connection.execute("SELECT key, value FROM meta ORDER BY key")), [("a", "1"), ("b", "2")])


if __name__ == "__main__":
    unittest.main()
