"""Two-step sign-in rules: every admin must use it, only a store's Owner can stop requiring
it, and turning it off ends the account's other sessions."""

import hashlib
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials

from backend import admin_two_factor, auth, store_settings, store_two_factor

ROOT = Path(__file__).resolve().parent.parent


class FakeDatabase:
    """Answers each fetchone with the next row given, and records every statement."""

    def __init__(self, *rows):
        self.rows = list(rows)
        self.statements = []

    @contextmanager
    def open(self):
        database = self

        class Cursor:
            rowcount = 1

            def execute(self, sql, values=None):
                database.statements.append((" ".join(sql.split()), values))

            def fetchone(self):
                return database.rows.pop(0)

        @contextmanager
        def cursor():
            yield Cursor()

        connection = mock.Mock()
        connection.cursor = cursor
        yield connection


def token(value="the-token"):
    return HTTPAuthorizationCredentials(scheme="Bearer", credentials=value)


class AdminMustUseItTests(unittest.TestCase):
    def test_the_session_says_whether_setup_is_still_needed(self):
        database = FakeDatabase(("admin@mooda.company", True))
        with (
            mock.patch.object(auth, "open_database", database.open),
            mock.patch.object(auth, "touch_session"),
        ):
            session = auth.admin_session(mock.Mock(), token())
        self.assertEqual(session, ("admin@mooda.company", True))
        self.assertIn("admins.totp_secret IS NULL", database.statements[0][0])

    def test_without_it_only_the_setup_is_allowed(self):
        with self.assertRaises(HTTPException) as refused:
            auth.require_admin(("admin@mooda.company", True))
        self.assertEqual(refused.exception.status_code, 403)
        self.assertEqual(refused.exception.detail, auth.ADMIN_SETUP_NEEDED)
        self.assertEqual(
            auth.require_admin_session(("admin@mooda.company", True)), "admin@mooda.company"
        )

    def test_with_it_everything_is_allowed(self):
        self.assertEqual(auth.require_admin(("admin@mooda.company", False)), "admin@mooda.company")

    def test_me_tells_the_site_to_set_it_up(self):
        answer = auth.current_admin(("admin@mooda.company", True))
        self.assertEqual(answer["twoFactorSetupRequired"], True)
        self.assertEqual(
            auth.current_admin(("admin@mooda.company", False))["twoFactorSetupRequired"], False
        )

    def test_only_the_two_step_endpoints_skip_the_rule(self):
        for route in admin_two_factor.router.routes:
            calls = [dependency.call for dependency in route.dependant.dependencies]
            self.assertIn(auth.require_admin_session, calls, route.path)
            self.assertNotIn(auth.require_admin, calls, route.path)
        users = [
            path.name
            for path in (ROOT / "backend").glob("*.py")
            if "require_admin_session" in path.read_text(encoding="utf-8")
        ]
        self.assertEqual(sorted(users), ["admin_two_factor.py", "auth.py"])

    def test_it_cant_be_turned_off(self):
        with self.assertRaises(HTTPException) as refused:
            admin_two_factor.disable("admin@mooda.company")
        self.assertEqual(refused.exception.status_code, 409)


class OwnerOnlyTests(unittest.TestCase):
    def update(self, role, require):
        database = FakeDatabase(None)
        with (
            mock.patch.object(store_settings, "open_database", database.open),
            mock.patch.object(store_settings, "lock_active_store", return_value=("Shop", True)),
            mock.patch.object(store_settings, "record_store_activity"),
        ):
            answer = store_settings.update_store_settings(
                store_settings.UpdateStoreSettingsRequest(
                    storeName="Shop", requireTwoFactor=require
                ),
                identity={"store_id": "s1", "email": "a@shop.iq", "role": role},
            )
        return answer, database

    def test_an_admin_cant_stop_requiring_it(self):
        for role in ("Admin", "Seller", "Accountant"):
            with self.assertRaises(HTTPException) as refused:
                self.update(role, False)
            self.assertEqual(refused.exception.status_code, 403)
            self.assertEqual(refused.exception.detail, store_settings.OWNER_ONLY_OFF)

    def test_the_owner_can(self):
        answer, database = self.update("Owner", False)
        self.assertEqual(answer["requireTwoFactor"], False)
        self.assertTrue(any("UPDATE wasl_stores" in sql for sql, _ in database.statements))

    def test_others_can_still_save_while_it_stays_on(self):
        answer, _ = self.update("Admin", None)
        self.assertEqual(answer["requireTwoFactor"], True)
        answer, _ = self.update("Admin", True)
        self.assertEqual(answer["requireTwoFactor"], True)


class TurnOffEndsSessionsTests(unittest.TestCase):
    def test_the_other_sessions_end(self):
        identity = {"store_id": "s1", "email": "a@shop.iq"}
        database = FakeDatabase(("hash", "key", None, 5, "Shop", False))
        with (
            mock.patch.object(store_two_factor, "open_database", database.open),
            mock.patch.object(store_two_factor, "client_ip", return_value="1.2.3.4"),
            mock.patch.object(store_two_factor, "refuse_if_limited"),
            mock.patch.object(store_two_factor, "decrypt_secret", side_effect=lambda value: value),
            mock.patch.object(store_two_factor, "verify_password", return_value=True),
            mock.patch.object(store_two_factor, "matching_step", return_value=6),
            mock.patch.object(store_two_factor, "record_store_activity"),
        ):
            answer = store_two_factor.disable(
                store_two_factor.TurnOffRequest(current_password="pw", code="123456"),
                mock.Mock(),
                identity,
                token("mine"),
            )
        self.assertEqual(answer, {"enabled": False})
        deletes = [(sql, values) for sql, values in database.statements if "DELETE" in sql]
        self.assertEqual(len(deletes), 1)
        sql, values = deletes[0]
        self.assertIn("token_hash <> %s", sql)
        self.assertEqual(values, ("s1", "a@shop.iq", hashlib.sha256(b"mine").hexdigest()))


if __name__ == "__main__":
    unittest.main()
