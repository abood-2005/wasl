"""A product is found by its category's and its store's name too (backend/product_search.py),
and the assistant is told so (backend/ai_chat.py)."""

import unittest

from backend import ai_chat
from backend.product_search import PLAIN_PRODUCT_TEXT, text_condition


class SearchedTextTests(unittest.TestCase):
    def test_what_is_searched(self):
        for part in ("p.name", "'description'", "s.name", "c.name_en", "c.name_ar"):
            self.assertIn(part, PLAIN_PRODUCT_TEXT)

    def test_a_missing_part_does_not_hide_the_product(self):
        # In SQL, text || NULL is NULL, which would match nothing.
        self.assertEqual(PLAIN_PRODUCT_TEXT.count("coalesce("), 2)
        self.assertIn("coalesce(p.data ->> 'description', '')", PLAIN_PRODUCT_TEXT)

    def test_only_the_words_are_values(self):
        sql, values = text_condition("sunglasses maraya")
        self.assertEqual(sql.count("%s"), 1)
        self.assertEqual(values, [["%sunglasses%", "%maraya%"]])


class AssistantTests(unittest.TestCase):
    def test_told_to_use_the_category_and_never_guess_why(self):
        self.assertIn("categoryIds and leave `words` empty", ai_chat.SYSTEM)
        self.assertIn("Never guess why", ai_chat.SYSTEM)
        search = next(tool for tool in ai_chat.TOOLS if tool["name"] == "search_products")
        self.assertIn("category or store name", search["description"])


if __name__ == "__main__":
    unittest.main()
