import sqlite3
import unittest

from kotoba.core import schema


class SchemaTest(unittest.TestCase):
    def setUp(self):
        self.connection = sqlite3.connect(":memory:")
        self.addCleanup(self.connection.close)
        self.connection.executescript(schema.SCHEMA)

    def table_names(self):
        rows = self.connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'gloss_fts%'"
        )
        return {name for (name,) in rows}

    def test_creates_every_declared_table(self):
        self.assertEqual(self.table_names(), set(schema.TABLES))

    def test_creates_the_full_text_index(self):
        row = self.connection.execute(
            "SELECT name FROM sqlite_master WHERE name = 'gloss_fts'"
        ).fetchone()
        self.assertIsNotNone(row)

    def test_lookup_indexes_exist(self):
        rows = self.connection.execute("SELECT name FROM sqlite_master WHERE type = 'index'")
        names = {name for (name,) in rows}
        self.assertTrue({"kanji_text", "reading_norm", "sense_entry", "gloss_sense"} <= names)

    def test_full_text_search_ignores_accents_and_case(self):
        self.connection.execute("INSERT INTO entry VALUES (1, 0, '')")
        self.connection.execute(
            "INSERT INTO sense VALUES (1, 1, 0, 0, 'spa', '', '', '', '', '', '', '', '', '', '')"
        )
        self.connection.execute(
            "INSERT INTO gloss (sense_id, position, language, text) VALUES (1, 0, 'spa', 'Señal ídem')"
        )
        self.connection.execute("INSERT INTO gloss_fts(gloss_fts) VALUES ('rebuild')")
        for query in ("senal", "SEÑAL", "idem"):
            rows = self.connection.execute(
                "SELECT rowid FROM gloss_fts WHERE gloss_fts MATCH ?", (query,)
            ).fetchall()
            self.assertEqual(rows, [(1,)], query)

    def test_schema_version_is_a_positive_integer(self):
        self.assertIsInstance(schema.SCHEMA_VERSION, int)
        self.assertGreaterEqual(schema.SCHEMA_VERSION, 1)


if __name__ == "__main__":
    unittest.main()
