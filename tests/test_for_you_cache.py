"""For you keeps one shared list of the whole shop, whatever filters are asked for."""

import unittest
from contextlib import contextmanager
from unittest import mock

from backend import customer_products, short_cache
from backend.customer_products import SHOWN_PRODUCT, matching_candidates
from backend.for_you import Candidate

SHOP = [Candidate(f"p{i}", "s1", "c1", "women", None) for i in range(10)]


class FakeDatabase:
    def __init__(self, ids):
        self.ids = ids
        self.statements = []

    @contextmanager
    def open(self):
        database = self

        class Cursor:
            def execute(self, sql, values=None):
                database.statements.append((sql, values))

            def fetchall(self):
                return [(i,) for i in database.ids]

        @contextmanager
        def cursor():
            yield Cursor()

        connection = mock.Mock()
        connection.cursor = cursor
        yield connection


class SharedListTests(unittest.TestCase):
    def setUp(self):
        short_cache.forget_all()
        self.addCleanup(short_cache.forget_all)

    def run_with(self, shop, ids, conditions, values):
        database = FakeDatabase(ids)
        read = mock.Mock(return_value=shop)
        with (
            mock.patch.object(customer_products, "for_you_candidates", read),
            mock.patch.object(customer_products, "open_database", database.open),
        ):
            found = matching_candidates(conditions, values)
        return found, read, database

    def test_many_filters_keep_one_list(self):
        database = FakeDatabase(["p1"])
        read = mock.Mock(return_value=SHOP)
        with (
            mock.patch.object(customer_products, "for_you_candidates", read),
            mock.patch.object(customer_products, "open_database", database.open),
        ):
            for price in range(300):
                matching_candidates([SHOWN_PRODUCT, "p.price_iqd >= %s"], [price])
        read.assert_called_once_with([SHOWN_PRODUCT], [])
        kept = [key for key in short_cache._answers if key.startswith("for-you")]
        self.assertEqual(kept, [customer_products.ALL_CANDIDATES_KEY])

    def test_a_filter_keeps_only_the_matching_products(self):
        found, _, database = self.run_with(
            SHOP, ["p7", "p2", "gone"], [SHOWN_PRODUCT, "p.price_iqd >= %s"], [5000]
        )
        self.assertEqual([candidate.id for candidate in found], ["p2", "p7"])
        sql, values = database.statements[0]
        self.assertIn("SELECT p.id", sql)
        self.assertIn("p.price_iqd >= %s", sql)
        self.assertEqual(values, [5000])

    def test_no_filter_needs_no_extra_query(self):
        found, _, database = self.run_with(SHOP, [], [SHOWN_PRODUCT], [])
        self.assertEqual(found, SHOP)
        self.assertEqual(database.statements, [])

    def test_a_bigger_shop_reads_the_filter_itself_without_keeping_it(self):
        big = [
            Candidate(f"p{i}", "s1", None, None, None)
            for i in range(customer_products.FOR_YOU_LIMIT)
        ]
        conditions = [SHOWN_PRODUCT, "p.gender IN (%s, 'unisex')"]
        _, read, database = self.run_with(big, [], conditions, ["men"])
        self.assertEqual(read.call_args_list[-1], mock.call(conditions, ["men"]))
        self.assertEqual(database.statements, [])
        kept = [key for key in short_cache._answers if key.startswith("for-you")]
        self.assertEqual(kept, [customer_products.ALL_CANDIDATES_KEY])


if __name__ == "__main__":
    unittest.main()
