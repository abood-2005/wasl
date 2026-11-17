"""The settlement report lists delivered orders (backend/store_reports.py)."""

import unittest
from contextlib import contextmanager
from datetime import date, datetime
from io import BytesIO
from unittest import mock

from openpyxl import load_workbook

from backend import store_reports

ROWS = [
    (
        "ORD-1002",
        "Sara",
        "TS-1",
        "T-shirt (Black, Medium) × 2",
        30000,
        5000,
        datetime(2026, 11, 17, 14, 5),
    ),
    ("ORD-1001", "Ali", "CAP-1", "Cap", 12000, 5000, datetime(2026, 11, 17, 9, 30)),
]


class PretendDatabase:
    def __init__(self):
        self.statements = []

    @contextmanager
    def open(self):
        database = self

        class Cursor:
            def execute(self, sql, values=None):
                database.statements.append((sql, values))

            def fetchone(self):
                return ("Baghdad Shoes",)

            def fetchall(self):
                return ROWS

        @contextmanager
        def cursor():
            yield Cursor()

        connection = mock.Mock()
        connection.cursor = cursor
        yield connection


class SettlementReportTests(unittest.TestCase):
    def report(self):
        database = PretendDatabase()
        with mock.patch.object(store_reports, "open_database", database.open):
            answer = store_reports.settlement_report(
                period="daily", day=date(2026, 11, 17), identity={"store_id": "store-1"}
            )
        return answer, database.statements[-1]

    def test_only_orders_delivered_in_the_period(self):
        _, (sql, values) = self.report()
        self.assertIn("FROM wasl_orders AS o", sql)
        self.assertIn("o.status = 'Delivered'", sql)
        self.assertIn("o.delivered_at >=", sql)
        self.assertIn("o.deleted_at IS NULL", sql)
        self.assertNotIn("wasl_receipts", sql)
        self.assertEqual(values, ("store-1", date(2026, 11, 17), date(2026, 11, 18)))

    def test_the_total_is_the_products_value_without_delivery(self):
        answer, _ = self.report()
        self.assertEqual(answer.headers["X-Settlement-Count"], "2")
        sheet = load_workbook(BytesIO(answer.body)).active
        self.assertEqual(sheet["B6"].value, 2)
        self.assertEqual(sheet["B7"].value, 42000)
        self.assertEqual(sheet["A10"].value, "ORD-1002")
        self.assertEqual(sheet["E10"].value, 30000)
        self.assertEqual(sheet["F10"].value, 5000)
        self.assertEqual(sheet["E12"].value, 42000)


if __name__ == "__main__":
    unittest.main()
