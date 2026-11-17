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
                if "status = 'New'" in self.sql and "FILTER" in self.sql:
                    return (4, 2)
                return (7,)

            def fetchall(self):
                if "GROUP BY status" in self.sql:
                    return [("New", 3), ("Delivered", 1), ("Cancelled", 1)]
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
        self.assertEqual(answer["newOrders"], 4)
        self.assertEqual(answer["deliveredToday"], 2)
        self.assertNotIn("deliveredTodayIqd", answer)

    def test_new_is_any_day_and_delivered_is_today(self):
        _, statements = self.overview()
        sql, values = next(
            (s, v) for s, v in statements if "count(*) FILTER (WHERE status = 'New')" in s
        )
        self.assertIn("delivered_at >= %s", sql)
        self.assertNotIn("created_at", sql)
        self.assertEqual(values[2], "store-1")

    def test_products_deleted_forever_are_not_counted(self):
        # Deleting forever removes the row, so counting rows with deleted_at set is enough.
        _, statements = self.overview()
        sql = next(s for s, _ in statements if "FROM wasl_products" in s and "FILTER" in s)
        self.assertIn("deleted_at IS NOT NULL", sql)


if __name__ == "__main__":
    unittest.main()
