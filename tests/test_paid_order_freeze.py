"""An order Mooda has paid the store for (wasl_orders.mooda_payout_id) can't change status
(backend/store_orders.py): the coupon, points and stock would come back after the money went."""

import unittest
from contextlib import contextmanager
from unittest import mock

from fastapi import BackgroundTasks, HTTPException

from backend import store_orders

IDENTITY = {"store_id": "s1", "account_id": "a1", "role": "Owner", "email": "o@shop.iq"}


class Past(Exception):
    """The update went past the checks (to the stock moves)."""


class Database:
    def __init__(self, payout_id, status="Delivered"):
        self.order = {"status": status, "phone": "+9647701234567", "lines": []}
        self.payout_id = payout_id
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
                    return (dict(database.order), "c1", "k1", database.payout_id)
                if "wasl_coupon_uses" in self.last:
                    return (None, None, 0, 0)
                if "wasl_first_order_taken" in self.last:
                    return (False,)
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


def change(database, status):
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


class PaidOrderTests(unittest.TestCase):
    def test_a_paid_order_cant_be_cancelled(self):
        with self.assertRaises(HTTPException) as caught:
            change(Database("p1"), "Cancelled")
        self.assertEqual(caught.exception.status_code, 409)
        self.assertEqual(caught.exception.detail, store_orders.PAID_BY_MOODA)

    def test_a_paid_order_cant_go_back_a_step(self):
        for status in ("New", "Confirmed", "With courier"):
            with self.subTest(status=status), self.assertRaises(HTTPException) as caught:
                change(Database("p1"), status)
            self.assertEqual(caught.exception.detail, store_orders.PAID_BY_MOODA)

    def test_nothing_after_the_check_runs(self):
        database = Database("p1")
        with self.assertRaises(HTTPException):
            change(database, "Cancelled")
        self.assertEqual(len(database.statements), 1)

    def test_the_same_status_is_still_fine(self):
        result = change(Database("p1"), "Delivered")
        self.assertEqual(result["status"], "Delivered")

    def test_an_order_not_paid_yet_can_change(self):
        with self.assertRaises(Past):
            change(Database(None), "Cancelled")

    def test_the_lock_reads_the_payment(self):
        database = Database(None)
        with self.assertRaises(Past):
            change(database, "With courier")
        self.assertIn("mooda_payout_id", database.statements[0][0])
        self.assertIn("FOR UPDATE", database.statements[0][0])


if __name__ == "__main__":
    unittest.main()
