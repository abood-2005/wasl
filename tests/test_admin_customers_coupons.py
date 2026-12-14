"""The coupon each order used, on the admin Customers page (backend/admin_customers.py)."""

import unittest

from backend import admin_customers


def order(data):
    return admin_customers.order_json(("ORD-1", "s1", "Sunny store", data, True, None, "Dress"))


class CouponUsedTests(unittest.TestCase):
    def test_a_mooda_coupon(self):
        data = {
            "discountIqd": 5000,
            "coupon": {"code": "EID10", "fromMooda": True, "moodaPaysIqd": 5000},
        }
        self.assertEqual(
            order(data)["coupon"], {"code": "EID10", "fromMooda": True, "discountIqd": 5000}
        )

    def test_a_store_coupon(self):
        data = {"discountIqd": 2500, "coupon": {"code": "SUNNY5", "fromMooda": False}}
        self.assertEqual(order(data)["coupon"]["fromMooda"], False)

    def test_no_coupon(self):
        self.assertIsNone(order({"status": "New"})["coupon"])
        self.assertIsNone(order({"coupon": {}})["coupon"])
        self.assertIsNone(order(None)["coupon"])


if __name__ == "__main__":
    unittest.main()
