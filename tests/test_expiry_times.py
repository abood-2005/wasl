"""Sign-in codes and temporary passwords last 30 minutes; expired codes are deleted."""

import unittest
from unittest import mock

from backend import customer_auth, store_helpers


class ExpiryTimeTests(unittest.TestCase):
    def test_sign_in_codes_last_30_minutes(self):
        self.assertEqual(customer_auth.CODE_MINUTES, 30)

    def test_temporary_passwords_last_30_minutes(self):
        self.assertEqual(store_helpers.TEMPORARY_PASSWORD_MINUTES, 30)


class ForgetOldCodesTests(unittest.TestCase):
    def test_old_requests_and_expired_codes_are_deleted(self):
        cursor = mock.Mock()
        customer_auth.forget_old_codes(cursor)
        statements = [call.args[0] for call in cursor.execute.call_args_list]
        self.assertIn(
            "DELETE FROM wasl_customer_code_requests WHERE at < now() - interval '1 day'",
            statements,
        )
        self.assertIn("DELETE FROM wasl_customer_codes WHERE expires_at < now()", statements)


if __name__ == "__main__":
    unittest.main()
