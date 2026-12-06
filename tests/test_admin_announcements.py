"""Announcements to every phone with the app (backend/admin_announcements.py)."""

import unittest
from contextlib import contextmanager
from datetime import datetime, timedelta
from unittest import mock
from zoneinfo import ZoneInfo

from fastapi import BackgroundTasks, HTTPException

from backend import admin_announcements as announcements

BAGHDAD = ZoneInfo("Asia/Baghdad")
NOON = datetime(2026, 12, 7, 12, 0, tzinfo=BAGHDAD)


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


class RulesTests(unittest.TestCase):
    def test_nothing_sent_lately_can_send_by_day(self):
        self.assertEqual(
            announcements.rules(NOON, []), {"canSend": True, "nextAt": None, "reasons": []}
        )

    def test_one_a_day(self):
        status = announcements.rules(NOON, [NOON - timedelta(hours=1)])
        self.assertFalse(status["canSend"])
        self.assertEqual(status["nextAt"], (NOON + timedelta(hours=23)).isoformat())

    def test_three_a_week(self):
        recent = [NOON - timedelta(days=days) for days in (2, 3, 4)]
        status = announcements.rules(NOON, recent)
        self.assertFalse(status["canSend"])
        # The oldest of the three leaves the week 3 days from now.
        self.assertEqual(status["nextAt"], (NOON + timedelta(days=3)).isoformat())
        self.assertEqual(status["reasons"], ["At most 3 in 7 days."])

    def at(self, day, hour, minute=0):
        return datetime(2026, 12, day, hour, minute, tzinfo=BAGHDAD)

    def test_hours_past_midnight(self):
        # 10:00 until 02:00 at night.
        for hour in (10, 15, 23, 0, 1):
            self.assertTrue(announcements.rules(self.at(7, hour, 30), [])["canSend"], hour)
        for hour in (2, 5, 9):
            status = announcements.rules(self.at(7, hour, 30), [])
            self.assertFalse(status["canSend"], hour)
            self.assertEqual(status["nextAt"], self.at(7, 10).isoformat())
            self.assertEqual(status["reasons"], ["Only between 10:00 and 02:00 Baghdad time."])

    def test_hours_within_one_day(self):
        with (
            mock.patch.object(announcements, "FIRST_HOUR", 10),
            mock.patch.object(announcements, "LAST_HOUR", 22),
        ):
            self.assertTrue(announcements.rules(self.at(7, 21, 59), [])["canSend"])
            late = announcements.rules(self.at(7, 23, 30), [])
            self.assertEqual(late["nextAt"], self.at(8, 10).isoformat())
            early = announcements.rules(self.at(7, 6), [])
            self.assertEqual(early["nextAt"], self.at(7, 10).isoformat())

    def test_a_wait_that_ends_in_closed_hours_moves_to_the_morning(self):
        last = self.at(6, 4)
        status = announcements.rules(NOON, [last])
        self.assertTrue(status["canSend"])
        status = announcements.rules(self.at(7, 3), [self.at(6, 3, 30)])
        self.assertEqual(status["nextAt"], self.at(7, 10).isoformat())


class SendTests(unittest.TestCase):
    def test_must_be_confirmed(self):
        with self.assertRaises(ValueError):
            request(confirm=False)

    def test_refused_while_the_rules_say_wait(self):
        database = PretendDatabase(one=[(NOON, [NOON - timedelta(hours=1)])])
        with mock.patch.object(announcements, "open_database", database.open):
            with self.assertRaises(HTTPException) as caught:
                announcements.send_now(request(), BackgroundTasks(), admin="a@b.c")
        self.assertEqual(caught.exception.status_code, 429)
        self.assertIn("LOCK TABLE wasl_announcements", database.statements[0][0])

    def test_sends_each_phone_its_language(self):
        devices = [("ExponentPushToken[a]", "en"), ("ExponentPushToken[b]", "ar")]
        database = PretendDatabase(one=[(NOON, []), (7,)], rows=[devices])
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


if __name__ == "__main__":
    unittest.main()
