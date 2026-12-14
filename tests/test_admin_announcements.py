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
        with mock.patch.object(announcements.push, "send") as send:
            for task in tasks.tasks:
                task.func(*task.args)
        messages = send.call_args.args[0]
        self.assertEqual(messages[0]["title"], "Eid offers")
        # Braces in the text are sent as typed.
        self.assertEqual(messages[0]["body"], "Up to 30% off {this week}.")
        self.assertEqual(messages[1]["title"], "عروض العيد")
        self.assertEqual(messages[1]["data"], {"url": "/"})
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


if __name__ == "__main__":
    unittest.main()
