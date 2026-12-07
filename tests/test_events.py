"""Events (backend/admin_events.py, store_events.py, customer_events.py): the checks, and that
the app's list and banners use them."""

import unittest
from contextlib import contextmanager
from datetime import date
from unittest import mock

from pydantic import ValidationError

from backend import customer_products, store_events
from backend.admin_banners import BannerRequest, banner_json
from backend.admin_events import EventRequest, event_json
from backend.customer_banners import link_url


class EventRequestTests(unittest.TestCase):
    def test_the_last_day_cant_be_before_the_first(self):
        EventRequest(
            nameEn="Christmas", nameAr="الكريسمس", startsOn="2026-12-20", endsOn="2026-12-20"
        )
        with self.assertRaises(ValidationError):
            EventRequest(
                nameEn="Christmas", nameAr="الكريسمس", startsOn="2026-12-20", endsOn="2026-12-19"
            )

    def test_state(self):
        today = date(2026, 12, 20)
        row = ("e1", "Christmas", "الكريسمس", date(2026, 12, 21), date(2026, 12, 26), 2, 1, 0)
        self.assertEqual(event_json((*row, today))["state"], "upcoming")
        self.assertEqual(event_json((*row, date(2026, 12, 23)))["state"], "running")
        self.assertEqual(event_json((*row, date(2026, 12, 27)))["state"], "ended")


class BannerToEventTests(unittest.TestCase):
    def test_a_banner_can_open_an_event(self):
        banner = BannerRequest(
            titleEn="Christmas", titleAr="الكريسمس", linkKind="event", linkTarget="e1"
        )
        self.assertEqual(banner.linkTarget, "e1")
        self.assertEqual(link_url("event", "e1"), "/event/e1")

    def test_an_event_banner_ends_with_its_event(self):
        banner = BannerRequest(
            titleEn="Christmas",
            titleAr="الكريسمس",
            linkKind="event",
            linkTarget="e1",
            lastDay="2026-12-01",
        )
        self.assertIsNone(banner.lastDay)
        today = date(2026, 12, 20)
        row = ("b1", "Christmas", "الكريسمس", "event", "e1", None, True, "v1", None, False)
        shown = banner_json((*row, "Christmas", date(2026, 12, 18), date(2026, 12, 26), today))
        self.assertEqual(shown["lastDay"], "2026-12-26")
        self.assertTrue(shown["lastDayFromEvent"])


class EventListTests(unittest.TestCase):
    def test_the_list_keeps_only_the_events_approved_products(self):
        statements = []

        @contextmanager
        def database():
            class Cursor:
                def execute(self, sql, values=None):
                    statements.append((sql, values))

                def fetchall(self):
                    return []

            class Connection:
                @contextmanager
                def cursor(self):
                    yield Cursor()

            yield Connection()

        with mock.patch.object(customer_products, "open_database", database):
            page = customer_products.list_products(sort="newest", eventId="e1", customer=None)
        self.assertEqual(page, {"items": [], "nextPage": None})
        sql, values = statements[0]
        self.assertIn("wasl_event_products", sql)
        self.assertIn("ep.status = 'approved'", sql)
        self.assertIn("e1", values)


class SendManyTests(unittest.TestCase):
    def test_the_choice_has_limits(self):
        store_events.SendRequest(productIds=["p1"])
        with self.assertRaises(ValidationError):
            store_events.SendRequest(productIds=[])
        with self.assertRaises(ValidationError):
            store_events.SendRequest(productIds=["p"] * (store_events.MAX_AT_ONCE + 1))

    def test_only_the_stores_own_products_are_sent_once_each(self):
        statements = []
        results = iter([("Christmas",), [("p1",)], [("p1", "waiting"), ("p2", "refused")]])

        @contextmanager
        def database():
            class Cursor:
                def execute(self, sql, values=None):
                    statements.append((sql, values))
                    self.result = next(results)

                def fetchone(self):
                    return self.result

                def fetchall(self):
                    return self.result

            class Connection:
                @contextmanager
                def cursor(self):
                    yield Cursor()

            yield Connection()

        identity = {"store_id": "s1", "email": "a@b.c", "role": "owner"}
        with (
            mock.patch.object(store_events, "open_database", database),
            mock.patch.object(store_events, "record_store_activity") as record,
        ):
            result = store_events.ask_to_add_many(
                "e1", store_events.SendRequest(productIds=["p1", "p2", "p1"]), identity=identity
            )
        self.assertEqual(result, {"sent": 1, "products": {"p1": "waiting", "p2": "refused"}})
        sql, values = statements[1]
        self.assertIn("p.store_id = %s", sql)
        self.assertIn("p.deleted_at IS NULL", sql)
        self.assertEqual(values, ("e1", "s1", ["p1", "p2"]))
        self.assertIn("1 product sent", record.call_args.args[3])


if __name__ == "__main__":
    unittest.main()
