import unittest

from kotoba.build import jmdict
from support import MINI_JMDICT, TemporaryDirectoryTestCase


class HeaderTest(TemporaryDirectoryTestCase):
    def test_reads_the_creation_date(self):
        self.assertEqual(jmdict.read_header(MINI_JMDICT).created, "2026-11-26")

    def test_reads_the_entity_declarations_as_code_to_description(self):
        header = jmdict.read_header(MINI_JMDICT)
        self.assertEqual(header.tags["n"], "noun (common) (futsuumeishi)")
        self.assertEqual(header.tags["uk"], "word usually written using kana alone")
        self.assertEqual(len(header.tags), 11)

    def test_reads_a_gzip_file_like_a_plain_one(self):
        plain = jmdict.read_header(MINI_JMDICT)
        compressed = jmdict.read_header(self.mini_jmdict_gz())
        self.assertEqual(plain, compressed)

    def test_missing_date_gives_none(self):
        path = self.directory / "nodate.xml"
        path.write_text("<?xml version='1.0'?><!DOCTYPE JMdict []><JMdict></JMdict>", encoding="utf-8")
        self.assertIsNone(jmdict.read_header(path).created)

    def test_file_without_root_element_is_rejected(self):
        path = self.directory / "broken.xml"
        path.write_text("<?xml version='1.0'?><other/>", encoding="utf-8")
        with self.assertRaises(jmdict.JMdictFormatError):
            jmdict.read_header(path)


class ReadEntriesTest(TemporaryDirectoryTestCase):
    def setUp(self):
        super().setUp()
        self.header = jmdict.read_header(MINI_JMDICT)
        self.entries = {
            entry.id: entry for entry in jmdict.read_entries(MINI_JMDICT, self.header)
        }

    def test_reads_every_entry_in_file_order(self):
        ids = [entry.id for entry in jmdict.read_entries(MINI_JMDICT, self.header)]
        self.assertEqual(ids, [1000001, 1000002, 1000003, 1000004, 1000005])

    def test_gzip_and_plain_files_give_the_same_entries(self):
        compressed = list(jmdict.read_entries(self.mini_jmdict_gz(), self.header))
        self.assertEqual(compressed, list(jmdict.read_entries(MINI_JMDICT, self.header)))

    def test_kanji_elements_with_codes_and_priorities(self):
        word = self.entries[1000001]
        self.assertEqual([k.text for k in word.kanji], ["言葉", "詞"])
        self.assertEqual(word.kanji[0].priority, ("ichi1", "news1", "nf02"))
        self.assertEqual(word.kanji[1].info, ("iK",))
        self.assertEqual(word.kanji[1].priority, ())

    def test_entity_text_is_turned_back_into_codes(self):
        eat = self.entries[1000002]
        self.assertEqual(eat.senses[0].pos, ("v1", "vt"))
        self.assertEqual(self.entries[1000004].senses[0].misc, ("uk",))
        self.assertEqual(self.entries[1000004].senses[0].dialect, ("ksb",))
        self.assertEqual(self.entries[1000003].senses[0].field, ("food",))

    def test_reading_restrictions_and_no_kanji_flag(self):
        pronoun = self.entries[1000004]
        first, second, third = pronoun.readings
        self.assertFalse(first.no_kanji)
        self.assertEqual(second.restrictions, ("私",))
        self.assertTrue(third.no_kanji)

    def test_entry_without_kanji_elements(self):
        bread = self.entries[1000003]
        self.assertEqual(bread.kanji, ())
        self.assertEqual(bread.readings[0].text, "パン")

    def test_glosses_keep_language_and_type(self):
        eat = self.entries[1000002]
        gloss_types = [(g.text, g.type) for g in eat.senses[1].glosses]
        self.assertEqual(gloss_types, [("to live on (e.g. a salary)", None), ("to eat up", "lit")])
        self.assertEqual(self.entries[1000001].senses[0].language, "eng")
        self.assertEqual(self.entries[1000001].senses[1].language, "spa")
        self.assertEqual(self.entries[1000001].senses[2].language, "ger")

    def test_sense_details(self):
        sense = self.entries[1000002].senses[1]
        self.assertEqual(sense.xrefs, ("食う・1",))
        self.assertEqual(sense.antonyms, ("飲む・1",))
        self.assertEqual(sense.notes, ("also used for taking medicine",))
        restricted = self.entries[1000004].senses[0]
        self.assertEqual(restricted.restrict_kanji, ("私",))
        self.assertEqual(restricted.restrict_reading, ("わたし",))

    def test_loan_source(self):
        (source,) = self.entries[1000003].senses[0].loan_sources
        self.assertEqual((source.language, source.text, source.wasei), ("por", "pão", False))

    def test_common_flag_follows_the_priority_codes(self):
        self.assertTrue(self.entries[1000001].common)
        self.assertTrue(self.entries[1000003].common)  # prioridad solo en la lectura
        self.assertFalse(self.entries[1000005].common)
        self.assertFalse(self.entries[1000001].kanji[1].common)

    def test_nf_codes_alone_do_not_make_a_word_common(self):
        element = jmdict.KanjiElement(text="x", info=(), priority=("nf02",))
        self.assertFalse(element.common)

    def test_entry_pos_is_the_union_over_all_senses(self):
        self.assertEqual(self.entries[1000002].pos, ("v1", "vt"))
        self.assertEqual(self.entries[1000005].pos, ("n", "vs"))


