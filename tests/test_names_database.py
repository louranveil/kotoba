import sqlite3
from datetime import date

from kotoba.build import database, pipeline
from kotoba.build.sources import JMDICT, JMNEDICT
from kotoba.core.dictionary import Dictionary
from support import TemporaryDirectoryTestCase


class NamesDatabaseTest(TemporaryDirectoryTestCase):
    def setUp(self):
        super().setUp()
        self.path = self.directory / "names.sqlite"
        self.stats = database.build_database(self.path, self.mini_jmnedict_gz(), source=JMNEDICT)
        self.dictionary = Dictionary(self.path)
        self.addCleanup(self.dictionary.close)

    def test_counts_what_it_stored(self):
        self.assertEqual(self.stats.entries, 4)
        self.assertEqual(self.stats.kanji_forms, 4)
        self.assertEqual(self.stats.readings, 5)
        self.assertEqual(self.stats.senses, 5)
        self.assertEqual(self.stats.glosses, 7)

    def test_records_the_source_and_its_attribution(self):
        meta = self.dictionary.meta
        self.assertEqual(meta["source"], "jmnedict")
        self.assertEqual(meta["jmnedict_created"], "2026-11-26")
        self.assertNotIn("jmdict_created", meta)
        self.assertEqual(meta["attribution"], JMNEDICT.attribution)
        self.assertIn("JMnedict", meta["attribution"])
        self.assertNotIn("distintos del inglés", meta["attribution"])
        self.assertIn("distintos del inglés", JMDICT.attribution)

    def test_provenance_of_the_downloaded_file_uses_the_source_prefix(self):
        path = self.directory / "other.sqlite"
        manifest = pipeline.local_manifest(self.mini_jmnedict_gz())
        database.build_database(path, self.mini_jmnedict_gz(), source=JMNEDICT, manifest=manifest)
        with Dictionary(path) as dictionary:
            self.assertEqual(dictionary.meta["jmnedict_sha256"], manifest.sha256)
            self.assertNotIn("jmdict_sha256", dictionary.meta)

    def test_the_name_types_are_the_tags(self):
        self.assertEqual(self.dictionary.tags["surname"], "family or surname")
        self.assertEqual(len(self.dictionary.tags), 6)

    def test_source_key_and_age(self):
        self.assertEqual(self.dictionary.source_key, "jmnedict")
        self.assertEqual(self.dictionary.source_age_days(date(2026, 11, 28)), 2)
        self.assertFalse(self.dictionary.is_stale(date(2026, 11, 28)))
        self.assertTrue(self.dictionary.is_stale(date(2027, 1, 30)))

    def test_looks_a_name_up_by_kanji_with_the_common_one_first(self):
        names = self.dictionary.lookup("山田")
        self.assertEqual([name.id for name in names], [5000002, 5000001])
        self.assertEqual(names[1].senses[0].pos, ("surname",))
        self.assertEqual(names[1].pos, ("surname",))

    def test_looks_a_name_up_by_reading_in_hiragana_or_katakana(self):
        self.assertEqual([name.id for name in self.dictionary.lookup("やまだ")], [5000002, 5000001])
        self.assertEqual([name.id for name in self.dictionary.lookup("ヤマダ")], [5000002, 5000001])

    def test_looks_a_name_up_by_its_romanization(self):
        self.assertEqual({name.id for name in self.dictionary.lookup("Yamada")}, {5000001, 5000002})
        self.assertEqual([name.id for name in self.dictionary.lookup("dark law")], [5000003])

    def test_a_name_without_kanji_is_found_by_its_reading(self):
        (name,) = self.dictionary.lookup("ダークロウ")
        self.assertEqual(name.kanji, ())
        self.assertEqual([sense.pos for sense in name.senses], [("work",), ("given", "fem")])

    def test_names_only_have_their_own_data(self):
        self.assertEqual(self.dictionary.lookup("食べる"), [])


class WordsDatabaseKeepsItsKeysTest(TemporaryDirectoryTestCase):
    def test_a_words_database_has_no_source_row_and_reads_as_jmdict(self):
        path = self.directory / "kotoba.sqlite"
        database.build_database(path, self.mini_jmdict_gz())
        with Dictionary(path) as dictionary:
            self.assertEqual(dictionary.source_key, "jmdict")
            self.assertNotIn("source", dictionary.meta)
            self.assertEqual(dictionary.meta["attribution"], JMDICT.attribution)
        connection = sqlite3.connect(path)
        self.addCleanup(connection.close)
        keys = {key for (key,) in connection.execute("SELECT key FROM meta")}
        self.assertIn("jmdict_created", keys)
