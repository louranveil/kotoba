import unittest

from kotoba.build import jmnedict
from kotoba.build.xmlsource import SourceFormatError
from support import MINI_JMNEDICT, TemporaryDirectoryTestCase


class HeaderTest(TemporaryDirectoryTestCase):
    def test_reads_the_creation_date(self):
        self.assertEqual(jmnedict.read_header(MINI_JMNEDICT).created, "2026-11-26")

    def test_reads_the_name_types_as_code_to_description(self):
        header = jmnedict.read_header(MINI_JMNEDICT)
        self.assertEqual(header.tags["surname"], "family or surname")
        self.assertEqual(header.tags["fem"], "female given name or forename")
        self.assertEqual(len(header.tags), 6)

    def test_reads_a_gzip_file_like_a_plain_one(self):
        self.assertEqual(
            jmnedict.read_header(MINI_JMNEDICT), jmnedict.read_header(self.mini_jmnedict_gz())
        )

    def test_a_jmdict_file_is_rejected(self):
        path = self.directory / "other.xml"
        path.write_text("<?xml version='1.0'?><!DOCTYPE JMdict []><JMdict></JMdict>", encoding="utf-8")
        with self.assertRaisesRegex(jmnedict.JMnedictFormatError, "elemento raíz <JMnedict>"):
            jmnedict.read_header(path)

    def test_the_error_is_a_source_format_error(self):
        self.assertTrue(issubclass(jmnedict.JMnedictFormatError, SourceFormatError))


class ReadEntriesTest(TemporaryDirectoryTestCase):
    def setUp(self):
        super().setUp()
        self.header = jmnedict.read_header(MINI_JMNEDICT)
        self.entries = {
            entry.id: entry for entry in jmnedict.read_entries(MINI_JMNEDICT, self.header)
        }

    def test_reads_every_entry_in_file_order(self):
        self.assertEqual(list(self.entries), [5000001, 5000002, 5000003, 5000004])

    def test_a_surname_has_its_form_reading_type_and_translation(self):
        name = self.entries[5000001]
        self.assertEqual([item.text for item in name.kanji], ["山田"])
        self.assertEqual([item.text for item in name.readings], ["やまだ"])
        (sense,) = name.senses
        self.assertEqual(sense.pos, ("surname",))
        self.assertEqual([(gloss.text, gloss.language) for gloss in sense.glosses], [("Yamada", "eng")])
        self.assertEqual(name.pos, ("surname",))

    def test_priority_marks_the_name_as_common(self):
        self.assertFalse(self.entries[5000001].common)
        self.assertTrue(self.entries[5000002].common)
        self.assertTrue(self.entries[5000002].kanji[0].common)
        self.assertFalse(self.entries[5000002].kanji[1].common)

    def test_several_translations_of_one_group_are_glosses_of_one_sense(self):
        (sense,) = self.entries[5000002].senses
        self.assertEqual(
            [gloss.text for gloss in sense.glosses],
            ["Yamada (city in Iwate)", "Yamada (town in Kagawa)"],
        )

    def test_a_name_without_kanji_has_only_readings(self):
        name = self.entries[5000003]
        self.assertEqual(name.kanji, ())
        self.assertEqual([item.text for item in name.readings], ["ダークロウ"])

    def test_each_trans_is_a_sense_and_keeps_all_its_types(self):
        work, given = self.entries[5000003].senses
        self.assertEqual(work.pos, ("work",))
        self.assertEqual(given.pos, ("given", "fem"))
        self.assertEqual(self.entries[5000003].pos, ("work", "given", "fem"))

    def test_the_language_of_a_translation_is_kept(self):
        _, given = self.entries[5000003].senses
        self.assertEqual([gloss.language for gloss in given.glosses], ["eng", "spa"])

    def test_optional_fields_of_the_dtd_are_read(self):
        name = self.entries[5000004]
        self.assertEqual(name.kanji[0].info, ("ateji",))
        self.assertEqual(name.readings[0].restrictions, ("杏",))
        self.assertEqual(name.readings[0].info, ("gikun",))
        self.assertEqual(name.senses[0].xrefs, ("杏・1",))
        self.assertEqual(name.senses[0].pos, ("company",))

    def test_a_translation_without_text_is_omitted_but_its_type_counts(self):
        name = self.entries[5000004]
        self.assertEqual(len(name.senses), 1)
        self.assertEqual(name.pos, ("company", "fem"))

    def test_languages_filter_keeps_only_those_translations(self):
        entries = {
            entry.id: entry
            for entry in jmnedict.read_entries(MINI_JMNEDICT, self.header, languages={"spa"})
        }
        (sense,) = entries[5000003].senses
        self.assertEqual([gloss.text for gloss in sense.glosses], ["Darkrou (nombre)"])
        self.assertEqual(entries[5000001].senses, ())

    def test_a_gzip_file_gives_the_same_entries(self):
        path = self.mini_jmnedict_gz()
        compressed = list(jmnedict.read_entries(path, jmnedict.read_header(path)))
        self.assertEqual(compressed, list(self.entries.values()))


class MalformedInputTest(TemporaryDirectoryTestCase):
    def test_entry_without_sequence_number_is_rejected(self):
        path = self.directory / "noseq.xml"
        path.write_text(
            "<?xml version='1.0'?><!DOCTYPE JMnedict []><JMnedict><entry><r_ele><reb>あ</reb></r_ele>"
            "</entry></JMnedict>",
            encoding="utf-8",
        )
        header = jmnedict.read_header(path)
        with self.assertRaisesRegex(jmnedict.JMnedictFormatError, "sin <ent_seq> numérico"):
            list(jmnedict.read_entries(path, header))

    def test_truncated_xml_is_rejected(self):
        path = self.directory / "truncated.xml"
        text = MINI_JMNEDICT.read_text(encoding="utf-8")
        path.write_text(text[: text.index("<ent_seq>5000003")], encoding="utf-8")
        header = jmnedict.read_header(path)
        with self.assertRaisesRegex(jmnedict.JMnedictFormatError, "XML no válido"):
            list(jmnedict.read_entries(path, header))


if __name__ == "__main__":
    unittest.main()
