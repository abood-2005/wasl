"""Invite a friend (backend/invites.py, customer_coupons.py): the code's rules at checkout,
the customer's invite page, and that invite coupons stay off the coupon lists."""

import re
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

from fastapi import HTTPException

from backend import admin_coupons, customer_coupons, invites, store_coupons
from tests.test_admin_moderation import PretendDatabase

SARA = {"id": "c-sara", "phone": "+9647700000001"}
ALI = {"id": "c-ali", "phone": "+9647700000002"}


def invite(**changes):
    coupon = {
        "id": "inv1",
        "storeId": None,
        "code": "INV-7K2PQ9",
        "kind": "amount",
        "value": 4000,
        "maxDiscountIqd": None,
        "minOrderIqd": 20000,
        "startsAt": None,
        "endsAt": None,
        "maxUses": 1,
        "maxUsesPerCustomer": None,
        "storeSharePercent": 0,
        "paused": False,
        "inviteOf": SARA["id"],
        "firstOrderOnly": False,
    }
    return {**coupon, **changes}


def check(coupon, customer, answers, subtotal=25000):
    database = PretendDatabase(one=answers)
    with database.open() as connection:
        with connection.cursor() as cursor:
            return customer_coupons.coupon_discount(cursor, coupon, subtotal, customer), database


class CheckoutTests(unittest.TestCase):
    def refused(self, coupon, customer, answers, subtotal=25000):
        with self.assertRaises(HTTPException) as caught:
            check(coupon, customer, answers, subtotal)
        return caught.exception.detail["code"]

    def test_a_friends_first_order_gets_4000_paid_by_mooda(self):
        result, database = check(invite(), ALI, [(False,), (0, 0)])
        self.assertEqual(result["discountIqd"], 4000)
        self.assertEqual(result["moodaPaysIqd"], 4000)
        self.assertEqual(result["storePaysIqd"], 0)
        self.assertTrue(result["invite"])
        sql, values = database.statements[0]
        self.assertIn("customer_id = %s OR data ->> 'phone' = %s", sql)
        self.assertEqual(values, (ALI["id"], ALI["phone"]))

    def test_never_its_owner(self):
        self.assertEqual(self.refused(invite(), SARA, []), "coupon_own_invite")

    def test_only_a_first_order(self):
        self.assertEqual(self.refused(invite(), ALI, [(True,)]), "coupon_first_order_only")

    def test_once_used_it_stops_working(self):
        self.assertEqual(self.refused(invite(), ALI, [(False,), (1, 0)]), "coupon_used_up")

    def test_needs_20000(self):
        self.assertEqual(self.refused(invite(), ALI, [], subtotal=19999), "coupon_min_order")

    def test_other_coupons_skip_the_invite_rules(self):
        result, database = check(invite(inviteOf=None, maxUses=None), SARA, [])
        self.assertFalse(result["invite"])
        self.assertEqual(database.statements, [])

    def test_a_reward_is_found_only_by_its_owner(self):
        database = PretendDatabase(one=None)
        with database.open() as connection:
            with connection.cursor() as cursor:
                with self.assertRaises(HTTPException):
                    customer_coupons.find_coupon(cursor, "s1", "gift-ab12cd34", ALI["id"])
        sql, values = database.statements[0]
        self.assertIn("for_customer IS NULL OR for_customer = %(customer_id)s", sql)
        self.assertEqual(values["customer_id"], ALI["id"])
        self.assertEqual(values["code"], "GIFT-AB12CD34")


class InvitePageTests(unittest.TestCase):
    def page(self, answers):
        database = PretendDatabase(one=answers)
        with mock.patch.object(invites, "open_database", database.open):
            return invites.get_my_invite(customer=SARA), database

    def test_the_code_is_made_the_first_time(self):
        result, database = self.page([None, ("inv1", "INV-7K2PQ9"), None, None])
        self.assertEqual(result["code"], "INV-7K2PQ9")
        self.assertEqual(result["status"], "open")
        self.assertIsNone(result["reward"])
        self.assertTrue(database.ran("ON CONFLICT (invite_of)"))
        _sql, values = database.statements[2]
        self.assertRegex(values[1], r"^INV-[A-HJ-NP-Z2-9]{6}$")
        self.assertEqual(values[2:], (4000, 20000, SARA["id"]))

    def test_waiting_for_the_friends_order(self):
        result, _ = self.page([("inv1", "INV-7K2PQ9"), ("With courier",), None])
        self.assertEqual(result["status"], "waiting")

    def test_rewarded(self):
        ends = datetime.now(timezone.utc) + timedelta(days=60)
        reward = ("GIFT-AB12CD34", 4000, 20000, ends, False, False)
        result, _ = self.page([("inv1", "INV-7K2PQ9"), ("Delivered",), reward])
        self.assertEqual(result["status"], "rewarded")
        self.assertEqual(result["reward"]["code"], "GIFT-AB12CD34")
        self.assertFalse(result["reward"]["used"])

    def test_codes_are_easy_to_read(self):
        for _ in range(50):
            self.assertTrue(re.fullmatch(r"INV-[A-HJ-NP-Z2-9]{6}", invites.new_code()))


class ListsTests(unittest.TestCase):
    def test_invite_coupons_are_not_listed(self):
        for sql in (admin_coupons.LIST_SQL, store_coupons.LIST_SQL):
            self.assertIn("invite_of IS NULL AND c.for_customer IS NULL", sql)


if __name__ == "__main__":
    unittest.main()
