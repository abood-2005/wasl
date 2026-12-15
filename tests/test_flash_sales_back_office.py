"""Ended flash sales moved to the seller's Back office (backend/store_flash_sales.py)."""

import unittest
from contextlib import contextmanager
from datetime import datetime, timezone
from unittest import mock

from fastapi import HTTPException, Response

from backend import store_flash_sales

AT = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)
IDENTITY = {"store_id": "s1", "email": "owner@sunny.iq", "role": "owner"}


def sale_row(state):
    return ("f1", "p1", "Size shoes", "SKU-1", state, 20, AT, AT, 7, 1, 40000, 50000, None, None)


class Database:
    def __init__(self, one=(), many=()):
        self.one = list(one)
        self.many = list(many)
        self.statements = []

    @contextmanager
    def open(self):
        database = self

        class Cursor:
            def execute(self, sql, values=None):
                database.statements.append((" ".join(sql.split()), values))

            def fetchone(self):
                return database.one.pop(0)

            def fetchall(self):
                return database.many.pop(0)

        class Connection:
            @contextmanager
            def cursor(self):
                yield Cursor()

        yield Connection()


class MoveTests(unittest.TestCase):
    def test_an_ended_sale_moves(self):
        database = Database(one=[sale_row("ended"), sale_row("ended")])
        with (
            mock.patch.object(store_flash_sales, "open_database", database.open),
            mock.patch.object(store_flash_sales, "record_store_activity") as recorded,
        ):
            result = store_flash_sales.move_to_back_office("f1", identity=IDENTITY)
        self.assertEqual(result["state"], "ended")
        self.assertIn("SET moved_at = coalesce(moved_at, now())", database.statements[1][0])
        self.assertEqual(database.statements[1][1], ("s1", "f1"))
        recorded.assert_called_once()

    def test_a_running_sale_stays(self):
        database = Database(one=[sale_row("running")])
        with mock.patch.object(store_flash_sales, "open_database", database.open):
            with self.assertRaises(HTTPException) as caught:
                store_flash_sales.move_to_back_office("f1", identity=IDENTITY)
        self.assertEqual(caught.exception.status_code, 409)
        self.assertEqual(len(database.statements), 1)

    def test_another_stores_sale_is_not_found(self):
        database = Database(one=[None])
        with mock.patch.object(store_flash_sales, "open_database", database.open):
            with self.assertRaises(HTTPException) as caught:
                store_flash_sales.move_to_back_office("f9", identity=IDENTITY)
        self.assertEqual(caught.exception.status_code, 404)


class ListTests(unittest.TestCase):
    def test_discounts_leave_out_moved_sales(self):
        database = Database(many=[[]])
        with mock.patch.object(store_flash_sales, "open_database", database.open):
            store_flash_sales.list_flash_sales(Response(), identity=IDENTITY)
        self.assertIn("f.moved_at IS NULL", database.statements[0][0])

    def test_back_office_lists_moved_and_old_ended_sales(self):
        database = Database(many=[[sale_row("cancelled")]])
        with mock.patch.object(store_flash_sales, "open_database", database.open):
            result = store_flash_sales.list_flash_sales(
                Response(), backOffice=True, identity=IDENTITY
            )
        self.assertEqual(result[0]["state"], "cancelled")
        sql, values = database.statements[0]
        self.assertIn("f.state IN ('ended', 'cancelled')", sql)
        self.assertIn("f.moved_at IS NOT NULL OR f.ended_at <", sql)
        self.assertEqual(values, ("s1", 30))


if __name__ == "__main__":
    unittest.main()
