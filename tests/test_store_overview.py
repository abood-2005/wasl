"""The seller Overview's numbers for its two circle charts (backend/store_overview.py)."""

import unittest
from contextlib import contextmanager
from unittest import mock

from fastapi import Response

from backend import store_overview


class PretendDatabase:
    def __init__(self):
        self.statements = []

    @contextmanager
    def open(self):
        database = self

        class Cursor:
            def execute(self, sql, values=None):
                database.statements.append((sql, values))
                self.sql = sql

            def fetchone(self):
                if "FROM wasl_products" in self.sql:
                    return (12, 2, 3)
                return (7,)

            def fetchall(self):
                if "GROUP BY status" in self.sql and "created_at >= %s" in self.sql:
                    return [("New", 3), ("Delivered", 1), ("Cancelled", 1)]
                if "GROUP BY status" in self.sql:
                    return [("New", 4), ("With courier", 2)]
                return []

        @contextmanager
        def cursor():
            yield Cursor()

        connection = mock.Mock()
        connection.cursor = cursor
        yield connection


class OverviewChartTests(unittest.TestCase):
    def overview(self):
        database = PretendDatabase()
        with mock.patch.object(store_overview, "open_database", database.open):
            answer = store_overview.get_store_overview(
                Response(), identity={"store_id": "store-1", "role": "Seller"}
            )
        return answer, database.statements

    def test_the_chart_numbers(self):
        answer, _ = self.overview()
        self.assertEqual(answer["ordersToday"], 5)
        self.assertEqual(answer["ordersTodayByStatus"], {"New": 3, "Delivered": 1, "Cancelled": 1})
        self.assertEqual(answer["activeProducts"], 12)
        self.assertEqual(answer["outOfStockProducts"], 2)
        self.assertEqual(answer["inactiveProducts"], 3)
        self.assertEqual(answer["openOrdersByStatus"], {"New": 4, "With courier": 2})
        self.assertNotIn("deliveredTodayIqd", answer)

    def test_open_orders_are_unfinished_and_from_before_today(self):
        _, statements = self.overview()
        sql, values = next((s, v) for s, v in statements if "'With courier'" in s)
        self.assertIn("status IN ('New', 'Confirmed', 'With courier')", sql)
        self.assertIn("created_at < %s", sql)
        self.assertNotIn("created_at >= %s", sql)
        self.assertEqual(values[0], "store-1")

    def test_products_deleted_forever_are_not_counted(self):
        # Deleting forever removes the row, so counting rows with deleted_at set is enough.
        _, statements = self.overview()
        sql = next(s for s, _ in statements if "FROM wasl_products" in s and "FILTER" in s)
        self.assertIn("deleted_at IS NOT NULL", sql)


if __name__ == "__main__":
    unittest.main()
