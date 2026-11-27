import sqlite3
import unittest
from datetime import date

from kotoba.build import database
from kotoba.core import schema
from kotoba.core.dictionary import Dictionary
from kotoba.core.sourcedb import DatabaseError
from support import TemporaryDirectoryTestCase


def entry_xml(seq, readings, glosses, kanji=(), common=False, lang="eng"):
    """Entrada JMdict mínima: `readings` y `kanji` son textos; `glosses` pertenecen a un idioma."""
    priority = "<re_pri>ichi1</re_pri>" if common else ""
    kanji_xml = "".join(f"<k_ele><keb>{text}</keb></k_ele>" for text in kanji)
    readings_xml = "".join(f"<r_ele><reb>{text}</reb>{priority}</r_ele>" for text in readings)
    gloss_xml = "".join(f'<gloss xml:lang="{lang}">{text}</gloss>' for text in glosses)
    return f"<entry><ent_seq>{seq}</ent_seq>{kanji_xml}{readings_xml}<sense>{gloss_xml}</sense></entry>"


def jmdict_xml(*entries):
    return (
        "<?xml version='1.0' encoding='UTF-8'?><!DOCTYPE JMdict []>"
        "<!-- JMdict created: 2026-11-26 --><JMdict>" + "".join(entries) + "</JMdict>"
    )


class DictionaryTestCase(TemporaryDirectoryTestCase):
    def open_from_xml(self, xml_text):
        source = self.directory / "custom.xml"
        source.write_text(xml_text, encoding="utf-8")
        path = self.directory / f"custom-{len(list(self.directory.iterdir()))}.sqlite"
        database.build_database(path, source)
        dictionary = Dictionary(path)
        self.addCleanup(dictionary.close)
        return dictionary

    def open_fixture(self):
        path = self.directory / "kotoba.sqlite"
        database.build_database(path, self.mini_jmdict_gz())
        dictionary = Dictionary(path)
        self.addCleanup(dictionary.close)
        return dictionary

    def ids(self, words):
        return [word.id for word in words]


class JapaneseLookupTest(DictionaryTestCase):
    def setUp(self):
        super().setUp()
        self.dictionary = self.open_fixture()

    def test_finds_a_word_by_its_kanji_form(self):
        self.assertEqual(self.ids(self.dictionary.lookup("言葉")), [1000001])

    def test_finds_a_word_by_a_secondary_kanji_form(self):
        self.assertEqual(self.ids(self.dictionary.lookup("詞")), [1000001])

    def test_finds_a_word_by_its_reading(self):
        self.assertEqual(self.ids(self.dictionary.lookup("ことば")), [1000001])

    def test_katakana_query_finds_a_hiragana_reading(self):
        self.assertEqual(self.ids(self.dictionary.lookup("コトバ")), [1000001])

    def test_hiragana_query_finds_a_katakana_reading(self):
        self.assertEqual(self.ids(self.dictionary.lookup("ぱん")), [1000003])

    def test_halfwidth_katakana_query_is_normalized(self):
        self.assertEqual(self.ids(self.dictionary.lookup("ﾊﾟﾝ")), [1000003])

    def test_prefix_of_a_reading_finds_the_word_once(self):
        self.assertEqual(self.ids(self.dictionary.lookup("わた")), [1000004])

    def test_prefix_of_a_kanji_form(self):
        self.assertEqual(self.ids(self.dictionary.lookup("食")), [1000002])

    def test_query_is_trimmed(self):
        self.assertEqual(self.ids(self.dictionary.lookup("  言葉\n")), [1000001])

    def test_unknown_word_gives_no_results(self):
        self.assertEqual(self.dictionary.lookup("存在しない"), [])

    def test_empty_query_and_zero_limit_give_no_results(self):
        self.assertEqual(self.dictionary.lookup(""), [])
        self.assertEqual(self.dictionary.lookup("   "), [])
        self.assertEqual(self.dictionary.lookup("言葉", limit=0), [])


