"""Reopening a cancelled order must not give a Gold customer a second free delivery in one
month (backend/store_orders.py, migration 0088)."""

import unittest
from contextlib import contextmanager
from unittest import mock

from fastapi import BackgroundTasks, HTTPException

from backend import store_orders

IDENTITY = {"store_id": "s1", "account_id": "a1", "role": "Owner", "email": "o@shop.iq"}
GOLD = {"feeIqd": 5000, "moodaPaysIqd": 5000, "storePaysIqd": 0, "goldTier": True}
STORE_OFFER = {"feeIqd": 5000, "moodaPaysIqd": 0, "storePaysIqd": 5000}


class Past(Exception):
    """The update went past the reopen checks (to the stock moves)."""


class Database:
    def __init__(self, free_delivery, taken):
        self.order = {"status": "Cancelled", "phone": "+9647701234567", "lines": []}
        if free_delivery is not None:
            self.order["freeDelivery"] = free_delivery
        self.taken = taken
        self.statements = []

    @contextmanager
    def open(self):
        database = self

        class Cursor:
            last = ""

            def execute(self, sql, values=None):
                database.statements.append((" ".join(sql.split()), values))
                self.last = sql

            def fetchone(self):
                if "FROM wasl_orders" in self.last and "FOR UPDATE" in self.last:
                    return (dict(database.order), "c1", None, None)
                if "wasl_gold_delivery_taken" in self.last:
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


def change(database, status="New"):
    with (
        mock.patch.object(store_orders, "open_database", database.open),
        mock.patch.object(store_orders, "lock_active_store"),
    ):
        return store_orders.update_store_order_status(
            "R-1",
            store_orders.UpdateStoreOrderStatusRequest(status=status),
            BackgroundTasks(),
            identity=IDENTITY,
        )


class GoldDeliveryReopenTests(unittest.TestCase):
    def test_refused_when_the_month_free_delivery_was_used_again(self):
        database = Database(GOLD, taken=True)
        with self.assertRaises(HTTPException) as caught:
            change(database)
        self.assertEqual(caught.exception.status_code, 409)
        self.assertEqual(caught.exception.detail, store_orders.GOLD_DELIVERY_TAKEN)
        self.assertEqual(database.ran("wasl_gold_delivery_taken"), [("s1", "R-1")])

    def test_allowed_when_it_was_not(self):
        database = Database(GOLD, taken=False)
        with self.assertRaises(Past):
            change(database)
        self.assertTrue(database.ran("wasl_gold_delivery_taken"))

    def test_the_store_offer_is_not_checked(self):
        database = Database(STORE_OFFER, taken=True)
        with self.assertRaises(Past):
            change(database)
        self.assertFalse(database.ran("wasl_gold_delivery_taken"))

    def test_an_order_without_free_delivery_is_not_checked(self):
        database = Database(None, taken=True)
        with self.assertRaises(Past):
            change(database)
        self.assertFalse(database.ran("wasl_gold_delivery_taken"))


class MigrationTests(unittest.TestCase):
    def test_the_function(self):
        with open("migration/versions/0088_gold_delivery_reopen.py", encoding="utf-8") as file:
            text = file.read()
        self.assertIn('down_revision = "0087_first_order_reopen"', text)
        self.assertIn("SECURITY DEFINER SET search_path = public", text)
        self.assertIn("me.store_id = p_store AND me.reference = p_reference", text)
        self.assertIn("o.status IS DISTINCT FROM 'Cancelled'", text)
        self.assertIn("NOT (o.store_id = me.store_id AND o.reference = me.reference)", text)
        self.assertIn("date_trunc('month', me.created_at AT TIME ZONE 'Asia/Baghdad')", text)
        self.assertIn("DROP FUNCTION IF EXISTS wasl_gold_delivery_taken(text, text)", text)


if __name__ == "__main__":
    unittest.main()
