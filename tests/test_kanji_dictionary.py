import sqlite3
import unittest

from kotoba.build import kanji_database
from kotoba.core import kanji_schema
from kotoba.core.kanji_dictionary import KanjiDictionary
from kotoba.core.model import KanjiMeaning
from kotoba.core.sourcedb import DatabaseError
from support import MINI_KANJIDIC2, TemporaryDirectoryTestCase


class KanjiDictionaryTestCase(TemporaryDirectoryTestCase):
    def setUp(self):
        super().setUp()
        path = self.directory / "kanji.sqlite"
        kanji_database.build_database(path, MINI_KANJIDIC2)
        self.dictionary = KanjiDictionary(path)
        self.addCleanup(self.dictionary.close)

    def literals(self, query, **options):
        return [item.literal for item in self.dictionary.lookup(query, **options)]


class GetTest(KanjiDictionaryTestCase):
    def test_returns_the_whole_record(self):
        item = self.dictionary.get("食")
        self.assertEqual(item.literal, "食")
        self.assertEqual((item.ucs, item.radical, item.grade, item.stroke_count), ("98df", 184, 2, 9))
        self.assertEqual((item.frequency, item.jlpt), (323, 4))
        self.assertEqual(item.readings_of("ja_on"), ("ショク", "ジキ"))
        self.assertEqual(item.readings_of("ja_kun"), ("く.う", "た.べる", "-ぐ.い"))
        self.assertEqual(item.readings_of("ja_on", "ja_kun")[:3], ("ショク", "ジキ", "く.う"))
        self.assertIn(KanjiMeaning("eng", "eat"), item.meanings)

    def test_structured_fields_come_back_as_tuples_of_dicts(self):
        item = self.dictionary.get("亜")
        self.assertEqual(item.other_radicals, ({"type": "nelson_c", "value": 1},))
        self.assertEqual(item.query_codes[0]["value"], "4-7-1")
        self.assertEqual(item.dictionary_refs[1]["page"], "0525")
        self.assertEqual(item.nanori, ("や", "つぎ"))
        self.assertEqual(item.stroke_miscounts, ())

    def test_miscounted_strokes_and_missing_numbers(self):
        item = self.dictionary.get("艹")
        self.assertEqual((item.stroke_count, item.stroke_miscounts), (3, (4,)))
        self.assertEqual((item.grade, item.frequency, item.jlpt), (None, None, None))
        self.assertEqual(item.radical_names, ("くさかんむり",))
        self.assertEqual((item.readings, item.meanings), ((), ()))

    def test_an_unknown_character_gives_none(self):
        self.assertIsNone(self.dictionary.get("猫"))

    def test_languages_limit_the_meanings_only(self):
        item = self.dictionary.get("亜", languages=["spa"])
        self.assertEqual([meaning.text for meaning in item.meanings], ["pref. para indicar", "Asia"])
        self.assertEqual(len(item.readings), 4)


class LookupByCharacterTest(KanjiDictionaryTestCase):
    def test_a_single_kanji(self):
        self.assertEqual(self.literals("食"), ["食"])

    def test_every_distinct_kanji_in_the_order_they_appear(self):
        self.assertEqual(self.literals("魔食魔亜"), ["魔", "食", "亜"])

    def test_kana_in_a_mixed_query_are_ignored(self):
        self.assertEqual(self.literals("食べる"), ["食"])

    def test_kanji_missing_from_the_database_are_skipped(self):
        self.assertEqual(self.literals("猫食"), ["食"])
        self.assertEqual(self.literals("猫"), [])

    def test_the_limit_applies(self):
        self.assertEqual(self.literals("魔食亜", limit=2), ["魔", "食"])


class LookupByReadingTest(KanjiDictionaryTestCase):
    def test_on_reading_in_katakana_or_hiragana(self):
        self.assertEqual(self.literals("ショク"), ["食"])
        self.assertEqual(self.literals("しょく"), ["食"])

    def test_kun_reading_ignores_the_marks_of_kanjidic2(self):
        self.assertEqual(self.literals("たべる"), ["食"])
        self.assertEqual(self.literals("ぐい"), ["食"])

    def test_nanori_are_searched_too(self):
        self.assertEqual(self.literals("つぎ"), ["亜"])
        self.assertEqual(self.literals("や"), ["亜"])

    def test_foreign_readings_are_not_matched_by_kana(self):
        self.assertEqual(self.literals("ア"), ["亜"])
        self.assertEqual(self.literals("マ"), ["魔"])

    def test_the_kun_reading_without_marks_finds_it(self):
        self.assertEqual(self.literals("つぐ"), ["亜"])

    def test_unknown_reading(self):
        self.assertEqual(self.literals("ぬ"), [])


