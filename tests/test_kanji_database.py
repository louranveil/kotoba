import json
import sqlite3
import unittest

from kotoba.build import kanji_database, pipeline
from kotoba.build.kanji_database import normalize_kanji_reading
from kotoba.build.sources import KANJIDIC2
from kotoba.core import kanji_schema
from support import MINI_KANJIDIC2, TemporaryDirectoryTestCase


class NormalizeReadingTest(unittest.TestCase):
    def test_kun_readings_lose_the_okurigana_and_affix_marks(self):
        self.assertEqual(normalize_kanji_reading("ja_kun", "た.べる"), "たべる")
        self.assertEqual(normalize_kanji_reading("ja_kun", "-ぐ.い"), "ぐい")
        self.assertEqual(normalize_kanji_reading("ja_kun", "わる-"), "わる")

    def test_on_readings_become_hiragana(self):
        self.assertEqual(normalize_kanji_reading("ja_on", "ショク"), "しょく")
        self.assertEqual(normalize_kanji_reading("ja_on", "-ネン"), "ねん")

    def test_foreign_readings_are_only_lowercased(self):
        self.assertEqual(normalize_kanji_reading("pinyin", "Ya4"), "ya4")
        self.assertEqual(normalize_kanji_reading("vietnam", "Á"), "á")
        self.assertEqual(normalize_kanji_reading("korean_h", "아"), "아")


class KanjiDatabaseTest(TemporaryDirectoryTestCase):
    def setUp(self):
        super().setUp()
        self.path = self.directory / "kanji.sqlite"
        self.stats = kanji_database.build_database(self.path, self.mini_kanjidic2_gz())
        self.connection = sqlite3.connect(self.path)
        self.addCleanup(self.connection.close)

    def query(self, sql, *parameters):
        return list(self.connection.execute(sql, parameters))

    def test_counts_what_it_stored(self):
        self.assertEqual(self.stats.entries, 4)
        self.assertEqual(self.stats.readings, 10)
        self.assertEqual(self.stats.senses, 3)
        self.assertEqual(self.stats.glosses, 15)
        self.assertEqual(self.stats.kanji_forms, 0)
        self.assertEqual(self.query("SELECT count(*) FROM character"), [(4,)])
        self.assertEqual(self.query("SELECT count(*) FROM reading"), [(10,)])
        self.assertEqual(self.query("SELECT count(*) FROM meaning"), [(15,)])
        self.assertEqual(self.query("SELECT count(*) FROM nanori"), [(2,)])

    def test_stores_the_numbers_of_a_character(self):
        row = self.query(
            "SELECT ucs, radical, grade, stroke_count, stroke_miscounts, frequency, jlpt FROM character"
            " WHERE literal = '亜'"
        )
        self.assertEqual(row, [("4e9c", 7, 8, 7, "[]", 1509, 1)])

    def test_missing_optional_numbers_are_null(self):
        row = self.query("SELECT grade, frequency, jlpt FROM character WHERE literal = '艹'")
        self.assertEqual(row, [(None, None, None)])

    def test_extra_stroke_counts_are_kept_as_miscounts(self):
        row = self.query("SELECT stroke_count, stroke_miscounts FROM character WHERE literal = '艹'")
        self.assertEqual(row, [(3, "[4]")])

    def test_json_columns(self):
        (row,) = self.query(
            "SELECT radical_names, other_radicals, codepoints, variants, dictionary_refs, query_codes"
            " FROM character WHERE literal = '亜'"
        )
        names, others, codepoints, variants, refs, codes = (json.loads(value) for value in row)
        self.assertEqual(names, [])
        self.assertEqual(others, [{"type": "nelson_c", "value": 1}])
        self.assertEqual(codepoints[1], {"type": "jis208", "value": "1-16-01"})
        self.assertEqual(variants, [{"type": "jis208", "value": "1-48-19"}])
        self.assertEqual(refs[1], {"type": "moro", "value": "272", "volume": "1", "page": "0525"})
        self.assertEqual(codes[0], {"type": "skip", "value": "4-7-1", "misclassification": None})
        (names,) = self.query("SELECT radical_names FROM character WHERE literal = '艹'")
        self.assertEqual(json.loads(names[0]), ["くさかんむり"])

    def test_readings_keep_their_order_type_and_search_form(self):
        rows = self.query("SELECT type, text, norm FROM reading WHERE literal = '食' ORDER BY position")
        self.assertEqual(
            rows,
            [
                ("ja_on", "ショク", "しょく"),
                ("ja_on", "ジキ", "じき"),
                ("ja_kun", "く.う", "くう"),
                ("ja_kun", "た.べる", "たべる"),
                ("ja_kun", "-ぐ.い", "ぐい"),
            ],
        )
        self.assertEqual(self.query("SELECT norm FROM reading WHERE type = 'pinyin'"), [("ya4",)])

    def test_nanori(self):
        self.assertEqual(
            self.query("SELECT text, norm FROM nanori WHERE literal = '亜' ORDER BY position"),
            [("や", "や"), ("つぎ", "つぎ")],
        )

    def test_meanings_keep_language_and_order(self):
        rows = self.query("SELECT language, text FROM meaning WHERE literal = '亜' ORDER BY position")
        self.assertEqual(
            rows,
            [("eng", "Asia"), ("eng", "rank next"), ("fre", "Asie"), ("spa", "pref. para indicar"),
             ("spa", "Asia"), ("por", "Ásia")],
        )

    def test_meaning_ids_are_unique_and_the_full_text_index_is_built(self):
        self.assertEqual(self.query("SELECT count(DISTINCT id) FROM meaning"), [(15,)])
        found = self.query(
            "SELECT meaning.literal FROM meaning_fts JOIN meaning ON meaning.id = meaning_fts.rowid"
            " WHERE meaning_fts MATCH 'DEMONIO'"
        )
        self.assertEqual(found, [("魔",)])

    def test_meta_records_the_source_and_the_file_versions(self):
        meta = dict(self.query("SELECT key, value FROM meta"))
        self.assertEqual(meta["schema_version"], str(kanji_schema.SCHEMA_VERSION))
        self.assertEqual(meta["source"], "kanjidic2")
        self.assertEqual(meta["entry_count"], "4")
        self.assertEqual(meta["languages"], "all")
        self.assertEqual(meta["kanjidic2_created"], "2026-11-27")
        self.assertEqual(meta["kanjidic2_database_version"], "2026-331")
        self.assertEqual(meta["kanjidic2_file_version"], "4")
        self.assertEqual(meta["attribution"], KANJIDIC2.attribution)
        self.assertNotIn("jmdict_created", meta)

    def test_the_attribution_names_the_third_party_material(self):
        for name in (
            "Jack Halpern", "Urs App", "Charles Muller", "Joseph De Roo", "SKIP", "Francisco Gutierrez",
            "Gabriel Sanroman", "Alain Thierion",
        ):
            self.assertIn(name, KANJIDIC2.attribution)
        self.assertIn("KANJIDIC2", KANJIDIC2.attribution)
        self.assertTrue(KANJIDIC2.attribution.startswith("Esta base de datos se ha construido con"))

    def test_the_attribution_warns_that_the_skip_codes_are_for_non_commercial_use(self):
        self.assertIn("Attribution-NonCommercial-ShareAlike 4.0", KANJIDIC2.attribution)
        self.assertIn("solo para uso no comercial", KANJIDIC2.attribution)
        self.assertTrue(KANJIDIC2.project_url.endswith("KANJIDIC_Project.html"))

    def test_provenance_of_the_file_uses_the_source_prefix(self):
        path = self.directory / "with-manifest.sqlite"
        manifest = pipeline.local_manifest(self.mini_kanjidic2_gz())
        kanji_database.build_database(path, self.mini_kanjidic2_gz(), manifest=manifest)
        connection = sqlite3.connect(path)
        self.addCleanup(connection.close)
        meta = dict(connection.execute("SELECT key, value FROM meta"))
        self.assertEqual(meta["kanjidic2_sha256"], manifest.sha256)
        self.assertNotIn("jmdict_sha256", meta)


