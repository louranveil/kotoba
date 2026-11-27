import unittest

from kotoba.build import kanjidic2
from kotoba.build.xmlsource import SourceFormatError
from support import MINI_KANJIDIC2, TemporaryDirectoryTestCase

HEADER = (
    "<header><file_version>4</file_version><database_version>2026-331</database_version>"
    "<date_of_creation>2026-11-27</date_of_creation></header>"
)
CLASSICAL_RADICAL = '<rad_value rad_type="classical">7</rad_value>'


def write_characters(directory, *characters, header=True):
    path = directory / "kanjidic2.xml"
    path.write_text(
        f'<?xml version="1.0"?><kanjidic2>{HEADER if header else ""}{"".join(characters)}</kanjidic2>',
        encoding="utf-8",
    )
    return path


def character(literal="亜", *, misc="<stroke_count>7</stroke_count>", radical=CLASSICAL_RADICAL):
    return (
        f'<character><literal>{literal}</literal><codepoint><cp_value cp_type="ucs">4e9c</cp_value></codepoint>'
        f"<radical>{radical}</radical><misc>{misc}</misc></character>"
    )


class HeaderTest(TemporaryDirectoryTestCase):
    def test_reads_the_creation_date_and_the_versions(self):
        header = kanjidic2.read_header(MINI_KANJIDIC2)
        self.assertEqual(header.created, "2026-11-27")
        self.assertEqual(header.file_version, "4")
        self.assertEqual(header.database_version, "2026-331")

    def test_reads_a_gzip_file_like_a_plain_one(self):
        self.assertEqual(kanjidic2.read_header(MINI_KANJIDIC2), kanjidic2.read_header(self.mini_kanjidic2_gz()))

    def test_a_date_that_is_not_iso_gives_none(self):
        path = self.directory / "bad.xml"
        path.write_text(
            "<kanjidic2><header><date_of_creation>ayer</date_of_creation></header></kanjidic2>", encoding="utf-8"
        )
        self.assertIsNone(kanjidic2.read_header(path).created)

    def test_a_file_without_header_is_rejected(self):
        path = write_characters(self.directory, character(), header=False)
        with self.assertRaisesRegex(kanjidic2.Kanjidic2FormatError, "<header>"):
            kanjidic2.read_header(path)

    def test_the_error_is_a_source_format_error(self):
        self.assertTrue(issubclass(kanjidic2.Kanjidic2FormatError, SourceFormatError))


