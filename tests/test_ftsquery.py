import unittest

from kotoba.core.ftsquery import match_variants


class MatchVariantsTest(unittest.TestCase):
    def test_a_single_word_gives_the_exact_form_and_the_prefix(self):
        self.assertEqual(match_variants("explo"), ['"explo"', '"explo"*'])

    def test_several_words_give_phrase_conjunction_and_prefix(self):
        self.assertEqual(
            match_variants("rank next"),
            ['"rank next"', '"rank" AND "next"', '"rank" AND "next"*'],
        )

    def test_punctuation_and_operators_are_dropped(self):
        self.assertEqual(match_variants('a OR (b) "c"'), ['"a OR b c"', '"a" AND "OR" AND "b" AND "c"', '"a" AND "OR" AND "b" AND "c"*'])

    def test_no_words_gives_nothing(self):
        self.assertEqual(match_variants("  ?! "), [])
        self.assertEqual(match_variants(""), [])

    def test_accented_words_are_kept(self):
        self.assertEqual(match_variants("señal")[0], '"señal"')


if __name__ == "__main__":
    unittest.main()