class LanguageFilterTest(unittest.TestCase):
    def setUp(self):
        self.header = jmdict.read_header(MINI_JMDICT)

    def entries(self, languages):
        return {
            entry.id: entry
            for entry in jmdict.read_entries(MINI_JMDICT, self.header, languages=languages)
        }

    def test_only_the_requested_languages_remain(self):
        word = self.entries({"spa"})[1000001]
        self.assertEqual([sense.language for sense in word.senses], ["spa"])

    def test_english_and_spanish_keep_two_senses_for_the_first_entry(self):
        word = self.entries({"eng", "spa"})[1000001]
        self.assertEqual([sense.language for sense in word.senses], ["eng", "spa"])

    def test_entries_without_any_matching_gloss_are_kept_with_no_senses(self):
        wonder = self.entries({"spa"})[1000005]
        self.assertEqual(wonder.senses, ())
        self.assertEqual(wonder.readings[0].text, "ふしぎ")

    def test_pos_survives_the_filter_because_it_is_computed_first(self):
        word = self.entries({"spa"})[1000001]
        self.assertEqual(word.pos, ("n",))

    def test_none_keeps_every_language(self):
        word = self.entries(None)[1000001]
        self.assertEqual([sense.language for sense in word.senses], ["eng", "spa", "ger"])


class MalformedInputTest(TemporaryDirectoryTestCase):
    def test_truncated_xml_raises_a_format_error(self):
        text = MINI_JMDICT.read_text(encoding="utf-8")
        path = self.directory / "truncated.xml"
        path.write_text(text[: text.index("<entry>", text.index("1000003"))], encoding="utf-8")
        header = jmdict.read_header(path)
        with self.assertRaisesRegex(jmdict.JMdictFormatError, "XML no válido"):
            list(jmdict.read_entries(path, header))

    def test_entry_without_sequence_number_raises_a_format_error(self):
        path = self.directory / "noseq.xml"
        path.write_text(
            "<?xml version='1.0'?><!DOCTYPE JMdict []><JMdict><entry><r_ele><reb>あ</reb></r_ele>"
            "</entry></JMdict>",
            encoding="utf-8",
        )
        header = jmdict.read_header(path)
        with self.assertRaisesRegex(jmdict.JMdictFormatError, "sin <ent_seq> numérico"):
            list(jmdict.read_entries(path, header))


if __name__ == "__main__":
    unittest.main()
