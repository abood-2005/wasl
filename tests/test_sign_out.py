"""Signing out of the seller and admin sites ends the session on the server too."""

import hashlib
import os
import unittest
from contextlib import contextmanager
from unittest import mock

from fastapi.testclient import TestClient

from backend import auth
from backend.main import app


class PretendSessions:
    """Records the SQL run; `rowcount` is how many sessions a DELETE found."""

    def __init__(self, rowcount=1):
        self.statements = []
        self.rowcount = rowcount

    @contextmanager
    def open(self):
        sessions = self

        class Cursor:
            rowcount = sessions.rowcount

            def execute(self, sql, values=None):
                sessions.statements.append((sql, values))

        @contextmanager
        def cursor():
            yield Cursor()

        connection = mock.Mock()
        connection.cursor = cursor
        yield connection


class SignOutTests(unittest.TestCase):
    def setUp(self):
        self.sessions = PretendSessions()
        patches = [
            mock.patch.object(auth, "open_database", self.sessions.open),
            mock.patch.dict(os.environ, {"ORIGIN_SECRET": ""}),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.client = TestClient(app)

    def sign_out(self, site, token=None):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        return self.client.post(f"/api/auth/{site}/logout", headers=headers)

    def test_the_store_session_is_deleted(self):
        answer = self.sign_out("store", "seller-token")
        self.assertEqual(answer.status_code, 204)
        sql, values = self.sessions.statements[-1]
        self.assertIn("DELETE FROM wasl_sessions", sql)
        self.assertEqual(values, (hashlib.sha256(b"seller-token").hexdigest(), "store"))

    def test_the_admin_session_is_deleted(self):
        answer = self.sign_out("admin", "admin-token")
        self.assertEqual(answer.status_code, 204)
        self.assertEqual(
            self.sessions.statements[-1][1], (hashlib.sha256(b"admin-token").hexdigest(), "admin")
        )

    def test_no_token_nothing_to_do(self):
        self.assertEqual(self.sign_out("store").status_code, 204)
        self.assertEqual(self.sessions.statements, [])

    def test_an_unknown_or_ended_token_is_fine(self):
        self.sessions.rowcount = 0
        self.assertEqual(self.sign_out("store", "old-token").status_code, 204)


if __name__ == "__main__":
    unittest.main()
