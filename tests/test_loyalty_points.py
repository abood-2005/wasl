"""Mooda points (backend/loyalty_points.py): how many are earned and used, and that an
order's points follow it when it is placed, cancelled, reopened, delivered or moved back."""

import unittest

from fastapi import HTTPException

from backend import customer_orders, loyalty_points


class FakeCursor:
    """Answers the balance and the order's rows; records what is written."""

    def __init__(self, balance, rows=()):
        self.balance = balance
        self.rows = list(rows)
        self.written = []
        self.last = ""

    def execute(self, sql, values=()):
        self.last = sql
        if "INSERT INTO wasl_loyalty_points" in sql:
            self.written.append((values[3], values[4]))

    def fetchone(self):
        return (self.balance,)

    def fetchall(self):
        return self.rows


def settle(data, balance, rows=(), customer="c1"):
    cursor = FakeCursor(balance, rows)
    change = loyalty_points.settle_order(cursor, "s1", "ORD-1", data, customer)
    return change, cursor.written


class RulesTests(unittest.TestCase):
    def test_five_points_for_each_1000_iqd(self):
        self.assertEqual(loyalty_points.points_for(50_000), 250)
        self.assertEqual(loyalty_points.points_for(199), 0)
        self.assertEqual(loyalty_points.points_for(-5), 0)

    def test_coupon_and_points_together_at_most_half(self):
        # Half of 50,000 is 25,000; the coupon took 10,000, so 1,500 points fit.
        self.assertEqual(loyalty_points.points_to_use(1_000, 50_000, 10_000), 1_000)
        self.assertEqual(loyalty_points.points_to_use(5_000, 50_000, 10_000), 1_500)
        self.assertEqual(loyalty_points.points_to_use(5_000, 50_000, 30_000), 0)
        self.assertEqual(loyalty_points.points_to_use(0, 50_000, 0), 0)


class SettleTests(unittest.TestCase):
    def test_a_new_order_spends_its_points(self):
        change, written = settle({"status": "New", "points": {"used": 100}}, balance=300)
        self.assertEqual(written, [("spent", -100)])
        self.assertEqual(change, {"spent": -100, "earned": 0})

    def test_cancelling_gives_them_back(self):
        _change, written = settle(
            {"status": "Cancelled", "points": {"used": 100}}, balance=200, rows=[("spent", -100)]
        )
        self.assertEqual(written, [("spent", 100)])

    def test_reopening_needs_the_points_again(self):
        data = {"status": "New", "points": {"used": 100}}
        _change, written = settle(data, balance=150, rows=[("spent", 0)])
        self.assertEqual(written, [("spent", -100)])
        with self.assertRaises(HTTPException) as caught:
            settle(data, balance=50, rows=[("spent", 0)])
        self.assertEqual(caught.exception.status_code, 409)

    def test_rating_a_delivered_order_earns(self):
        _change, written = settle({"status": "Delivered", "pointsEarned": 250}, balance=0)
        self.assertEqual(written, [("earned", 250)])

    def test_no_longer_delivered_takes_back_what_is_left(self):
        _change, written = settle(
            {"status": "With courier", "pointsEarned": 250}, balance=100, rows=[("earned", 250)]
        )
        self.assertEqual(written, [("earned", -100)])

    def test_nothing_changes_twice(self):
        _change, written = settle(
            {"status": "Delivered", "pointsEarned": 250, "points": {"used": 40}},
            balance=500,
            rows=[("earned", 250), ("spent", -40)],
        )
        self.assertEqual(written, [])

    def test_an_order_without_an_account_has_no_points(self):
        change, written = settle({"status": "Cancelled", "points": {"used": 9}}, 0, customer=None)
        self.assertEqual((change, written), ({"earned": 0, "spent": 0}, []))


class OrderJsonTests(unittest.TestCase):
    def test_the_app_gets_the_points(self):
        data = {
            "status": "Delivered",
            "subtotalIqd": 50_000,
            "productValueIqd": 49_000,
            "deliveryFeeIqd": 5_000,
            "points": {"used": 100, "discountIqd": 1_000},
            "pointsEarned": 245,
        }
        order = customer_orders.order_json(("s1", "Rose", False, None, "ORD-1", data, 3))
        self.assertEqual((order["pointsUsed"], order["pointsDiscount"]), (100, 1_000))
        self.assertEqual(order["pointsEarned"], 245)
        self.assertEqual(order["total"], 54_000)

    def test_earned_points_only_while_delivered(self):
        data = {"status": "With courier", "productValueIqd": 1, "pointsEarned": 245}
        order = customer_orders.order_json(("s1", "Rose", False, None, "ORD-1", data, 3))
        self.assertEqual(order["pointsEarned"], 0)


if __name__ == "__main__":
    unittest.main()
