"""The admin event review list (backend/admin_events.py): 100 products at a time, and
"Show more" goes on after the last one shown."""

import unittest
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from unittest import mock

from fastapi import HTTPException

from backend import admin_events

START = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)


def product_row(number):
    return (
        "s1",
        f"p{number:03}",
        "Store",
        f"Dress {number}",
        22000,
        3,
        False,
        False,
        START + timedelta(minutes=number),
    )


class PretendDatabase:
    def __init__(self, rows):
        self.rows = rows
        self.statements = []

    @contextmanager
    def open(self):
        database = self

        class Cursor:
            def execute(self, sql, values=None):
                database.statements.append((" ".join(sql.split()), values))

            def fetchone(self):
                return (1,)  # the event is there

            def fetchall(self):
                return database.rows

        class Connection:
            @contextmanager
            def cursor(self):
                yield Cursor()

        yield Connection()


def listed(rows, **after):
    database = PretendDatabase(rows)
    with mock.patch.object(admin_events, "open_database", database.open):
        result = admin_events.list_event_products("e1", "waiting", _admin="admin", **after)
    return result, database.statements[1]


class EventReviewPagingTests(unittest.TestCase):
    def test_a_full_page_says_where_the_next_starts(self):
        # One more than a page comes back when there are more.
        result, (sql, values) = listed([product_row(n) for n in range(101)])
        self.assertEqual(len(result["items"]), 100)
        self.assertEqual(
            result["next"],
            {"askedAt": product_row(99)[8].isoformat(), "storeId": "s1", "productId": "p099"},
        )
        self.assertEqual(values[-1], 101)
        self.assertIn("ORDER BY ep.asked_at, ep.store_id, ep.product_id", sql)

    def test_the_last_page_has_no_next(self):
        result, (_sql, values) = listed([product_row(n) for n in range(100)])
        self.assertEqual(len(result["items"]), 100)
        self.assertIsNone(result["next"])
        self.assertEqual(values[2:6], (None, None, None, None))  # from the start

    def test_show_more_goes_on_after_the_last_one(self):
        asked = START + timedelta(minutes=99)
        _result, (sql, values) = listed(
            [product_row(100)], afterAskedAt=asked, afterStore="s1", afterProduct="p099"
        )
        self.assertIn("(ep.asked_at, ep.store_id, ep.product_id) > (%s::timestamptz, %s, %s)", sql)
        self.assertEqual(values, ("e1", "waiting", asked, asked, "s1", "p099", 101))

    def test_part_of_the_place_is_refused(self):
        with self.assertRaises(HTTPException) as caught:
            listed([], afterStore="s1")
        self.assertEqual(caught.exception.status_code, 422)

    def test_nothing_waiting(self):
        result, _statement = listed([])
        self.assertEqual(result, {"next": None, "items": []})


if __name__ == "__main__":
    unittest.main()
