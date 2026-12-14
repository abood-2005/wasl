"""An event's orders on the admin Events page (backend/admin_events.py)."""

import unittest
from contextlib import contextmanager
from datetime import datetime, timezone
from unittest import mock

from fastapi import HTTPException

from backend import admin_events

AT = datetime(2026, 12, 24, 15, 0, tzinfo=timezone.utc)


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


class EventOrdersTests(unittest.TestCase):
    def test_orders_with_their_event_products(self):
        rows = [
            ("s1", "Sunny", "ORD-7", AT, "New", "Red dress", "M", "red", 1, 30000),
            ("s1", "Sunny", "ORD-7", AT, "New", "Scarf", None, None, 2, 5000),
            ("s2", "Rose", "ORD-3", AT, "Cancelled", "Bag", None, "black", 1, 20000),
        ]
        database = Database(one=[(1,)], many=[rows])
        with mock.patch.object(admin_events, "open_database", database.open):
            result = admin_events.list_event_orders("e1", _admin="a@b.c")
        first, cancelled = result["items"]
        self.assertEqual((first["storeName"], first["reference"]), ("Sunny", "ORD-7"))
        self.assertEqual([p["name"] for p in first["products"]], ["Red dress", "Scarf"])
        self.assertEqual(first["productsIqd"], 40000)
        self.assertEqual(cancelled["status"], "Cancelled")
        # Cancelled orders are listed but not counted.
        self.assertEqual((result["orders"], result["productsIqd"]), (1, 40000))
        self.assertFalse(result["limited"])
        sql, values = database.statements[1]
        # Only the pieces added to the cart from the event's page.
        self.assertIn("line ->> 'eventId' = ev.id", sql)
        self.assertIn("o.data ->> 'source' = 'app'", sql)
        self.assertEqual(values, ("e1", 1001))

    def test_unknown_event(self):
        database = Database(one=[None])
        with mock.patch.object(admin_events, "open_database", database.open):
            with self.assertRaises(HTTPException) as caught:
                admin_events.list_event_orders("nope", _admin="a@b.c")
        self.assertEqual(caught.exception.status_code, 404)

    def test_each_event_has_its_order_count(self):
        from datetime import date

        event = ("e1", "Eid", "العيد", date(2026, 12, 20), date(2026, 12, 26), 0, 3, 0)
        database = Database(many=[[(*event, date(2026, 12, 22))], [("e1", 5)]])
        with mock.patch.object(admin_events, "open_database", database.open):
            result = admin_events.list_events(_admin="a@b.c")
        self.assertEqual(result["items"][0]["orders"], 5)
        self.assertIn("IS DISTINCT FROM 'Cancelled'", database.statements[1][0])


class MarkEventLinesTests(unittest.TestCase):
    def test_only_approved_products_of_a_running_event(self):
        from backend import events

        lines = [
            {"productId": "p1", "size": "M", "color": None},
            {"productId": "p2", "size": None, "color": "red"},
            {"productId": "p3", "size": None, "color": None},
        ]
        asked = {("p1", "M", None): "e1", ("p2", None, "red"): "e1"}
        database = Database(many=[[("e1", "p1")]])
        with database.open() as connection:
            with connection.cursor() as cursor:
                events.mark_event_lines(cursor, "s1", lines, asked)
        self.assertEqual([line.get("eventId") for line in lines], ["e1", None, None])
        sql, values = database.statements[0]
        self.assertIn("ep.status = 'approved'", sql)
        self.assertEqual(values, ("s1", ["e1"]))

    def test_nothing_asked_reads_nothing(self):
        from backend import events

        database = Database()
        with database.open() as connection:
            with connection.cursor() as cursor:
                events.mark_event_lines(cursor, "s1", [{"productId": "p1"}], {})
        self.assertEqual(database.statements, [])


if __name__ == "__main__":
    unittest.main()