class ReadCharactersTest(TemporaryDirectoryTestCase):
    def setUp(self):
        super().setUp()
        self.characters = {item.literal: item for item in kanjidic2.read_characters(MINI_KANJIDIC2)}

    def test_reads_every_character_in_file_order(self):
        self.assertEqual(list(self.characters), ["亜", "魔", "食", "艹"])

    def test_reads_the_numbers_of_a_character(self):
        item = self.characters["亜"]
        self.assertEqual(item.ucs, "4e9c")
        self.assertEqual(item.codepoints, (("ucs", "4e9c"), ("jis208", "1-16-01")))
        self.assertEqual(item.classical_radical, 7)
        self.assertEqual(item.radicals, (("classical", 7), ("nelson_c", 1)))
        self.assertEqual((item.grade, item.frequency, item.jlpt), (8, 1509, 1))
        self.assertEqual(item.stroke_counts, (7,))
        self.assertEqual(item.variants, (("jis208", "1-48-19"),))

    def test_optional_numbers_are_none_when_absent(self):
        item = self.characters["艹"]
        self.assertEqual((item.grade, item.frequency, item.jlpt), (None, None, None))

    def test_several_stroke_counts_keep_the_correct_one_first(self):
        self.assertEqual(self.characters["艹"].stroke_counts, (3, 4))

    def test_radical_names(self):
        self.assertEqual(self.characters["艹"].radical_names, ("くさかんむり",))
        self.assertEqual(self.characters["亜"].radical_names, ())

    def test_references_keep_the_volume_and_page_of_moro(self):
        nelson, moro = self.characters["亜"].references
        self.assertEqual(nelson, kanjidic2.Reference("nelson_c", "43", None, None))
        self.assertEqual(moro, kanjidic2.Reference("moro", "272", "1", "0525"))

    def test_query_codes_keep_the_skip_misclassification(self):
        skip, four_corner = self.characters["亜"].query_codes
        self.assertEqual((skip.type, skip.value, skip.misclassification), ("skip", "4-7-1", None))
        self.assertEqual(four_corner.type, "four_corner")
        (misclassified,) = self.characters["魔"].query_codes
        self.assertEqual(misclassified.misclassification, "posn")

    def test_readings_keep_their_type_and_the_kun_marks(self):
        item = self.characters["食"]
        self.assertEqual(
            [(reading.type, reading.text) for reading in item.readings],
            [
                ("ja_on", "ショク"),
                ("ja_on", "ジキ"),
                ("ja_kun", "く.う"),
                ("ja_kun", "た.べる"),
                ("ja_kun", "-ぐ.い"),
            ],
        )

    def test_foreign_readings_are_kept_too(self):
        types = [reading.type for reading in self.characters["亜"].readings]
        self.assertEqual(types, ["pinyin", "korean_h", "ja_on", "ja_kun"])

    def test_meanings_without_language_are_english_and_others_use_three_letter_codes(self):
        meanings = [(meaning.language, meaning.text) for meaning in self.characters["亜"].meanings]
        self.assertEqual(
            meanings,
            [
                ("eng", "Asia"),
                ("eng", "rank next"),
                ("fre", "Asie"),
                ("spa", "pref. para indicar"),
                ("spa", "Asia"),
                ("por", "Ásia"),
            ],
        )

    def test_nanori(self):
        self.assertEqual(self.characters["亜"].nanori, ("や", "つぎ"))
        self.assertEqual(self.characters["魔"].nanori, ())

    def test_a_character_without_readings_or_meanings_is_kept(self):
        item = self.characters["艹"]
        self.assertEqual((item.readings, item.meanings, item.nanori), ((), (), ()))

    def test_languages_filter_keeps_only_those_meanings(self):
        spanish = {item.literal: item for item in kanjidic2.read_characters(MINI_KANJIDIC2, languages={"spa"})}
        self.assertEqual([meaning.text for meaning in spanish["魔"].meanings], ["demonio", "hechicera"])
        self.assertEqual(spanish["亜"].readings, self.characters["亜"].readings)
        self.assertEqual(len(spanish), 4)

    def test_a_gzip_file_gives_the_same_characters(self):
        path = self.mini_kanjidic2_gz()
        self.assertEqual(list(kanjidic2.read_characters(path)), list(self.characters.values()))


class MalformedInputTest(TemporaryDirectoryTestCase):
    def read(self, *characters):
        return list(kanjidic2.read_characters(write_characters(self.directory, *characters)))

    def test_a_valid_minimal_character_is_accepted(self):
        (item,) = self.read(character())
        self.assertEqual(item.stroke_counts, (7,))

    def test_a_character_without_literal_is_rejected(self):
        with self.assertRaisesRegex(kanjidic2.Kanjidic2FormatError, "sin <literal>"):
            self.read("<character><misc><stroke_count>1</stroke_count></misc></character>")

    def test_a_character_without_misc_is_rejected(self):
        with self.assertRaisesRegex(kanjidic2.Kanjidic2FormatError, "sin <misc>"):
            self.read("<character><literal>亜</literal></character>")

    def test_a_character_without_stroke_count_is_rejected(self):
        with self.assertRaisesRegex(kanjidic2.Kanjidic2FormatError, "sin <stroke_count>"):
            self.read(character(misc="<grade>8</grade>"))

    def test_a_non_numeric_stroke_count_is_rejected(self):
        with self.assertRaisesRegex(kanjidic2.Kanjidic2FormatError, "stroke_count no numérico: 'siete'"):
            self.read(character(misc="<stroke_count>siete</stroke_count>"))

    def test_a_character_without_classical_radical_is_rejected(self):
        with self.assertRaisesRegex(kanjidic2.Kanjidic2FormatError, "sin radical clásico"):
            self.read(character(radical='<rad_value rad_type="nelson_c">1</rad_value>'))

    def test_truncated_xml_is_rejected(self):
        path = self.directory / "truncated.xml"
        text = MINI_KANJIDIC2.read_text(encoding="utf-8")
        path.write_text(text[: text.index("<literal>食")], encoding="utf-8")
        with self.assertRaisesRegex(kanjidic2.Kanjidic2FormatError, "XML no válido"):
            list(kanjidic2.read_characters(path))


if __name__ == "__main__":
    unittest.main()
