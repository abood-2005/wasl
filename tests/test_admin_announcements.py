"""Announcements to every phone with the app (backend/admin_announcements.py)."""

import unittest
from contextlib import contextmanager
from unittest import mock

from fastapi import BackgroundTasks, HTTPException

from backend import admin_announcements as announcements


class PretendDatabase:
    """Answers fetchone() from `one` in turn and fetchall() from `rows` in turn."""

    def __init__(self, one=(), rows=()):
        self.one = list(one)
        self.rows = list(rows)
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
                return database.rows.pop(0)

        class Connection:
            @contextmanager
            def cursor(self):
                yield Cursor()

        yield Connection()


def request(**changes):
    values = {
        "titleEn": "Eid offers",
        "bodyEn": "Up to 30% off {this week}.",
        "titleAr": "عروض العيد",
        "bodyAr": "خصومات هذا الأسبوع.",
        "confirm": True,
        **changes,
    }
    return announcements.SendRequest(**values)


class SendTests(unittest.TestCase):
    def test_must_be_confirmed(self):
        with self.assertRaises(ValueError):
            request(confirm=False)

    def test_no_phones_nothing_to_send(self):
        database = PretendDatabase(rows=[[]])
        with mock.patch.object(announcements, "open_database", database.open):
            with self.assertRaises(HTTPException) as caught:
                announcements.send_now(request(), BackgroundTasks(), admin="a@b.c")
        self.assertEqual(caught.exception.status_code, 409)

    def test_no_limit_on_how_often(self):
        devices = [("ExponentPushToken[a]", "en")]
        for number in (1, 2, 3, 4):
            database = PretendDatabase(one=[(number,)], rows=[devices])
            with (
                mock.patch.object(announcements, "open_database", database.open),
                mock.patch.object(announcements, "log_event"),
            ):
                result = announcements.send_now(request(), BackgroundTasks(), admin="a@b.c")
            self.assertEqual(result, {"id": number, "phones": 1})

    def test_sends_each_phone_its_language(self):
        devices = [("ExponentPushToken[a]", "en"), ("ExponentPushToken[b]", "ar")]
        database = PretendDatabase(one=[(7,)], rows=[devices])
        tasks = BackgroundTasks()
        with (
            mock.patch.object(announcements, "open_database", database.open),
            mock.patch.object(announcements, "log_event"),
        ):
            result = announcements.send_now(request(), tasks, admin="a@b.c")
        self.assertEqual(result, {"id": 7, "phones": 2})
        saved = PretendDatabase()
        with (
            mock.patch.object(announcements.push, "send", return_value=2) as send,
            mock.patch.object(announcements, "open_database", saved.open),
        ):
            for task in tasks.tasks:
                task.func(*task.args)
        messages = send.call_args.args[0]
        # How many phones Expo took it for: the results' "Reached".
        self.assertEqual(
            saved.statements, [("UPDATE wasl_announcements SET reached = %s WHERE id = %s", (2, 7))]
        )
        self.assertEqual(messages[0]["title"], "Eid offers")
        # Braces in the text are sent as typed.
        self.assertEqual(messages[0]["body"], "Up to 30% off {this week}.")
        self.assertEqual(messages[1]["title"], "عروض العيد")
        self.assertEqual(messages[1]["data"], {"url": "/", "announcementId": 7})
        self.assertEqual(messages[1]["priority"], "normal")

    def test_a_store_page(self):
        database = PretendDatabase(one=[("Rose",)])
        with mock.patch.object(announcements, "open_database", database.open):
            with database.open() as connection:
                with connection.cursor() as cursor:
                    self.assertEqual(
                        announcements.target(cursor, "s1"), ("/store/s1", "Rose's store page")
                    )

    def test_an_event_or_the_flash_sale_page(self):
        database = PretendDatabase(one=[("Eid",)])
        with mock.patch.object(announcements, "open_database", database.open):
            with database.open() as connection:
                with connection.cursor() as cursor:
                    self.assertEqual(
                        announcements.target(cursor, event_id="e1"),
                        ("/event/e1", "The Eid event page"),
                    )
                    self.assertEqual(
                        announcements.target(cursor, flash_sale=True),
                        ("/section/flash-sale", "The Flash sale page"),
                    )
        self.assertEqual(announcements.opened("/section/flash-sale", None), "Flash sale page")
        self.assertEqual(announcements.opened("/event/e1", "Eid"), "Eid event")

    def test_an_event_that_isnt_running(self):
        database = PretendDatabase(one=[None])
        with mock.patch.object(announcements, "open_database", database.open):
            with database.open() as connection:
                with connection.cursor() as cursor:
                    with self.assertRaises(announcements.HTTPException) as caught:
                        announcements.target(cursor, event_id="old")
        self.assertEqual(caught.exception.status_code, 404)

    def test_only_one_page(self):
        with self.assertRaises(ValueError):
            announcements.Announcement(
                titleEn="Eid offers",
                bodyEn="Up to 30% off",
                titleAr="عروض العيد",
                bodyAr="خصومات",
                storeId="s1",
                flashSale=True,
            )


class ResultTests(unittest.TestCase):
    def test_a_tap_counts_once_for_a_registered_phone(self):
        database = PretendDatabase()
        with mock.patch.object(announcements, "open_database", database.open):
            announcements.tapped(5, announcements.TapRequest(token="ExponentPushToken[a]"))
        sql, values = database.statements[0]
        self.assertIn("JOIN wasl_push_devices AS d ON d.token = %s", sql)
        self.assertIn("ON CONFLICT (announcement_id, token) DO NOTHING", sql)
        self.assertEqual(values, ("ExponentPushToken[a]", 5, 30))

    def test_a_tap_needs_a_push_token(self):
        with self.assertRaises(ValueError):
            announcements.TapRequest(token="not a token")

    def test_results_in_the_list(self):
        from datetime import datetime, timezone

        sent = datetime(2026, 12, 15, 18, 0, tzinfo=timezone.utc)
        row = (3, "Eid", "Offers", "عيد", "عروض", "/", None, "a@b.c", sent, 120)
        database = PretendDatabase(rows=[[(*row, 110, 14, 2, 60000)], [("en", 80), ("ar", 40)]])
        with mock.patch.object(announcements, "open_database", database.open):
            result = announcements.list_announcements(_admin="a@b.c")
        item = result["items"][0]
        self.assertEqual(
            (item["reached"], item["taps"], item["tapOrders"], item["tapSales"]),
            (110, 14, 2, 60000),
        )
        sql, _values = database.statements[0]
        self.assertIn("o.status IS DISTINCT FROM 'Cancelled'", sql)
        # Only the orders placed in the app visit the tap opened.
        self.assertIn("o.data ->> 'announcementId' = a.id::text", sql)

    def test_an_order_keeps_a_recent_announcement(self):
        database = PretendDatabase(one=[(3,), None])
        with database.open() as connection:
            with connection.cursor() as cursor:
                self.assertEqual(announcements.check_announcement(cursor, 3), 3)
                # Unknown or old: the order is placed, without it.
                self.assertIsNone(announcements.check_announcement(cursor, 99))
                self.assertIsNone(announcements.check_announcement(cursor, None))
        self.assertEqual(len(database.statements), 2)


if __name__ == "__main__":
    unittest.main()
