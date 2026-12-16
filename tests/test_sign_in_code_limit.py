"""The hourly and daily limits of sign-in codes for all numbers together: numbers with a Mooda account
skip it, so made-up numbers can't use it up and stop existing customers signing in; reaching
it alerts the admin (backend/customer_auth.py request_code, backend/security_watch.py)."""

import unittest
from contextlib import contextmanager
from unittest import mock

from fastapi import HTTPException
from starlette.requests import Request

from backend import customer_auth


class Database:
    """Answers fetchone() from a list, in turn; keeps every statement."""

    def __init__(self, answers):
        self.answers = list(answers)
        self.statements = []

    @contextmanager
    def open(self):
        database = self

        class Cursor:
            def execute(self, sql, values=None):
                database.statements.append((" ".join(sql.split()), values))

            def fetchone(self):
                return database.answers.pop(0)

        class Connection:
            @contextmanager
            def cursor(self):
                yield Cursor()

        yield Connection()

    def ran(self, text):
        return [values for sql, values in self.statements if text in sql]


def ask(database):
    http_request = Request({"type": "http", "headers": [], "client": ("10.0.0.1", 1)})
    with (
        mock.patch.object(customer_auth, "open_database", database.open),
        mock.patch.object(customer_auth, "new_code", return_value="123456"),
        mock.patch.object(customer_auth, "send_code") as send_code,
        mock.patch.object(customer_auth, "send_alerts") as send_alerts,
        mock.patch.object(customer_auth, "ALL_CODES_PER_HOUR", 300),
        mock.patch.object(customer_auth, "ALL_CODES_PER_DAY", 1500),
    ):
        try:
            result = customer_auth.request_code(
                customer_auth.CodeRequest(phone="07701234567"), http_request
            )
        except HTTPException as error:
            result = error
    return result, send_code, send_alerts


# The phone's and the address's own limits: none used yet.
OWN_LIMITS = (0, None, 0)


class SharedLimitTests(unittest.TestCase):
    def test_an_existing_customer_skips_it(self):
        # An account, not blocked: the hour's count for all numbers isn't even looked at.
        database = Database([(False,), OWN_LIMITS])
        result, send_code, send_alerts = ask(database)
        self.assertEqual(result["resendAfterSeconds"], customer_auth.RESEND_SECONDS)
        send_code.assert_called_once()
        send_alerts.assert_not_called()
        self.assertEqual(
            database.ran("SELECT count(*) FROM wasl_customer_code_requests WHERE at >"), []
        )

    def test_a_new_number_under_it_gets_a_code(self):
        database = Database([None, OWN_LIMITS, (299, 1499, 0)])
        result, send_code, _alerts = ask(database)
        self.assertIsInstance(result, dict)
        send_code.assert_called_once()

    def test_reaching_it_refuses_new_numbers_and_alerts(self):
        # No account, 300 codes this hour: no code, and the admin is told (the alert is
        # saved with the request's transaction, which commits before the refusal).
        database = Database([None, OWN_LIMITS, (300, 900, 0), (7,)])
        result, send_code, send_alerts = ask(database)
        self.assertIsInstance(result, HTTPException)
        self.assertEqual(result.status_code, 429)
        send_code.assert_not_called()
        (alerts,) = send_alerts.call_args.args
        self.assertEqual([alert["id"] for alert in alerts], [7])
        self.assertEqual(alerts[0]["title"], "Sign-in code limit reached")
        (saved,) = database.ran("INSERT INTO wasl_security_alerts")
        self.assertEqual(saved["key"], "sign-in-codes-paused")
        # No code request counted, no code kept.
        self.assertEqual(database.ran("INSERT INTO wasl_customer_code"), [])

    def test_one_alert_an_hour(self):
        # Already alerted within the hour: the insert returns nothing, nothing is emailed.
        database = Database([None, OWN_LIMITS, (300, 900, 0), None])
        result, _send_code, send_alerts = ask(database)
        self.assertEqual(result.status_code, 429)
        send_alerts.assert_called_once_with([])

    def test_the_daily_limit(self):
        # Under 300 this hour, but 1,500 in the last 24 hours: refused, with its own alert.
        database = Database([None, OWN_LIMITS, (40, 1500, 0), (8,)])
        result, send_code, send_alerts = ask(database)
        self.assertEqual(result.status_code, 429)
        self.assertEqual(result.headers["Retry-After"], "3600")
        send_code.assert_not_called()
        (alerts,) = send_alerts.call_args.args
        self.assertEqual(alerts[0]["title"], "Daily sign-in code limit reached")
        self.assertIn("CUSTOMER_CODES_PER_DAY", alerts[0]["details"])
        (saved,) = database.ran("INSERT INTO wasl_security_alerts")
        self.assertEqual(saved["key"], "sign-in-codes-paused-day")
        # Existing customers skip it too.
        result, send_code, _alerts = ask(Database([(False,), OWN_LIMITS]))
        send_code.assert_called_once()

    def test_a_blocked_number_still_gets_no_code(self):
        result, send_code, _alerts = ask(Database([(True,)]))
        self.assertEqual(result.status_code, 403)
        send_code.assert_not_called()


if __name__ == "__main__":
    unittest.main()