class JapaneseRankingTest(DictionaryTestCase):
    def test_exact_match_comes_before_a_common_prefix_match(self):
        dictionary = self.open_from_xml(
            jmdict_xml(
                entry_xml(1, ["さんぽ"], ["walk"], common=True),
                entry_xml(2, ["さん"], ["three"]),
                entry_xml(3, ["さんか"], ["participation"], common=True),
            )
        )
        self.assertEqual(self.ids_of(dictionary.lookup("さん")), [2, 1, 3])

    def test_common_words_come_before_uncommon_ones_among_exact_matches(self):
        dictionary = self.open_from_xml(
            jmdict_xml(
                entry_xml(1, ["かみ"], ["hair"]),
                entry_xml(2, ["かみ"], ["god"], common=True),
            )
        )
        self.assertEqual(self.ids_of(dictionary.lookup("かみ")), [2, 1])

    def test_shorter_prefix_matches_come_first(self):
        dictionary = self.open_from_xml(
            jmdict_xml(
                entry_xml(1, ["ひかりごけ"], ["luminous moss"]),
                entry_xml(2, ["ひかり"], ["light"]),
            )
        )
        self.assertEqual(self.ids_of(dictionary.lookup("ひか")), [2, 1])

    def test_limit_truncates_after_ranking(self):
        dictionary = self.open_from_xml(
            jmdict_xml(*(entry_xml(n, [f"あ{'い' * n}"], ["x"]) for n in range(1, 6)))
        )
        self.assertEqual(self.ids_of(dictionary.lookup("あ", limit=2)), [1, 2])

    def ids_of(self, words):
        return [word.id for word in words]


class GlossLookupTest(DictionaryTestCase):
    def setUp(self):
        super().setUp()
        self.dictionary = self.open_fixture()

    def test_finds_a_word_by_an_english_gloss(self):
        self.assertEqual(self.ids(self.dictionary.lookup("bread")), [1000003])

    def test_finds_a_word_by_a_word_inside_a_longer_gloss(self):
        self.assertEqual(self.ids(self.dictionary.lookup("eat")), [1000002])

    def test_query_is_case_insensitive(self):
        self.assertEqual(self.ids(self.dictionary.lookup("BREAD")), [1000003])

    def test_finds_a_word_by_a_spanish_gloss(self):
        self.assertEqual(self.ids(self.dictionary.lookup("palabra")), [1000001])

    def test_multi_word_query_is_matched_as_a_phrase(self):
        self.assertEqual(self.ids(self.dictionary.lookup("to eat")), [1000002])

    def test_multi_word_query_falls_back_to_all_the_words(self):
        self.assertEqual(self.ids(self.dictionary.lookup("salary live")), [1000002])

    def test_unknown_gloss_gives_no_results(self):
        self.assertEqual(self.dictionary.lookup("zzzzzz"), [])

    def test_punctuation_only_query_gives_no_results(self):
        self.assertEqual(self.dictionary.lookup("!!! ???"), [])

    def test_fts_syntax_in_the_query_is_harmless(self):
        for query in ('eat"', "eat OR", "NEAR(", "eat*", "col:umn", '"'):
            self.dictionary.lookup(query)  # no debe lanzar excepciones

    def test_language_filter_restricts_the_glosses_searched(self):
        self.assertEqual(self.ids(self.dictionary.lookup("palabra", languages={"spa"})), [1000001])
        self.assertEqual(self.dictionary.lookup("palabra", languages={"eng"}), [])
        self.assertEqual(self.dictionary.lookup("word", languages={"spa"}), [])


