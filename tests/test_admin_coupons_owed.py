"""Why Mooda owes a store (backend/admin_coupons.py list_owed_orders)."""

import unittest
from unittest import mock

from backend import admin_coupons


class OwedOrdersTests(unittest.TestCase):
    def test_each_order_with_its_reasons(self):
        rows = [
            (
                "A1B2",
                "Delivered",
                {
                    "createdAt": "2026-12-10T10:00:00+00:00",
                    "coupon": {"code": "EID10", "moodaPaysIqd": 5000},
                    "points": {"used": 200, "moodaPaysIqd": 2000},
                },
                False,
                False,
            ),
            ("C3D4", "New", {"freeDelivery": {"feeIqd": 3000, "moodaPaysIqd": 3000}}, False, False),
            (
                "E5F6",
                "Confirmed",
                {"coupon": {"code": "SARA4K", "moodaPaysIqd": 4000}},
                True,
                False,
            ),
        ]
        cursor = mock.MagicMock()
        cursor.fetchall.return_value = rows
        database = mock.MagicMock()
        database.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value = (
            cursor
        )
        with mock.patch.object(admin_coupons, "open_database", database):
            result = admin_coupons.list_owed_orders("s1", email="admin@mooda.company")
        self.assertEqual(cursor.execute.call_args.args[1], ("s1",))
        first, second, third = result["orders"]
        self.assertEqual(first["moodaPaysIqd"], 7000)
        self.assertEqual(
            first["reasons"],
            [
                {"kind": "coupon", "code": "EID10", "moodaPaysIqd": 5000},
                {"kind": "points", "used": 200, "moodaPaysIqd": 2000},
            ],
        )
        # Free delivery is Mooda's own cost with the delivery company: never owed to a store,
        # even on orders saved with the old store/Mooda split.
        self.assertEqual((second["reasons"], second["moodaPaysIqd"]), ([], 0))
        self.assertEqual(second["placedAt"], None)
        self.assertEqual(third["reasons"][0]["kind"], "invite code")
        self.assertFalse(result["limited"])

    def test_a_store_part_only_is_not_a_reason(self):
        order = admin_coupons.owed_order_json(
            ("X1", "Delivered", {"coupon": {"code": "S", "moodaPaysIqd": 0}}, False, False)
        )
        self.assertEqual(order["reasons"], [])


if __name__ == "__main__":
    unittest.main()
