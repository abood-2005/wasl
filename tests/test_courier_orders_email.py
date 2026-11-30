"""The daily email of a store's orders With courier (backend/courier_orders_email.py)."""

import unittest
from datetime import datetime, timezone
from unittest import mock

from backend import courier_orders_email


class ClaimTests(unittest.TestCase):
    def test_once_a_day_from_10_for_stores_with_courier_orders(self):
        cursor = mock.Mock()
        cursor.fetchall.return_value = [("store-1",)]
        self.assertEqual(courier_orders_email.claim_stores(cursor), ["store-1"])
        sql, params = cursor.execute.call_args.args
        self.assertEqual(params, (10,))
        self.assertIn("o.status = 'With courier'", sql)
        self.assertIn("o.deleted_at IS NULL", sql)
        self.assertIn("s.courier_email_on < (now() AT TIME ZONE 'Asia/Baghdad')::date", sql)


class EmailTextTests(unittest.TestCase):
    def test_lists_every_order_and_the_total(self):
        first = datetime(2026, 11, 27, 22, 30, tzinfo=timezone.utc)
        second = datetime(2026, 11, 29, 9, 0, tzinfo=timezone.utc)
        subject, text = courier_orders_email.email_text(
            "Rose", [("ORD-1031", second), ("ORD-1028", first)]
        )
        self.assertEqual(subject, "Mooda: 2 orders are with the courier")
        self.assertIn("- ORD-1028 (placed 28/11/2026)", text)
        self.assertIn("- ORD-1031 (placed 29/11/2026)", text)
        self.assertLess(text.index("ORD-1028"), text.index("ORD-1031"))
        self.assertIn("Total with the courier: 2", text)

    def test_one_order(self):
        placed = datetime(2026, 11, 29, 9, 0, tzinfo=timezone.utc)
        subject, text = courier_orders_email.email_text("Rose", [("ORD-1031", placed)])
        self.assertEqual(subject, "Mooda: 1 order is with the courier")
        self.assertIn("Total with the courier: 1", text)


if __name__ == "__main__":
    unittest.main()
