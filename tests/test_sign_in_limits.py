"""Guessing passwords (backend/login_limits.py): an IPv6 /64 counts as one address, the
account's own addresses can't be locked out by someone else, wrong passwords at sign-in leave
open sessions alone, and codes typed in Arabic digits work."""

import unittest
from contextlib import contextmanager
from unittest import mock

from fastapi import HTTPException

from backend import auth, login_limits, totp
from backend.security import hash_password

HOME = "2001:db8:1:2::5"
HOME_LATER = "2001:db8:1:2:ffff::9"
ELSEWHERE = "2001:db8:9:9::1"
PASSWORD = "the admin password"
SAVED = hash_password(PASSWORD)


class Cursor:
    """Answers fetchall() with the addresses signed in from, fetchone() with the counts."""

    def __init__(self, counts=(0, None, 0, None, 0, None), rows=()):
        self.counts = counts
        self.rows = list(rows)
        self.statements = []

    def execute(self, sql, values=None):
        self.statements.append((" ".join(sql.split()), values))

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return self.counts

    def ran(self, text):
        return [values for sql, values in self.statements if text in sql]


class LimitTests(unittest.TestCase):
    def refused(self, kind, ip, counts):
        cursor = Cursor(counts, rows=[(HOME, "s1" if kind == "store" else None)])
        try:
            login_limits.refuse_if_limited(cursor, kind, "a@shop.iq", ip)
        except HTTPException as error:
            self.assertEqual(error.status_code, 429)
            return True
        return False

    def test_wrong_tries_elsewhere_dont_stop_the_accounts_own_address(self):
        many_for_the_email = (500, 60, 0, None, 0, None)
        self.assertTrue(self.refused("admin", ELSEWHERE, many_for_the_email))
        self.assertFalse(self.refused("admin", HOME, many_for_the_email))
        # The same connection with another address of its /64.
        self.assertFalse(self.refused("admin", HOME_LATER, many_for_the_email))

    def test_the_own_address_has_a_limit_too(self):
        for kind in ("admin", "store"):
            self.assertTrue(self.refused(kind, HOME, (6, 60, 6, 60, 6, 60)))
            self.assertFalse(self.refused(kind, HOME, (5, 60, 5, 60, 5, 60)))

    def test_an_address_limit_stops_everyone(self):
        for ip in (HOME, ELSEWHERE):
            self.assertTrue(self.refused("store", ip, (0, None, 20, 60, 0, None)))

    def test_ipv6_is_counted_and_saved_by_its_64(self):
        cursor = Cursor()
        login_limits.refuse_if_limited(cursor, "store", "a@shop.iq", HOME)
        login_limits.record_failure(cursor, "store", "a@shop.iq", HOME_LATER)
        (asked,) = cursor.ran("FROM wasl_login_failures WHERE kind")
        self.assertEqual(asked["ip"], "2001:db8:1:2::/64")
        (saved,) = cursor.ran("INSERT INTO wasl_login_failures")
        self.assertEqual(saved, ("store", "a@shop.iq", "2001:db8:1:2::/64"))


class BlockTests(unittest.TestCase):
    def block(self, count, store=None, blocked=(("s1", "A@shop.iq"),)):
        cursor = Cursor((count,), rows=blocked)
        with mock.patch("backend.admin_activity.record_activity"):
            return login_limits.block_if_too_many(cursor, "a@shop.iq", store), cursor

    def test_at_sign_in_open_sessions_stay(self):
        answer, cursor = self.block(6)
        self.assertTrue(answer)
        self.assertTrue(cursor.ran("SET blocked = true"))
        self.assertEqual(cursor.ran("DELETE FROM wasl_sessions"), [])

    def test_on_a_signed_in_page_they_end_even_when_already_blocked(self):
        answer, cursor = self.block(6, "s1", blocked=())
        self.assertTrue(answer)
        self.assertEqual(cursor.ran("DELETE FROM wasl_sessions"), [("s1", "a@shop.iq")])
        self.assertEqual(cursor.ran("SELECT count(*)"), [(["store_page"], "a@shop.iq")])

    def test_fewer_do_nothing(self):
        answer, cursor = self.block(5, "s1")
        self.assertFalse(answer)
        self.assertEqual(len(cursor.statements), 1)


class AdminPasswordTests(unittest.TestCase):
    def change(self, current):
        cursor = Cursor((SAVED,))
        self.saved = False

        @contextmanager
        def database():
            connection = mock.Mock()
            connection.cursor = lambda: contextmanager(lambda: (yield cursor))()
            yield connection
            self.saved = True

        with (
            mock.patch.object(auth, "open_database", database),
            mock.patch.object(auth, "leaked", return_value=False),
            mock.patch.object(auth, "client_ip", return_value="203.0.113.7"),
            mock.patch.object(auth, "refuse_if_limited") as limited,
            mock.patch("backend.admin_activity.record_mooda_activity"),
        ):
            try:
                auth.change_admin_password(
                    auth.ChangeAdminPasswordRequest(
                        current_password=current, new_password="another long password"
                    ),
                    mock.Mock(),
                    "boss@mooda.company",
                )
                status = 204
            except HTTPException as error:
                status = error.status_code
        limited.assert_called_once()
        return status, cursor

    def test_a_wrong_one_is_counted_and_changes_nothing(self):
        status, cursor = self.change("a guess")
        self.assertEqual(status, 403)
        self.assertTrue(self.saved)
        self.assertEqual(
            cursor.ran("INSERT INTO wasl_login_failures"),
            [("admin", "boss@mooda.company", "203.0.113.7")],
        )
        self.assertEqual(cursor.ran("UPDATE wasl_platform_admins"), [])

    def test_the_right_one_changes_it_and_ends_every_session(self):
        status, cursor = self.change(PASSWORD)
        self.assertEqual(status, 204)
        self.assertEqual(len(cursor.ran("UPDATE wasl_platform_admins")), 1)
        self.assertEqual(cursor.ran("DELETE FROM wasl_sessions"), [("boss@mooda.company",)])
        self.assertEqual(cursor.ran("INSERT INTO wasl_login_failures"), [])


class ArabicCodeTests(unittest.TestCase):
    def test_a_two_step_code_in_arabic_digits(self):
        secret = totp.new_secret()
        with mock.patch.object(totp.time, "time", return_value=1_800_000_000):
            step = 1_800_000_000 // totp.STEP_SECONDS
            code = totp.code_at(secret, step)
            arabic = code.translate({ord("0") + n: ord("٠") + n for n in range(10)})
            persian = code.translate({ord("0") + n: ord("۰") + n for n in range(10)})
            for typed in (code, arabic, persian, f"{arabic[:3]} {arabic[3:]}"):
                self.assertEqual(totp.matching_step(secret, typed, None), step)
            # Not digits a code can have: refused, not an error.
            for typed in ("²²²²²²", "١٢٣", "abcdef", "", None):
                self.assertIsNone(totp.matching_step(secret, typed, None))


if __name__ == "__main__":
    unittest.main()
