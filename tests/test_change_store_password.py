"""A store user changes their own password: it signs them out everywhere, is noted in the
activity log, and wrong current passwords are counted and block the account too."""

import unittest
from contextlib import contextmanager
from unittest import mock

from fastapi import HTTPException

from backend import auth
from backend.login_limits import BLOCKED_MESSAGE
from backend.new_password import EASY, LEAKED
from backend.security import hash_password, verify_password

OLD = "the old password"
NEW = "a brand new password"
IDENTITY = {"store_id": "s1", "email": "Seller@Shop.iq", "role": "Seller"}


class ChangeStorePasswordTests(unittest.TestCase):
    def setUp(self):
        self.statements = []
        self.committed = False
        test = self

        @contextmanager
        def open_database():
            cursor = mock.MagicMock()
            cursor.__enter__.return_value = cursor
            cursor.fetchone.return_value = (hash_password(OLD), "Sunny Shop")
            cursor.execute.side_effect = lambda sql, values=None: test.statements.append(
                (" ".join(sql.split()), values)
            )
            connection = mock.Mock()
            connection.cursor.return_value = cursor
            yield connection
            test.committed = True

        for target, name, value in (
            (auth, "open_database", open_database),
            (auth, "leaked", mock.Mock(return_value=False)),
            (auth, "client_ip", mock.Mock(return_value="1.2.3.4")),
            (auth, "refuse_if_limited", mock.Mock()),
            (auth, "record_failure", mock.Mock()),
            (auth, "block_if_too_many", mock.Mock(return_value=False)),
        ):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        noted = mock.patch("backend.store_helpers.record_store_activity")
        self.noted = noted.start()
        self.addCleanup(noted.stop)

    def change(self, current, new=NEW):
        auth.change_store_password(
            auth.ChangeStorePasswordRequest(current_password=current, new_password=new),
            mock.Mock(),
            dict(IDENTITY),
        )

    def refused(self, *passwords):
        with self.assertRaises(HTTPException) as refusal:
            self.change(*passwords)
        return refusal.exception

    def changes(self):
        return [sql for sql, _ in self.statements if not sql.startswith("SELECT")]

    def test_the_right_password_changes_it_and_ends_every_session(self):
        self.change(OLD)
        update, ended = self.statements[1:]
        self.assertTrue(verify_password(NEW, update[1][0]))
        self.assertEqual(update[1][1:], ("s1", "Seller@Shop.iq"))
        self.assertTrue(ended[0].startswith("DELETE FROM wasl_sessions"))
        self.assertEqual(self.noted.call_args.args[2], "Password changed")
        self.assertNotIn(NEW, str(self.noted.call_args))
        auth.record_failure.assert_not_called()

    def test_a_wrong_password_is_counted_and_saved(self):
        error = self.refused("not the password")
        self.assertEqual((error.status_code, error.detail), (403, "Current password is incorrect."))
        self.assertEqual(
            auth.record_failure.call_args.args[1:], ("store_page", "seller@shop.iq", "1.2.3.4")
        )
        self.assertEqual(auth.block_if_too_many.call_args.args[1:], ("seller@shop.iq", "s1"))
        self.assertTrue(self.committed)
        self.assertEqual(self.changes(), [])
        self.noted.assert_not_called()

    def test_the_last_wrong_password_says_the_account_is_blocked(self):
        auth.block_if_too_many.return_value = True
        error = self.refused("not the password")
        self.assertEqual((error.status_code, error.detail), (403, BLOCKED_MESSAGE))
        self.assertTrue(self.committed)

    def test_too_many_tries_from_one_address_wait(self):
        auth.refuse_if_limited.side_effect = HTTPException(status_code=429, detail="Wait")
        self.assertEqual(self.refused(OLD).status_code, 429)
        self.assertEqual(self.statements, [])

    def test_a_leaked_or_easy_password_is_refused(self):
        self.assertEqual(self.refused(OLD, "sunnyshop-2026").detail, EASY)
        self.assertEqual(self.changes(), [])
        auth.leaked.return_value = True
        self.statements.clear()
        self.assertEqual(self.refused(OLD).detail, LEAKED)
        # Asked before the database is opened.
        self.assertEqual(self.statements, [])

    def test_the_same_password_again_is_refused(self):
        self.assertEqual(self.refused(OLD, OLD).status_code, 400)
        self.assertEqual(self.changes(), [])


if __name__ == "__main__":
    unittest.main()