class LookupByMeaningTest(KanjiDictionaryTestCase):
    def test_english_meaning(self):
        self.assertEqual(self.literals("eat"), ["食"])

    def test_spanish_meaning_without_accents_or_case(self):
        self.assertEqual(self.literals("HECHICERA"), ["魔"])
        self.assertEqual(self.literals("comer"), ["食"])

    def test_the_exact_meaning_comes_before_partial_matches(self):
        # "Asia" es el significado exacto de 亜; "evil spirit" no contiene la palabra.
        self.assertEqual(self.literals("asia"), ["亜"])

    def test_phrase_then_all_words_then_prefix(self):
        self.assertEqual(self.literals("rank next"), ["亜"])
        self.assertEqual(self.literals("next rank"), ["亜"])
        self.assertEqual(self.literals("dem"), ["魔"])

    def test_languages_limit_where_to_search(self):
        self.assertEqual(self.literals("eat", languages=["spa"]), [])
        self.assertEqual(self.literals("comer", languages=["spa"]), ["食"])
        self.assertEqual(self.literals("comer", languages=["eng"]), [])

    def test_fts_operators_in_the_query_are_not_interpreted(self):
        self.assertEqual(self.literals('eat OR "'), [])
        self.assertEqual(self.literals("*"), [])

    def test_a_query_without_words_or_empty_gives_nothing(self):
        self.assertEqual(self.literals(""), [])
        self.assertEqual(self.literals("   "), [])
        self.assertEqual(self.literals("食", limit=0), [])


def _character(literal, strokes, *, frequency=None, grade=None, reading="ショウ", meaning="small"):
    optional = (f"<grade>{grade}</grade>" if grade else "") + (f"<freq>{frequency}</freq>" if frequency else "")
    return (
        f'<character><literal>{literal}</literal><codepoint><cp_value cp_type="ucs">4e00</cp_value></codepoint>'
        f'<radical><rad_value rad_type="classical">1</rad_value></radical>'
        f"<misc>{optional}<stroke_count>{strokes}</stroke_count></misc>"
        f'<reading_meaning><rmgroup><reading r_type="ja_on">{reading}</reading>'
        f"<meaning>{meaning}</meaning></rmgroup></reading_meaning></character>"
    )


class OrderTest(TemporaryDirectoryTestCase):
    """Varios kanji con la misma lectura y el mismo significado: manda la frecuencia, luego el grado."""

    def setUp(self):
        super().setUp()
        source = self.directory / "kanjidic2.xml"
        characters = [
            _character("甲", 5),  # sin frecuencia ni grado
            _character("乙", 3, grade=6),  # sin frecuencia, con grado
            _character("丙", 8, frequency=900, grade=5),
            _character("丁", 9, frequency=100, grade=8),
            _character("戊", 2, frequency=100, grade=3),  # misma frecuencia: menos grado primero
        ]
        source.write_text(
            "<kanjidic2><header><date_of_creation>2026-11-27</date_of_creation></header>"
            + "".join(characters)
            + "</kanjidic2>",
            encoding="utf-8",
        )
        path = self.directory / "kanji.sqlite"
        kanji_database.build_database(path, source)
        self.dictionary = KanjiDictionary(path)
        self.addCleanup(self.dictionary.close)

    def test_by_reading(self):
        found = [item.literal for item in self.dictionary.lookup("ショウ")]
        self.assertEqual(found, ["戊", "丁", "丙", "乙", "甲"])

    def test_by_meaning(self):
        found = [item.literal for item in self.dictionary.lookup("small")]
        self.assertEqual(found, ["戊", "丁", "丙", "乙", "甲"])

    def test_the_limit_keeps_the_most_frequent(self):
        found = [item.literal for item in self.dictionary.lookup("ショウ", limit=2)]
        self.assertEqual(found, ["戊", "丁"])


class OpenTest(TemporaryDirectoryTestCase):
    def test_a_missing_file_is_a_database_error(self):
        with self.assertRaises(DatabaseError):
            KanjiDictionary(self.directory / "nada.sqlite")

    def test_a_words_database_is_rejected_by_its_schema_version(self):
        path = self.directory / "kanji.sqlite"
        kanji_database.build_database(path, MINI_KANJIDIC2)
        connection = sqlite3.connect(path)
        connection.execute("UPDATE meta SET value = '999' WHERE key = 'schema_version'")
        connection.commit()
        connection.close()
        with self.assertRaisesRegex(DatabaseError, "versión de esquema 999"):
            KanjiDictionary(path)

    def test_the_source_key_defaults_to_kanjidic2_and_the_provenance_is_available(self):
        path = self.directory / "kanji.sqlite"
        kanji_database.build_database(path, MINI_KANJIDIC2)
        with KanjiDictionary(path) as dictionary:
            self.assertEqual(dictionary.source_key, "kanjidic2")
            self.assertEqual(dictionary.meta["schema_version"], str(kanji_schema.SCHEMA_VERSION))
            self.assertEqual(dictionary.meta["kanjidic2_created"], "2026-11-27")


if __name__ == "__main__":
    unittest.main()
