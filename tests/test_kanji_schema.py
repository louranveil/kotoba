import sqlite3
import unittest

from kotoba.core import kanji_schema


class KanjiSchemaTest(unittest.TestCase):
    def setUp(self):
        self.connection = sqlite3.connect(":memory:")
        self.addCleanup(self.connection.close)
        self.connection.executescript(kanji_schema.SCHEMA)

    def test_creates_every_declared_table(self):
        rows = self.connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'meaning_fts%'"
        )
        self.assertEqual({name for (name,) in rows}, set(kanji_schema.TABLES))

    def test_creates_the_full_text_index_and_the_lookup_indexes(self):
        rows = self.connection.execute("SELECT name FROM sqlite_master")
        names = {name for (name,) in rows}
        self.assertTrue({"meaning_fts", "reading_norm", "nanori_norm", "meaning_literal"} <= names)

    def test_the_literal_is_unique(self):
        values = ("亜", "4e9c", 7, None, 7, "[]", None, None, "[]", "[]", "[]", "[]", "[]", "[]")
        marks = ", ".join("?" * len(values))
        self.connection.execute(f"INSERT INTO character VALUES ({marks})", values)
        with self.assertRaises(sqlite3.IntegrityError):
            self.connection.execute(f"INSERT INTO character VALUES ({marks})", values)

    def test_grade_frequency_and_jlpt_may_be_missing_but_not_the_strokes(self):
        marks = ", ".join("?" * 14)
        with self.assertRaises(sqlite3.IntegrityError):
            self.connection.execute(
                f"INSERT INTO character VALUES ({marks})",
                ("亜", "4e9c", 7, None, None, "[]", None, None, "[]", "[]", "[]", "[]", "[]", "[]"),
            )

    def test_full_text_search_ignores_accents_and_case(self):
        self.connection.execute(
            "INSERT INTO meaning (id, literal, group_index, position, language, text)"
            " VALUES (1, '亜', 0, 0, 'spa', 'Señal ídem')"
        )
        self.connection.execute("INSERT INTO meaning_fts(meaning_fts) VALUES ('rebuild')")
        for query in ("senal", "SEÑAL", "idem"):
            rows = self.connection.execute(
                "SELECT rowid FROM meaning_fts WHERE meaning_fts MATCH ?", (query,)
            ).fetchall()
            self.assertEqual(rows, [(1,)], query)

    def test_schema_version_is_a_positive_integer(self):
        self.assertIsInstance(kanji_schema.SCHEMA_VERSION, int)
        self.assertGreaterEqual(kanji_schema.SCHEMA_VERSION, 1)


if __name__ == "__main__":
    unittest.main()
