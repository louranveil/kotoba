import unittest

from kotoba.core import kana


class ScriptDetectionTest(unittest.TestCase):
    def test_hiragana_and_katakana_are_kana(self):
        self.assertTrue(kana.is_kana_char("あ"))
        self.assertTrue(kana.is_kana_char("ア"))
        self.assertTrue(kana.is_kana_char("ー"))

    def test_halfwidth_katakana_is_kana(self):
        self.assertTrue(kana.is_kana_char("ｱ"))

    def test_kanji_and_iteration_mark_are_kanji(self):
        self.assertTrue(kana.is_kanji_char("言"))
        self.assertTrue(kana.is_kanji_char("々"))
        self.assertTrue(kana.is_kanji_char("𠮷"))  # fuera del plano básico

    def test_latin_and_digits_are_neither(self):
        for char in "aZ1 .":
            self.assertFalse(kana.is_kana_char(char))
            self.assertFalse(kana.is_kanji_char(char))

    def test_is_japanese_on_mixed_text(self):
        self.assertTrue(kana.is_japanese("kotoba の"))
        self.assertTrue(kana.is_japanese("言葉"))
        self.assertFalse(kana.is_japanese("word"))
        self.assertFalse(kana.is_japanese(""))

    def test_has_kana_and_has_kanji_are_independent(self):
        self.assertTrue(kana.has_kanji("言葉"))
        self.assertFalse(kana.has_kana("言葉"))
        self.assertTrue(kana.has_kana("ことば"))
        self.assertFalse(kana.has_kanji("ことば"))


class ToHiraganaTest(unittest.TestCase):
    def test_converts_katakana(self):
        self.assertEqual(kana.to_hiragana("コトバ"), "ことば")

    def test_converts_the_whole_basic_range(self):
        self.assertEqual(kana.to_hiragana("ァアヴヵヶ"), "ぁあゔゕゖ")

    def test_keeps_the_long_vowel_mark(self):
        self.assertEqual(kana.to_hiragana("コーヒー"), "こーひー")

    def test_keeps_hiragana_kanji_and_latin(self):
        self.assertEqual(kana.to_hiragana("言葉 kotoba ことば"), "言葉 kotoba ことば")

    def test_converts_iteration_marks(self):
        self.assertEqual(kana.to_hiragana("ヽヾ"), "ゝゞ")

    def test_empty_string(self):
        self.assertEqual(kana.to_hiragana(""), "")


class NormalizeReadingTest(unittest.TestCase):
    def test_halfwidth_katakana_becomes_hiragana(self):
        self.assertEqual(kana.normalize_reading("ｺﾄﾊﾞ"), "ことば")

    def test_katakana_and_hiragana_give_the_same_form(self):
        self.assertEqual(kana.normalize_reading("コトバ"), kana.normalize_reading("ことば"))

    def test_surrounding_whitespace_is_removed(self):
        self.assertEqual(kana.normalize_reading("  ことば\n"), "ことば")

    def test_is_idempotent(self):
        once = kana.normalize_reading("ｺﾄﾊﾞ")
        self.assertEqual(kana.normalize_reading(once), once)


if __name__ == "__main__":
    unittest.main()
