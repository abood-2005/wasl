"""A store account blocked after wrong passwords is only shown as blocked to someone who
gives its right password: to anyone else the answer is the same as for an unknown email."""

import os
import unittest
from contextlib import contextmanager
from unittest import mock

from fastapi.testclient import TestClient

from backend import auth
from backend.login_limits import BLOCKED_MESSAGE
from backend.main import app
from backend.security import hash_password

PASSWORD = "the-right-password-123"
SAVED = hash_password(PASSWORD)


@contextmanager
def no_accounts_open():
    """A database where the email has no account that can sign in (none, or only blocked)."""
    cursor = mock.Mock()
    cursor.fetchall.return_value = []

    @contextmanager
    def cursor_of():
        yield cursor

    connection = mock.Mock()
    connection.cursor = cursor_of
    yield connection


class BlockedAnswerTests(unittest.TestCase):
    def setUp(self):
        self.blocked_hashes = []
        self.newly_blocked = False
        patches = [
            mock.patch.object(auth, "open_database", no_accounts_open),
            mock.patch.object(auth, "refuse_if_limited"),
            mock.patch.object(auth, "record_failure"),
            mock.patch.object(auth, "note_sign_in", return_value=[]),
            mock.patch.object(auth, "note_account_blocked", return_value=[]),
            mock.patch.object(auth, "send_alerts"),
            mock.patch.object(
                auth, "blocked_password_hashes", side_effect=lambda *_: self.blocked_hashes
            ),
            mock.patch.object(auth, "block_if_too_many", side_effect=lambda *_: self.newly_blocked),
            mock.patch.dict(os.environ, {"ORIGIN_SECRET": ""}),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.client = TestClient(app)

    def sign_in(self, password):
        return self.client.post(
            "/api/auth/store/login", json={"email": "seller@example.com", "password": password}
        )

    def test_an_unknown_email(self):
        answer = self.sign_in("anything-at-all")
        self.assertEqual(answer.status_code, 401)
        self.assertEqual(answer.json(), {"detail": "Invalid email or password"})

    def test_a_blocked_account_with_a_wrong_password_looks_unknown(self):
        self.blocked_hashes = [SAVED]
        answer = self.sign_in("a-guess")
        self.assertEqual(answer.status_code, 401)
        self.assertEqual(answer.json(), {"detail": "Invalid email or password"})

    def test_a_blocked_account_with_its_password_is_told_why(self):
        self.blocked_hashes = [SAVED]
        answer = self.sign_in(PASSWORD)
        self.assertEqual(answer.status_code, 403)
        self.assertEqual(answer.json(), {"detail": BLOCKED_MESSAGE})

    def test_the_wrong_password_that_blocks_looks_like_any_other(self):
        self.newly_blocked = True
        answer = self.sign_in("a-sixth-guess")
        self.assertEqual(answer.status_code, 401)
        self.assertEqual(answer.json(), {"detail": "Invalid email or password"})


if __name__ == "__main__":
    unittest.main()
