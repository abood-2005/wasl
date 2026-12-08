"""Production doesn't start without ORIGIN_SECRET and the R2 settings, the app's sign-out takes the phone off the
customer's notifications, and logged errors never show the values a database error names."""

import logging
import os
import sys
import unittest
from contextlib import contextmanager
from unittest import mock

from fastapi.testclient import TestClient

from backend import customer_auth, main, observability


class ProductionSettingsTests(unittest.TestCase):
    def missing(self, environment, secret="", r2="set"):
        values = {"ORIGIN_SECRET": secret, **{name: r2 for name in main.R2_SETTINGS}}
        if environment is not None:
            values["RAILWAY_ENVIRONMENT_NAME"] = environment
        with mock.patch.dict(os.environ, values):
            if environment is None:
                os.environ.pop("RAILWAY_ENVIRONMENT_NAME", None)
            return main.missing_settings()

    def test_production_needs_the_origin_secret(self):
        self.assertEqual(self.missing("production"), ["ORIGIN_SECRET"])
        self.assertEqual(self.missing("production", "s" * 40), [])

    def test_a_renamed_copy_of_production_needs_it_too(self):
        self.assertEqual(self.missing("Production"), ["ORIGIN_SECRET"])
        self.assertEqual(self.missing("prod"), ["ORIGIN_SECRET"])

    def test_production_needs_the_r2_settings(self):
        self.assertEqual(
            self.missing("production", "s" * 40, r2=""),
            ["R2_ENDPOINT", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "PHOTOS_BUCKET"],
        )

    def test_test_and_this_computer_do_not(self):
        self.assertEqual(self.missing("test", r2=""), [])
        self.assertEqual(self.missing(None, r2=""), [])


class SignOutTests(unittest.TestCase):
    def setUp(self):
        self.statements = []
        statements = self.statements

        @contextmanager
        def database():
            class Cursor:
                def execute(self, sql, values=None):
                    statements.append((sql, values))

            @contextmanager
            def cursor():
                yield Cursor()

            connection = mock.Mock()
            connection.cursor = cursor
            yield connection

        customer = {"id": "c1", "token_hash": "h1", "phone": "+9647700000000"}
        main.app.dependency_overrides[customer_auth.require_customer] = lambda: customer
        self.addCleanup(main.app.dependency_overrides.clear)
        patches = [
            mock.patch.object(customer_auth, "open_database", database),
            mock.patch.dict(os.environ, {"ORIGIN_SECRET": ""}),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.client = TestClient(main.app)

    def test_the_phone_is_taken_off_this_customer(self):
        token = "ExponentPushToken[abc]"
        answer = self.client.post("/api/customer/auth/sign-out", json={"pushToken": token})
        self.assertEqual(answer.status_code, 204)
        sql, values = self.statements[-1]
        self.assertIn("UPDATE wasl_push_devices SET customer_id = NULL", sql)
        self.assertEqual(values, (token, "c1"))

    def test_an_older_app_without_the_token_still_signs_out(self):
        answer = self.client.post("/api/customer/auth/sign-out")
        self.assertEqual(answer.status_code, 204)
        self.assertEqual(len(self.statements), 1)
        self.assertIn("DELETE FROM wasl_customer_sessions", self.statements[0][0])


class LoggedErrorTests(unittest.TestCase):
    def logged(self, error: Exception, formatter: logging.Formatter) -> str:
        try:
            raise error
        except type(error):
            record = logging.LogRecord(
                "t", logging.ERROR, __file__, 1, "failed", None, sys.exc_info()
            )
        return formatter.format(record)

    def test_database_details_are_hidden(self):
        error = RuntimeError(
            'duplicate key value violates unique constraint "wasl_customers_phone_key"\n'
            "DETAIL:  Key (phone)=(+9647701234567) already exists."
        )
        for formatter in (observability._JsonFormatter(), observability._SafeTextFormatter()):
            text = self.logged(error, formatter)
            self.assertNotIn("+9647701234567", text)
            self.assertIn("wasl_customers_phone_key", text)
            self.assertIn("DETAIL: (hidden)", text)

    def test_values_in_validation_errors_are_hidden(self):
        error = ValueError(
            "1 validation error for Order\nname\n  String should have at most 60 characters"
            " [type=string_too_long, input_value='Sara Ali Hassan', input_type=str]"
        )
        text = self.logged(error, observability._JsonFormatter())
        self.assertNotIn("Sara Ali", text)
        self.assertIn("input_value=(hidden), input_type=str", text)


if __name__ == "__main__":
    unittest.main()
