"""Every customer for the admin Database page (backend/admin_customers.py all_customers)."""

import unittest
from datetime import datetime, timezone
from unittest import mock

from backend import admin_customers
from tests.test_admin_customers import PretendDatabase

JOINED = datetime(2026, 11, 3, 9, 0, tzinfo=timezone.utc)


class AllCustomersTests(unittest.TestCase):
    def listed(self, rows):
        database = PretendDatabase(rows=rows)
        with mock.patch.object(admin_customers, "open_database", database.open):
            return admin_customers.all_customers(_admin="admin@mooda.company"), database

    def test_blocked_ones_too(self):
        rows = [
            ("c2", "Ali", "+9647711111111", JOINED, JOINED, "Fake orders", 3, JOINED),
            ("c1", None, "+9647701234567", JOINED, None, None, 0, None),
        ]
        result, database = self.listed(rows)
        blocked, active = result["items"]
        self.assertEqual(blocked["blocked"], {"at": JOINED.isoformat(), "reason": "Fake orders"})
        self.assertEqual(blocked["orders"], 3)
        self.assertIsNone(active["blocked"])
        self.assertEqual(active["name"], "")
        self.assertIsNone(active["lastSeenAt"])
        self.assertFalse(result["limited"])
        sql, _values = database.statements[0]
        self.assertNotIn("blocked_at IS NULL", sql)

    def test_at_most_max_all(self):
        row = ("c", "A", "+964", JOINED, None, None, 0, None)
        with mock.patch.object(admin_customers, "MAX_ALL", 2):
            result, _database = self.listed([row, row, row])
        self.assertEqual(len(result["items"]), 2)
        self.assertTrue(result["limited"])

    def test_all_is_not_a_customer_id(self):
        paths = [route.path for route in admin_customers.router.routes]
        self.assertLess(
            paths.index("/api/admin/customers/all"),
            paths.index("/api/admin/customers/{customer_id}"),
        )


if __name__ == "__main__":
    unittest.main()
