"""Invite a friend (backend/invites.py, customer_coupons.py): the code's rules at checkout,
the customer's invite page, and that invite coupons stay off the coupon lists."""

import inspect
import re
import unittest
from unittest import mock

from fastapi import HTTPException

from backend import (
    admin_coupons,
    admin_invites,
    customer_coupons,
    invites,
    push,
    store_coupons,
    store_orders,
)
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
        self.assertIn("customer_id = %s OR (data ->> 'phone' = %s", " ".join(sql.split()))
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
        result, database = self.page([None, ("inv1", "INV-7K2PQ9"), None])
        self.assertEqual(result["code"], "INV-7K2PQ9")
        self.assertEqual(result["status"], "open")
        self.assertNotIn("reward", result)
        self.assertTrue(database.ran("ON CONFLICT (invite_of)"))
        _sql, values = database.statements[2]
        self.assertRegex(values[1], r"^INV-[A-HJ-NP-Z2-9]{6}$")
        self.assertEqual(values[2:], (4000, 20000, SARA["id"]))

    def test_waiting_for_the_friends_order(self):
        result, _ = self.page([("inv1", "INV-7K2PQ9"), ("With courier",)])
        self.assertEqual(result["status"], "waiting")

    def test_delivered_gives_the_inviter_nothing(self):
        result, database = self.page([("inv1", "INV-7K2PQ9"), ("Delivered",)])
        self.assertEqual(result["status"], "delivered")
        self.assertNotIn("reward", result)
        self.assertFalse(database.ran("for_customer"))

    def test_codes_are_easy_to_read(self):
        for _ in range(50):
            self.assertTrue(re.fullmatch(r"INV-[A-HJ-NP-Z2-9]{6}", invites.new_code()))


class NoInviterRewardTests(unittest.TestCase):
    def test_a_status_change_gives_no_reward(self):
        source = inspect.getsource(store_orders)
        self.assertNotIn("settle_reward", source)
        self.assertNotIn("wasl_invite_reward", source)
        self.assertFalse(hasattr(invites, "settle_reward"))

    def test_no_reward_notification(self):
        self.assertFalse(hasattr(push, "notify_invite_reward"))
        self.assertFalse(hasattr(push, "INVITE_REWARD_TEXT"))

    def test_the_admin_report_has_no_rewards(self):
        database = PretendDatabase(one=[(3, 1)], rows=[])
        with mock.patch.object(admin_invites, "open_database", database.open):
            result = admin_invites.list_invites(_admin="admin")
        self.assertEqual(result, {"codes": 3, "used": 1, "items": []})
        self.assertFalse(database.ran("for_customer"))
        self.assertFalse(database.ran("reward_store_id"))

    def test_the_migration_drops_the_reward_function(self):
        with open("migration/versions/0086_no_invite_reward.py", encoding="utf-8") as file:
            text = file.read()
        self.assertIn('down_revision = "0085_points_earning"', text)
        self.assertIn("DROP FUNCTION IF EXISTS wasl_invite_reward(text, text)", text)


class ListsTests(unittest.TestCase):
    def test_invite_coupons_are_not_listed(self):
        for sql in (admin_coupons.LIST_SQL, store_coupons.LIST_SQL):
            self.assertIn("invite_of IS NULL AND c.for_customer IS NULL", sql)


if __name__ == "__main__":
    unittest.main()
