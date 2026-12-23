"""An answer from the store and a withdrawal by the customer at the same moment
(backend/order_exchanges.py): both lock the order first, then its request, so neither waits
for the other forever."""

import unittest
from contextlib import contextmanager
from unittest import mock

from fastapi import BackgroundTasks, HTTPException

from backend import order_exchanges

IDENTITY = {"store_id": "s1", "email": "a@b.c", "role": "Owner"}
CUSTOMER = {"id": "c1", "phone": "+9647700000000"}


class PretendDatabase:
    """One order with one request. Remembers the rows locked or changed, in turn."""

    def __init__(self, state="requested", withdrawn_meanwhile=False):
        self.state = state
        self.withdrawn_meanwhile = withdrawn_meanwhile
        self.held = []

    @contextmanager
    def open(self):
        connection = mock.Mock()
        connection.cursor.return_value = mock.MagicMock(
            __enter__=lambda _self: self, __exit__=lambda *_args: False
        )
        yield connection

    def execute(self, sql, values=None):
        sql = " ".join(sql.split())
        table = "order" if "wasl_orders" in sql else "request"
        if sql.endswith("FOR UPDATE") or sql.startswith("UPDATE"):
            if table not in self.held:
                self.held.append(table)
            if table == "order" and self.withdrawn_meanwhile:
                # The customer's withdrawal was saved while the store waited for the order.
                self.state = "cancelled"
        if table == "order":
            self.row = ({"exchange": {"id": 7, "status": self.state, "items": []}}, "c1")
        elif sql.startswith("SELECT order_reference"):
            self.row = ("MD-1",)
        else:
            self.row = (self.state,)

    def fetchone(self):
        return self.row


class SameMomentTests(unittest.TestCase):
    def run_with(self, database, action):
        with (
            mock.patch.object(order_exchanges, "open_database", database.open),
            mock.patch.object(order_exchanges, "record_store_activity"),
            mock.patch.object(order_exchanges, "record_customer_activity"),
            mock.patch.object(order_exchanges, "save_order", return_value={}),
        ):
            return action()

    def accept(self):
        return order_exchanges.accept_exchange(7, BackgroundTasks(), IDENTITY)

    def decline(self):
        request = order_exchanges.DeclineRequest()
        return order_exchanges.decline_exchange(7, request, BackgroundTasks(), IDENTITY)

    def withdraw(self):
        return order_exchanges.withdraw_exchange("s1", "MD-1", CUSTOMER)

    def test_everyone_locks_the_order_first(self):
        for action in (self.accept, self.decline, self.withdraw):
            with self.subTest(action.__name__):
                database = PretendDatabase()
                self.run_with(database, action)
                self.assertEqual(database.held, ["order", "request"])

    def test_withdrawn_while_the_store_waited(self):
        for action in (self.accept, self.decline):
            with self.subTest(action.__name__):
                with self.assertRaises(HTTPException) as caught:
                    self.run_with(PretendDatabase(withdrawn_meanwhile=True), action)
                self.assertEqual(caught.exception.status_code, 409)
                self.assertIn("customer withdrew it", caught.exception.detail)


if __name__ == "__main__":
    unittest.main()
