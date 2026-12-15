"""Reopening a cancelled order must not give a customer a second first-order discount
(backend/store_orders.py, migration 0087)."""

import unittest
from contextlib import contextmanager
from unittest import mock

from fastapi import BackgroundTasks, HTTPException

from backend import store_orders

IDENTITY = {"store_id": "s1", "account_id": "a1", "role": "Owner", "email": "o@shop.iq"}
ORDER = {"status": "Cancelled", "phone": "+9647701234567", "lines": []}


class Past(Exception):
    """The update went past the first-order check (to the stock moves)."""


class Database:
    def __init__(self, taken, coupon_id="k1"):
        self.taken = taken
        self.coupon_id = coupon_id
        self.statements = []

    @contextmanager
    def open(self):
        database = self

        class Cursor:
            last = None

            def execute(self, sql, values=None):
                database.statements.append((" ".join(sql.split()), values))
                self.last = sql

            def fetchone(self):
                if "FROM wasl_orders" in self.last and "FOR UPDATE" in self.last:
                    return (dict(ORDER), "c1", database.coupon_id, None)
                if "wasl_coupon_uses" in self.last:
                    return (None, None, 0, 0)
                if "wasl_first_order_taken" in self.last:
                    return (database.taken,)
                raise Past

            def fetchall(self):
                raise Past

        class Connection:
            def cursor(self):
                @contextmanager
                def cursor():
                    yield Cursor()

                return cursor()

        yield Connection()

    def ran(self, text):
        return [values for sql, values in self.statements if text in sql]


def reopen(database):
    with (
        mock.patch.object(store_orders, "open_database", database.open),
        mock.patch.object(store_orders, "lock_active_store"),
    ):
        return store_orders.update_store_order_status(
            "R-1",
            store_orders.UpdateStoreOrderStatusRequest(status="New"),
            BackgroundTasks(),
            identity=IDENTITY,
        )


class FirstOrderReopenTests(unittest.TestCase):
    def test_refused_when_the_discount_was_used_again(self):
        database = Database(taken=True)
        with self.assertRaises(HTTPException) as caught:
            reopen(database)
        self.assertEqual(caught.exception.status_code, 409)
        self.assertEqual(caught.exception.detail, store_orders.FIRST_ORDER_TAKEN)
        self.assertEqual(database.ran("wasl_first_order_taken"), [("k1", "c1", "+9647701234567")])

    def test_allowed_when_it_was_not(self):
        database = Database(taken=False)
        with self.assertRaises(Past):
            reopen(database)
        self.assertTrue(database.ran("wasl_first_order_taken"))

    def test_an_order_without_a_coupon_is_not_checked(self):
        database = Database(taken=True, coupon_id=None)
        with self.assertRaises(Past):
            reopen(database)
        self.assertFalse(database.ran("wasl_first_order_taken"))
        self.assertFalse(database.ran("wasl_coupon_uses"))


class MigrationTests(unittest.TestCase):
    def test_the_function(self):
        with open("migration/versions/0087_first_order_reopen.py", encoding="utf-8") as file:
            text = file.read()
        self.assertIn('down_revision = "0086_no_invite_reward"', text)
        self.assertIn("SECURITY DEFINER SET search_path = public", text)
        self.assertIn("c.invite_of IS NOT NULL OR c.first_order_only", text)
        self.assertIn("o.status IS DISTINCT FROM 'Cancelled'", text)
        self.assertIn("o.customer_id = p_customer OR o.data->>'phone' = p_phone", text)
        self.assertIn("DROP FUNCTION IF EXISTS wasl_first_order_taken(text, text, text)", text)


if __name__ == "__main__":
    unittest.main()
