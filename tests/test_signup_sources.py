"""Where customers come from: the source saved at sign-up (backend/customer_auth.py) and the
admin's totals (backend/admin_signups.py)."""

import unittest
from contextlib import contextmanager
from datetime import datetime, timezone
from unittest import mock

from pydantic import ValidationError

from backend import admin_signups, customer_auth

PHONE = "+9647701234567"


class Database:
    """Answers each SQL by its start: `answers` maps a prefix to fetchone/fetchall results."""

    def __init__(self, answers):
        self.answers = answers
        self.statements = []

    @contextmanager
    def open(self):
        database = self

        class Cursor:
            def execute(self, sql, values=None):
                database.statements.append((" ".join(sql.split()), values))

            def answer(self):
                sql = database.statements[-1][0]
                for prefix, result in database.answers.items():
                    if sql.startswith(prefix):
                        return result
                return None

            def fetchone(self):
                return self.answer()

            def fetchall(self):
                return self.answer() or []

        class Connection:
            @contextmanager
            def cursor(self):
                yield Cursor()

        yield Connection()

    def sql(self, prefix):
        return [s for s in self.statements if s[0].startswith(prefix)]


def verify(came_from, new=True):
    code_hash = customer_auth.code_hash(PHONE, "123456")
    database = Database(
        {
            "SELECT code_hash": (code_hash, 0, True),
            "INSERT INTO wasl_customers": ("c1",) if new else None,
            "SELECT id, name, blocked_at": ("c1", None, False),
        }
    )
    request = customer_auth.VerifyRequest(phone=PHONE, code="123456", cameFrom=came_from)
    with (
        mock.patch.object(customer_auth, "open_database", database.open),
        mock.patch.object(customer_auth, "log_event"),
    ):
        customer_auth.verify_code(request)
    return database


class SignUpTests(unittest.TestCase):
    def test_a_store_link_is_kept_for_a_new_customer(self):
        database = verify({"kind": "storeLink", "storeId": "s1"})
        ((sql, values),) = database.sql("UPDATE wasl_customers SET signup_source")
        self.assertIn("signup_source = 'store_link'", sql)
        self.assertIn("(SELECT id FROM wasl_stores WHERE id = %s)", sql)
        self.assertEqual(values, ("s1", PHONE))

    def test_an_announcement(self):
        database = verify({"kind": "announcement", "announcementId": 7})
        ((sql, values),) = database.sql("UPDATE wasl_customers SET signup_source")
        self.assertIn("signup_source = 'announcement'", sql)
        self.assertEqual(values, (7, PHONE))

    def test_nothing_for_a_customer_signing_in_again(self):
        database = verify({"kind": "storeLink", "storeId": "s1"}, new=False)
        self.assertEqual(database.sql("UPDATE wasl_customers SET signup_source"), [])

    def test_nothing_without_a_source(self):
        database = verify(None)
        self.assertEqual(database.sql("UPDATE wasl_customers SET signup_source"), [])
        self.assertEqual(len(database.sql("INSERT INTO wasl_customer_sessions")), 1)

    def test_an_older_app_sends_no_source(self):
        request = customer_auth.VerifyRequest(phone=PHONE, code="123456")
        self.assertIsNone(request.cameFrom)

    def test_wrong_sources_are_refused(self):
        for came in (
            {"kind": "instagram"},
            {"kind": "storeLink", "storeId": "s" * 65},
            {"kind": "announcement", "announcementId": 0},
            {"kind": "storeLink", "storeId": "s1", "extra": 1},
        ):
            with self.assertRaises(ValidationError, msg=came):
                customer_auth.VerifyRequest(phone=PHONE, code="123456", cameFrom=came)


class ReportTests(unittest.TestCase):
    def test_the_totals(self):
        sent = datetime(2026, 12, 10, 9, 0, tzinfo=timezone.utc)
        database = Database(
            {
                "WITH s AS ( SELECT c.id, CASE": None,
            }
        )
        results = [
            [("invite", 2), ("store_link", 3), ("none", 5)],
            [("s1", "Sunny", 2), (None, None, 1)],
            [(4, "Winter sale", sent, 1)],
        ]

        @contextmanager
        def open_database():
            class Cursor:
                def execute(self, sql, values=None):
                    database.statements.append((" ".join(sql.split()), values))

                def fetchall(self):
                    return results.pop(0)

                def fetchone(self):
                    # The first-order reminders: sent, and used on an order.
                    return (8, 2)

            class Connection:
                @contextmanager
                def cursor(self):
                    yield Cursor()

            yield Connection()

        with mock.patch.object(admin_signups, "open_database", open_database):
            result = admin_signups.signup_sources(days=30, _admin="admin")
        self.assertEqual(result["signUps"], 10)
        self.assertEqual(
            result["sources"],
            {"invite": 2, "store_link": 3, "announcement": 0, "none": 5},
        )
        self.assertEqual(result["stores"][0], {"storeId": "s1", "storeName": "Sunny", "signUps": 2})
        self.assertEqual(result["stores"][1]["storeName"], "")
        self.assertEqual(result["announcements"][0]["title"], "Winter sale")
        self.assertEqual(database.statements[0][1], {"days": 30})
        self.assertEqual(result["firstOrderReminders"], {"sent": 8, "ordered": 2})
        nudges = database.statements[-1][0]
        self.assertIn("WHERE k.first_order_only", nudges)
        self.assertIn("o.coupon_id = k.id", nudges)

    def test_invite_comes_first(self):
        sql = " ".join(admin_signups.SIGNUPS.split())
        self.assertLess(sql.index("THEN 'invite'"), sql.index("coalesce(c.signup_source, 'none')"))
        self.assertIn("k.invite_of IS NOT NULL", sql)


if __name__ == "__main__":
    unittest.main()