class GlossRankingTest(DictionaryTestCase):
    def test_accents_and_case_are_ignored(self):
        dictionary = self.open_from_xml(
            jmdict_xml(entry_xml(1, ["しるし"], ["Señal"], lang="spa"))
        )
        self.assertEqual([word.id for word in dictionary.lookup("senal")], [1])
        self.assertEqual([word.id for word in dictionary.lookup("SEÑAL")], [1])

    def test_exact_gloss_beats_a_common_word_with_a_longer_gloss(self):
        dictionary = self.open_from_xml(
            jmdict_xml(
                entry_xml(1, ["あ"], ["the word of god"], common=True),
                entry_xml(2, ["い"], ["word"]),
            )
        )
        self.assertEqual([word.id for word in dictionary.lookup("word")], [2, 1])

    def test_to_infinitive_counts_as_an_exact_gloss(self):
        dictionary = self.open_from_xml(
            jmdict_xml(
                entry_xml(1, ["あ"], ["eat out"], common=True),
                entry_xml(2, ["い"], ["to eat"]),
            )
        )
        self.assertEqual([word.id for word in dictionary.lookup("eat")], [2, 1])

    def test_an_early_sense_beats_a_common_word_that_matches_in_a_late_sense(self):
        late = (
            "<entry><ent_seq>1</ent_seq><r_ele><reb>あ</reb><re_pri>ichi1</re_pri></r_ele>"
            "<sense><gloss>to hit</gloss></sense><sense><gloss>to eat</gloss></sense></entry>"
        )
        early = entry_xml(2, ["い"], ["to eat"])
        dictionary = self.open_from_xml(jmdict_xml(late, early))
        self.assertEqual([word.id for word in dictionary.lookup("eat")], [2, 1])

    def test_sense_position_is_counted_within_the_language_of_the_match(self):
        # La entrada 1 tiene tres sentidos ingleses antes del español; la entrada 2, ninguno. Ambas
        # tienen "palabra" como primer sentido español, así que decide que la 1 sea común.
        many_english = (
            "<entry><ent_seq>1</ent_seq><r_ele><reb>あ</reb><re_pri>ichi1</re_pri></r_ele>"
            "<sense><gloss>a</gloss></sense><sense><gloss>b</gloss></sense>"
            "<sense><gloss>c</gloss></sense>"
            '<sense><gloss xml:lang="spa">palabra</gloss></sense></entry>'
        )
        only_spanish = (
            "<entry><ent_seq>2</ent_seq><r_ele><reb>い</reb></r_ele>"
            '<sense><gloss xml:lang="spa">palabra</gloss></sense></entry>'
        )
        dictionary = self.open_from_xml(jmdict_xml(only_spanish, many_english))
        self.assertEqual([word.id for word in dictionary.lookup("palabra")], [1, 2])

    def test_a_prefix_is_used_only_when_no_whole_word_matches(self):
        dictionary = self.open_from_xml(
            jmdict_xml(
                entry_xml(1, ["あ"], ["eating place"]),
                entry_xml(2, ["い"], ["to eat"]),
            )
        )
        self.assertEqual([word.id for word in dictionary.lookup("eat")], [2])
        self.assertEqual([word.id for word in dictionary.lookup("eati")], [1])

    def test_prefix_of_the_last_word_in_a_multi_word_query(self):
        dictionary = self.open_from_xml(jmdict_xml(entry_xml(1, ["あ"], ["to eat out"])))
        self.assertEqual([word.id for word in dictionary.lookup("eat ou")], [1])

    def test_each_word_appears_once_even_with_several_matching_glosses(self):
        dictionary = self.open_from_xml(
            jmdict_xml(entry_xml(1, ["あ"], ["run", "run fast", "running"]))
        )
        self.assertEqual([word.id for word in dictionary.lookup("run")], [1])


class WordContentTest(DictionaryTestCase):
    def setUp(self):
        super().setUp()
        self.dictionary = self.open_fixture()

    def test_word_has_forms_readings_and_senses(self):
        (word,) = self.dictionary.lookup("言葉")
        self.assertTrue(word.common)
        self.assertEqual(word.headword, "言葉")
        self.assertEqual([form.text for form in word.kanji], ["言葉", "詞"])
        self.assertEqual(word.kanji[1].info, ("iK",))
        self.assertEqual([reading.text for reading in word.readings], ["ことば"])
        self.assertEqual(
            [(sense.language, [g.text for g in sense.glosses]) for sense in word.senses],
            [("eng", ["word", "words", "language"]), ("spa", ["palabra", "lengua"]), ("ger", ["Wort"])],
        )
        self.assertEqual(word.senses[0].pos, ("n",))
        self.assertEqual(word.pos, ("n",))

    def test_headword_of_a_kana_only_word_is_its_reading(self):
        (word,) = self.dictionary.lookup("パン")
        self.assertEqual(word.headword, "パン")
        self.assertEqual(word.kanji, ())

    def test_sense_details_are_decoded(self):
        (word,) = self.dictionary.lookup("食べる")
        sense = word.senses[1]
        self.assertEqual(sense.xrefs, ("食う・1",))
        self.assertEqual(sense.antonyms, ("飲む・1",))
        self.assertEqual(sense.notes, ("also used for taking medicine",))
        self.assertEqual([(g.text, g.type) for g in sense.glosses][1], ("to eat up", "lit"))

    def test_reading_restrictions_and_loan_sources_are_decoded(self):
        (pronoun,) = self.dictionary.lookup("私")
        self.assertEqual(pronoun.readings[1].restrictions, ("私",))
        self.assertTrue(pronoun.readings[2].no_kanji)
        self.assertEqual(pronoun.senses[0].restrict_kanji, ("私",))
        (bread,) = self.dictionary.lookup("パン")
        self.assertEqual(bread.senses[0].loan_sources[0]["text"], "pão")

    def test_languages_filter_the_senses_shown_for_a_japanese_query(self):
        (word,) = self.dictionary.lookup("言葉", languages={"spa"})
        self.assertEqual([sense.language for sense in word.senses], ["spa"])
        self.assertEqual(word.pos, ("n",))  # el pos del entry no depende del filtro

    def test_get_returns_the_entry_or_none(self):
        word = self.dictionary.get(1000002)
        self.assertEqual(word.headword, "食べる")
        self.assertIsNone(self.dictionary.get(42))

    def test_get_accepts_a_language_filter(self):
        word = self.dictionary.get(1000001, languages={"eng"})
        self.assertEqual([sense.language for sense in word.senses], ["eng"])

    def test_meta_and_tags_are_exposed(self):
        self.assertEqual(self.dictionary.meta["jmdict_created"], "2026-11-26")
        self.assertEqual(self.dictionary.tags["v1"], "Ichidan verb")

    def test_returned_meta_is_a_copy(self):
        self.dictionary.meta["x"] = "y"
        self.assertNotIn("x", self.dictionary.meta)


