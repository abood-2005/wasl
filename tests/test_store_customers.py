"""The seller site's Customers page (backend/store_customers.py)."""

import unittest
from contextlib import contextmanager
from datetime import datetime, timezone
from unittest import mock

from fastapi import Response

from backend import store_customers

FIRST = datetime(2026, 10, 1, 9, 0, tzinfo=timezone.utc)
LAST = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)


class PretendDatabase:
    def __init__(self, rows):
        self.rows = rows
        self.statements = []

    @contextmanager
    def open(self):
        database = self

        class Cursor:
            def execute(self, sql, values=None):
                database.statements.append((sql, values))

            def fetchone(self):
                return (120, 38, 5_000_000, 2_100_000)

            def fetchall(self):
                return database.rows

        class Connection:
            @contextmanager
            def cursor(self):
                yield Cursor()

        yield Connection()


def customers(database, **query):
    options = {"period": "all", "sort": "orders", "repeat": False, "offset": 0} | query
    with mock.patch.object(store_customers, "open_database", database.open):
        return store_customers.list_customers(Response(), identity={"store_id": "s1"}, **options)


class CustomersTests(unittest.TestCase):
    def test_totals_and_each_customer(self):
        database = PretendDatabase([("c:7", "Sara Ali", "0770", 6, 214000, FIRST, LAST)])
        result = customers(database)
        self.assertEqual(
            result["summary"],
            {
                "customers": 120,
                "repeatCustomers": 38,
                "spentIqd": 5_000_000,
                "repeatSpentIqd": 2_100_000,
            },
        )
        self.assertEqual(
            result["items"],
            [
                {
                    "key": "c:7",
                    "name": "Sara Ali",
                    "phone": "0770",
                    "orders": 6,
                    "spentIqd": 214000,
                    "firstOrderAt": FIRST.isoformat(),
                    "lastOrderAt": LAST.isoformat(),
                }
            ],
        )
        self.assertIsNone(result["nextOffset"])

    def test_period_sort_repeat_and_pages(self):
        row = ("p:0790", None, None, 2, 0, FIRST, LAST)
        database = PretendDatabase([row] * (store_customers.PAGE_SIZE + 1))
        result = customers(database, period="30", sort="spent", repeat=True, offset=50)
        self.assertEqual(len(result["items"]), store_customers.PAGE_SIZE)
        self.assertEqual(result["nextOffset"], 100)
        self.assertEqual(result["items"][0]["name"], "")

        page_sql, values = database.statements[1]
        self.assertIn("ORDER BY spent DESC", page_sql)
        self.assertEqual((values["days"], values["repeat"], values["offset"]), (30, True, 50))
        # Only this store's orders, never cancelled ones.
        self.assertEqual(values["store"], "s1")
        self.assertIn("IS DISTINCT FROM 'Cancelled'", page_sql)
        # Customers are grouped by their phone, in one form.
        self.assertIn("'p:' || regexp_replace", page_sql)

    def test_one_customers_orders(self):
        database = PretendDatabase([("ORD-1", {"status": "Delivered"})])
        with mock.patch.object(store_customers, "open_database", database.open):
            result = store_customers.list_customer_orders(
                Response(), key="c:7", identity={"store_id": "s1"}
            )
        self.assertEqual(result, {"items": [{"status": "Delivered", "reference": "ORD-1"}]})
        self.assertEqual(database.statements[0][1]["store"], "s1")


if __name__ == "__main__":
    unittest.main()
