import unittest

from backend.product_search import CHANGED, INTO, plain, search_words, text_condition


class PlainTests(unittest.TestCase):
    def test_alef_ta_marbuta_and_ya_spellings_match(self):
        self.assertEqual(plain("أحمر"), plain("احمر"))
        self.assertEqual(plain("إطار"), plain("اطار"))
        self.assertEqual(plain("آخر"), "اخر")
        self.assertEqual(plain("حقيبة"), "حقيبه")
        self.assertEqual(plain("مستشفى"), "مستشفي")

    def test_tashkeel_tatweel_and_digits(self):
        self.assertEqual(plain("قَمِيصٌ"), "قميص")
        self.assertEqual(plain("جـــميل"), "جميل")
        self.assertEqual(plain("مقاس ٤٢"), "مقاس 42")

    def test_hyphens_are_ignored(self):
        self.assertEqual(plain("T-Shirt"), plain("tshirt"))
        self.assertEqual(search_words("red t-shirt"), ["red", "tshirt"])

    def test_english_is_lower_case(self):
        self.assertEqual(plain("Red DRESS"), "red dress")

    def test_sql_and_python_change_the_same_characters(self):
        self.assertEqual(len(CHANGED), len(INTO))


class SearchWordsTests(unittest.TestCase):
    def test_words_without_punctuation_repeats_or_single_letters(self):
        self.assertEqual(search_words("فستان، أحمر؟ فستان و"), ["فستان", "احمر"])

    def test_al_is_taken_off_longer_words(self):
        self.assertEqual(search_words("القميص الأسود"), ["قميص", "اسود"])
        # Too short to be "ال" + a word.
        self.assertEqual(search_words("الف"), ["الف"])

    def test_at_most_eight_words(self):
        self.assertEqual(len(search_words(" ".join(f"w{n}" for n in range(20)))), 8)

    def test_nothing_to_search(self):
        self.assertIsNone(text_condition("   ؟ ! "))

    def test_condition_escapes_like_characters(self):
        sql, values = text_condition("5%0 a_b")
        self.assertIn("LIKE ALL(%s)", sql)
        self.assertEqual(values, [["%5\\%0%", "%a\\_b%"]])


if __name__ == "__main__":
    unittest.main()
