import json
import sqlite3
import unittest

from kotoba.build import database, download
from kotoba.core import schema
from support import TemporaryDirectoryTestCase


class BuildDatabaseTest(TemporaryDirectoryTestCase):
    def setUp(self):
        super().setUp()
        self.source = self.mini_jmdict_gz()
        self.path = self.directory / "out" / "kotoba.sqlite"

    def build(self, **options):
        return database.build_database(self.path, self.source, **options)

    def connect(self):
        connection = sqlite3.connect(self.path)
        self.addCleanup(connection.close)
        return connection

    def meta(self):
        return dict(self.connect().execute("SELECT key, value FROM meta"))

    def test_reports_the_counts_of_what_it_wrote(self):
        stats = self.build()
        self.assertEqual(stats.entries, 5)
        self.assertEqual(stats.kanji_forms, 5)
        self.assertEqual(stats.readings, 7)
        self.assertEqual(stats.senses, 11)
        self.assertEqual(stats.glosses, 16)
        self.assertGreaterEqual(stats.seconds, 0)

    def test_row_counts_match_the_reported_ones(self):
        stats = self.build()
        connection = self.connect()
        for table, expected in (
            ("entry", stats.entries),
            ("kanji", stats.kanji_forms),
            ("reading", stats.readings),
            ("sense", stats.senses),
            ("gloss", stats.glosses),
        ):
            (count,) = connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()
            self.assertEqual(count, expected, table)

    def test_creates_missing_parent_directories(self):
        self.build()
        self.assertTrue(self.path.is_file())

    def test_leaves_no_temporary_file(self):
        self.build()
        self.assertEqual([item.name for item in self.path.parent.iterdir()], ["kotoba.sqlite"])

    def test_tag_table_has_the_code_to_description_pairs(self):
        self.build()
        tags = dict(self.connect().execute("SELECT code, description FROM tag"))
        self.assertEqual(tags["uk"], "word usually written using kana alone")
        self.assertEqual(len(tags), 11)

    def test_entry_row_and_common_flags(self):
        self.build()
        connection = self.connect()
        rows = dict(connection.execute("SELECT id, common FROM entry"))
        self.assertEqual(rows, {1000001: 1, 1000002: 1, 1000003: 1, 1000004: 1, 1000005: 0})
        (pos,) = connection.execute("SELECT pos FROM entry WHERE id = 1000002").fetchone()
        self.assertEqual(pos, "v1 vt")

    def test_kanji_rows(self):
        self.build()
        rows = self.connect().execute(
            "SELECT position, text, info, priority, common FROM kanji WHERE entry_id = 1000001"
            " ORDER BY position"
        ).fetchall()
        self.assertEqual(rows, [(0, "言葉", "", "ichi1 news1 nf02", 1), (1, "詞", "iK", "", 0)])

    def test_readings_are_stored_with_a_hiragana_normal_form(self):
        self.build()
        connection = self.connect()
        (text, norm) = connection.execute(
            "SELECT text, norm FROM reading WHERE entry_id = 1000003"
        ).fetchone()
        self.assertEqual((text, norm), ("パン", "ぱん"))

    def test_reading_restrictions_and_no_kanji_flag(self):
        self.build()
        rows = self.connect().execute(
            "SELECT text, no_kanji, restrictions FROM reading WHERE entry_id = 1000004"
            " ORDER BY position"
        ).fetchall()
        self.assertEqual(rows, [("わたし", 0, "[]"), ("わたくし", 0, '["私"]'), ("あたし", 1, "[]")])

    def test_sense_rows_keep_language_tags_and_json_lists(self):
        self.build()
        connection = self.connect()
        row = connection.execute(
            "SELECT language, pos, notes, xrefs, antonyms FROM sense"
            " WHERE entry_id = 1000002 AND position = 1"
        ).fetchone()
        language, pos, notes, xrefs, antonyms = row
        self.assertEqual((language, pos), ("eng", "v1 vt"))
        self.assertEqual(json.loads(notes), ["also used for taking medicine"])
        self.assertEqual(json.loads(xrefs), ["食う・1"])
        self.assertEqual(json.loads(antonyms), ["飲む・1"])

    def test_senses_record_their_position_within_their_language(self):
        self.build()
        connection = self.connect()
        rows = connection.execute(
            "SELECT position, language_position, language FROM sense WHERE entry_id = ?"
            " ORDER BY position",
            (1000002,),
        ).fetchall()
        self.assertEqual(rows, [(0, 0, "eng"), (1, 1, "eng"), (2, 0, "spa")])
        rows = connection.execute(
            "SELECT language_position FROM sense WHERE entry_id = 1000001 ORDER BY position"
        ).fetchall()
        self.assertEqual(rows, [(0,), (0,), (0,)])  # eng, spa y ger, un sentido cada uno

    def test_loan_sources_are_stored_as_json(self):
        self.build()
        (value,) = self.connect().execute(
            "SELECT loan_sources FROM sense WHERE entry_id = 1000003 AND position = 0"
        ).fetchone()
        self.assertEqual(
            json.loads(value), [{"language": "por", "text": "pão", "wasei": False, "type": None}]
        )

    def test_gloss_rows_keep_order_language_and_type(self):
        self.build()
        rows = self.connect().execute(
            "SELECT gloss.position, gloss.language, gloss.text, gloss.type FROM gloss"
            " JOIN sense ON sense.id = gloss.sense_id"
            " WHERE sense.entry_id = 1000002 AND sense.position = 1 ORDER BY gloss.position"
        ).fetchall()
        self.assertEqual(
            rows, [(0, "eng", "to live on (e.g. a salary)", None), (1, "eng", "to eat up", "lit")]
        )

    def test_full_text_index_is_populated_and_ignores_accents(self):
        self.build()
        connection = self.connect()
        rows = connection.execute(
            "SELECT gloss.text FROM gloss_fts JOIN gloss ON gloss.id = gloss_fts.rowid"
            " WHERE gloss_fts MATCH 'comer'"
        ).fetchall()
        self.assertEqual(rows, [("comer",)])

    def test_meta_records_schema_source_and_attribution(self):
        manifest = download.Manifest(
            url="https://example.invalid/JMdict.gz",
            filename="JMdict.gz",
            sha256="ab" * 32,
            size=1234,
            last_modified="Thu, 26 Nov 2026 03:30:25 GMT",
            etag=None,
            downloaded_at="2026-11-26T10:00:00+00:00",
            checked_at="2026-11-26T10:00:00+00:00",
        )
        self.build(manifest=manifest)
        meta = self.meta()
        self.assertEqual(meta["schema_version"], str(schema.SCHEMA_VERSION))
        self.assertEqual(meta["jmdict_created"], "2026-11-26")
        self.assertEqual(meta["jmdict_sha256"], "ab" * 32)
        self.assertEqual(meta["jmdict_url"], "https://example.invalid/JMdict.gz")
        self.assertEqual(meta["jmdict_size"], "1234")
        self.assertEqual(meta["jmdict_last_modified"], "Thu, 26 Nov 2026 03:30:25 GMT")
        self.assertEqual(meta["languages"], "all")
        self.assertEqual(meta["entry_count"], "5")
        self.assertIn("Electronic Dictionary Research and Development Group", meta["attribution"])
        self.assertIn("Creative Commons Attribution-ShareAlike 4.0", meta["attribution"])
        self.assertTrue(meta["attribution"].startswith("Esta base de datos se ha construido con"))
        self.assertIn("https://www.edrdg.org/edrdg/licence.html", meta["attribution"])
        self.assertIn("copyright independiente", meta["attribution"])

    def test_meta_without_a_manifest_has_no_source_hash(self):
        self.build()
        meta = self.meta()
        self.assertNotIn("jmdict_sha256", meta)
        self.assertEqual(meta["jmdict_created"], "2026-11-26")

    def test_language_filter_limits_glosses_and_is_recorded(self):
        stats = self.build(languages={"spa", "eng"})
        meta = self.meta()
        self.assertEqual(meta["languages"], "eng,spa")
        languages = {
            language for (language,) in self.connect().execute("SELECT DISTINCT language FROM gloss")
        }
        self.assertEqual(languages, {"eng", "spa"})
        self.assertEqual(stats.glosses, 14)  # sin las glosas alemana y francesa
        self.assertEqual(stats.senses, 9)

    def test_progress_callback_receives_the_final_count(self):
        seen = []
        self.build(progress=seen.append)
        self.assertEqual(seen[-1], 5)

    def test_rebuilding_replaces_the_previous_database(self):
        self.build()
        self.build(languages={"spa"})
        self.assertEqual(self.meta()["languages"], "spa")

    def test_failed_build_keeps_the_previous_database_and_leaves_no_temporary_file(self):
        self.build()
        before = self.path.read_bytes()
        broken = self.directory / "broken.xml"
        broken.write_text(
            "<?xml version='1.0'?><!DOCTYPE JMdict []><JMdict><entry><ent_seq>1</ent_seq>",
            encoding="utf-8",
        )
        with self.assertRaises(Exception):
            database.build_database(self.path, broken)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual([item.name for item in self.path.parent.iterdir()], ["kotoba.sqlite"])


if __name__ == "__main__":
    unittest.main()