class FreshnessTest(DictionaryTestCase):
    def setUp(self):
        super().setUp()
        self.dictionary = self.open_fixture()  # JMdict creado el 2026-11-26

    def test_age_counts_the_days_since_the_jmdict_date(self):
        self.assertEqual(self.dictionary.source_age_days(date(2026, 11, 26)), 0)
        self.assertEqual(self.dictionary.source_age_days(date(2026, 12, 6)), 10)

    def test_a_file_dated_tomorrow_has_age_zero_not_negative(self):
        # EDRDG fecha en UTC: en América el fichero de "hoy" puede llevar la fecha de mañana.
        self.assertEqual(self.dictionary.source_age_days(date(2026, 11, 25)), 0)
        self.assertFalse(self.dictionary.is_stale(date(2026, 11, 25)))

    def test_data_is_stale_only_after_thirty_days(self):
        self.assertFalse(self.dictionary.is_stale(date(2026, 12, 26)))  # 30 días
        self.assertTrue(self.dictionary.is_stale(date(2026, 12, 27)))  # 31 días

    def test_missing_date_gives_no_age_and_is_not_stale(self):
        xml = "<?xml version='1.0'?><!DOCTYPE JMdict []><JMdict></JMdict>"
        dictionary = self.open_from_xml(xml)
        self.assertIsNone(dictionary.source_age_days())
        self.assertFalse(dictionary.is_stale())

    def test_unreadable_date_gives_no_age(self):
        path = self.directory / "bad-date.sqlite"
        database.build_database(path, self.mini_jmdict_gz())
        connection = sqlite3.connect(path)
        connection.execute("UPDATE meta SET value = 'yesterday' WHERE key = 'jmdict_created'")
        connection.commit()
        connection.close()
        with Dictionary(path) as dictionary:
            self.assertIsNone(dictionary.source_age_days())


class OpeningTest(DictionaryTestCase):
    def test_missing_file_is_reported(self):
        with self.assertRaisesRegex(DatabaseError, "kotoba build"):
            Dictionary(self.directory / "nothing.sqlite")

    def test_file_that_is_not_a_database_is_reported(self):
        path = self.directory / "junk.sqlite"
        path.write_text("this is not sqlite" * 100, encoding="utf-8")
        with self.assertRaisesRegex(DatabaseError, "no es una base de datos de Kotoba"):
            Dictionary(path)

    def test_sqlite_file_without_kotoba_tables_is_reported(self):
        path = self.directory / "other.sqlite"
        connection = sqlite3.connect(path)
        connection.execute("CREATE TABLE unrelated (x)")
        connection.commit()
        connection.close()
        with self.assertRaises(DatabaseError):
            Dictionary(path)

    def test_incompatible_schema_version_is_reported(self):
        path = self.directory / "old.sqlite"
        database.build_database(path, self.mini_jmdict_gz())
        connection = sqlite3.connect(path)
        connection.execute(
            "UPDATE meta SET value = ? WHERE key = 'schema_version'", (str(schema.SCHEMA_VERSION + 1),)
        )
        connection.commit()
        connection.close()
        with self.assertRaisesRegex(DatabaseError, "versión de esquema"):
            Dictionary(path)

    def test_database_is_opened_read_only(self):
        dictionary = self.open_fixture()
        with self.assertRaises(sqlite3.OperationalError):
            dictionary._connection.execute("DELETE FROM entry")

    def test_path_with_spaces_and_non_ascii_characters(self):
        folder = self.directory / "carpeta con espacios ñ"
        folder.mkdir()
        source = self.mini_jmdict_gz()
        path = folder / "kotoba.sqlite"
        database.build_database(path, source)
        with Dictionary(path) as dictionary:
            self.assertEqual([word.id for word in dictionary.lookup("言葉")], [1000001])

    def test_context_manager_closes_the_connection(self):
        path = self.directory / "kotoba.sqlite"
        database.build_database(path, self.mini_jmdict_gz())
        with Dictionary(path) as dictionary:
            pass
        with self.assertRaises(sqlite3.ProgrammingError):
            dictionary.lookup("言葉")


if __name__ == "__main__":
    unittest.main()