class LanguagesAndFailuresTest(TemporaryDirectoryTestCase):
    def test_languages_limit_the_meanings_but_keep_every_character(self):
        path = self.directory / "spanish.sqlite"
        stats = kanji_database.build_database(path, MINI_KANJIDIC2, languages=["spa"])
        connection = sqlite3.connect(path)
        self.addCleanup(connection.close)
        self.assertEqual(stats.entries, 4)
        self.assertEqual(stats.glosses, 6)
        self.assertEqual(list(connection.execute("SELECT DISTINCT language FROM meaning")), [("spa",)])
        self.assertEqual(dict(connection.execute("SELECT key, value FROM meta"))["languages"], "spa")

    def test_progress_reports_the_final_count(self):
        seen = []
        kanji_database.build_database(self.directory / "p.sqlite", MINI_KANJIDIC2, progress=seen.append)
        self.assertEqual(seen[-1], 4)

    def test_a_broken_file_leaves_no_database_behind(self):
        broken = self.directory / "broken.xml"
        text = MINI_KANJIDIC2.read_text(encoding="utf-8")
        broken.write_text(text[: text.index("<literal>食")], encoding="utf-8")
        target = self.directory / "out.sqlite"
        with self.assertRaises(kanji_database.kanjidic2.Kanjidic2FormatError):
            kanji_database.build_database(target, broken)
        self.assertEqual(list(self.directory.glob("out.sqlite*")), [])


if __name__ == "__main__":
    unittest.main()
