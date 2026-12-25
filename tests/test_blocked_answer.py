"""A store account blocked after wrong passwords gives the same answer to any password, the
right one too, and as an unknown email: someone guessing never learns they found it."""

import os
import unittest
from contextlib import contextmanager
from unittest import mock

from fastapi.testclient import TestClient

from backend import auth
from backend.login_limits import WRONG_SIGN_IN
from backend.main import app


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
        self.blocked = False
        self.newly_blocked = False
        patches = [
            mock.patch.object(auth, "open_database", no_accounts_open),
            mock.patch.object(auth, "refuse_if_limited", return_value=set()),
            mock.patch.object(auth, "record_failure"),
            mock.patch.object(auth, "end_expired_blocks"),
            mock.patch.object(auth, "verify_password", side_effect=self.checked),
            mock.patch.object(auth, "note_sign_in", return_value=[]),
            mock.patch.object(auth, "note_account_blocked", return_value=[]),
            mock.patch.object(auth, "send_alerts"),
            mock.patch.object(auth, "is_blocked", side_effect=lambda *_: self.blocked),
            mock.patch.object(auth, "block_if_too_many", side_effect=lambda *_: self.newly_blocked),
            mock.patch.dict(os.environ, {"ORIGIN_SECRET": ""}),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.client = TestClient(app)

    def checked(self, _password, saved):
        # Only the stand-in hash: a blocked account's own is never checked.
        self.assertEqual(saved, auth._unused_password_hash)
        return True

    def sign_in(self, password):
        return self.client.post(
            "/api/auth/store/login", json={"email": "seller@example.com", "password": password}
        )

    def outcome(self):
        return auth.note_sign_in.call_args.args[5]

    def test_the_answer_is_always_the_same(self):
        for blocked, newly_blocked, noted in (
            (False, False, "wrong_password"),
            (False, True, "wrong_password"),
            (True, False, "blocked"),
        ):
            with self.subTest(blocked=blocked, newly_blocked=newly_blocked):
                self.blocked, self.newly_blocked = blocked, newly_blocked
                auth.record_failure.reset_mock()
                answer = self.sign_in("any password")
                self.assertEqual(answer.status_code, 401)
                self.assertEqual(answer.json(), {"detail": WRONG_SIGN_IN})
                # Counted each time too, so the address limit doesn't tell them apart.
                auth.record_failure.assert_called_once()
                self.assertEqual(self.outcome(), noted)

    def test_the_accounts_own_address_never_blocks_it(self):
        auth.refuse_if_limited.return_value = {"s1"}
        self.assertEqual(self.sign_in("any password").status_code, 401)
        auth.block_if_too_many.assert_not_called()


if __name__ == "__main__":
    unittest.main()
