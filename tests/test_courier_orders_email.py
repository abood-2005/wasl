"""The daily email of a store's orders With courier (backend/courier_orders_email.py)."""

import io
import json
import unittest
import urllib.error
from datetime import datetime, timezone
from unittest import mock

from backend import courier_orders_email, order_reminders

PLACED = datetime(2026, 12, 8, 9, 0, tzinfo=timezone.utc)


def resend_error(code: int, answer: dict) -> urllib.error.HTTPError:
    body = io.BytesIO(json.dumps(answer).encode())
    return urllib.error.HTTPError("https://api.resend.com/emails", code, "x", {}, body)


REFUSED = {
    "statusCode": 422,
    "name": "validation_error",
    "message": "Invalid `to` field: sara@shop.example is not a valid email.",
}


class ClaimTests(unittest.TestCase):
    def test_once_a_day_from_10_for_orders_2_days_with_the_courier(self):
        cursor = mock.Mock()
        cursor.fetchall.return_value = [("store-1",)]
        self.assertEqual(courier_orders_email.claim_stores(cursor), ["store-1"])
        sql, params = cursor.execute.call_args.args
        self.assertEqual(params, {"hour": 10, "days": 2})
        self.assertIn("o.status = 'With courier'", sql)
        self.assertIn("o.deleted_at IS NULL", sql)
        self.assertIn("o.with_courier_at <= now() - make_interval(days => %(days)s)", sql)
        self.assertIn("s.courier_email_on < (now() AT TIME ZONE 'Asia/Baghdad')::date", sql)

    def test_the_email_lists_only_those_orders(self):
        cursor = mock.MagicMock()
        connection = mock.MagicMock()
        connection.__enter__.return_value.cursor.return_value.__enter__.return_value = cursor
        cursor.fetchall.return_value = []
        with (
            mock.patch.object(courier_orders_email, "open_database", return_value=connection),
            mock.patch.object(courier_orders_email, "claim_stores", return_value=["store-1"]),
            mock.patch.object(courier_orders_email, "store_recipients", return_value={}),
        ):
            courier_orders_email.send_courier_emails()
        sql, params = cursor.execute.call_args_list[0].args
        self.assertIn(courier_orders_email.LONG_WITH_COURIER, sql)
        self.assertEqual(params, {"stores": ["store-1"], "days": 2})


class EmailTextTests(unittest.TestCase):
    def test_lists_every_order_and_the_total(self):
        first = datetime(2026, 11, 27, 22, 30, tzinfo=timezone.utc)
        second = datetime(2026, 11, 29, 9, 0, tzinfo=timezone.utc)
        subject, text = courier_orders_email.email_text(
            "Rose", [("ORD-1031", second), ("ORD-1028", first)]
        )
        self.assertEqual(subject, "Mooda: 2 orders are still with the courier")
        self.assertIn("These orders have been with the courier for 2 days or more:", text)
        self.assertIn("- ORD-1028 (with the courier since 28/11/2026)", text)
        self.assertIn("- ORD-1031 (with the courier since 29/11/2026)", text)
        self.assertLess(text.index("ORD-1028"), text.index("ORD-1031"))
        self.assertIn("Total: 2", text)

    def test_one_order(self):
        since = datetime(2026, 11, 29, 9, 0, tzinfo=timezone.utc)
        subject, text = courier_orders_email.email_text("Rose", [("ORD-1031", since)])
        self.assertEqual(subject, "Mooda: 1 order is still with the courier")
        self.assertIn("This order has been with the courier for 2 days or more:", text)
        self.assertIn("Total: 1", text)


class SendTests(unittest.TestCase):
    def send(self, failure):
        """Two stores; store-2's email fails with `failure`."""
        cursor = mock.MagicMock()
        cursor.fetchall.return_value = [("store-1", "ORD-1", PLACED), ("store-2", "ORD-2", PLACED)]
        connection = mock.MagicMock()
        connection.__enter__.return_value.cursor.return_value.__enter__.return_value = cursor
        recipients = {"store-1": ("Rose", ["a@one.example"]), "store-2": ("Lily", ["b@two"])}

        def send_email(emails, subject, text):
            if emails == ["b@two"]:
                raise failure

        with (
            mock.patch.object(courier_orders_email, "open_database", return_value=connection),
            mock.patch.object(
                courier_orders_email, "claim_stores", return_value=["store-1", "store-2"]
            ),
            mock.patch.object(courier_orders_email, "store_recipients", return_value=recipients),
            mock.patch.object(courier_orders_email, "send_email", send_email),
            mock.patch.object(courier_orders_email.logger, "warning") as warned,
            mock.patch.object(courier_orders_email.logger, "info"),
        ):
            emailed = courier_orders_email.send_courier_emails()
        unmarked = [
            call.args[1]
            for call in cursor.execute.call_args_list
            if "courier_email_on = NULL" in call.args[0]
        ]
        return emailed, warned.call_args.kwargs["extra"]["fields"], unmarked

    def test_refused_says_why_and_waits_until_tomorrow(self):
        emailed, fields, unmarked = self.send(resend_error(422, REFUSED))
        self.assertEqual(emailed, 1)
        self.assertEqual(fields["event"], "courier_email_failed")
        self.assertEqual(fields["storeId"], "store-2")
        self.assertEqual(fields["status"], 422)
        self.assertEqual(fields["reason"], "validation_error")
        self.assertEqual(fields["detail"], "Invalid `to` field: <address> is not a valid email.")
        self.assertNotIn("@", json.dumps(fields))
        # Stays marked for today: not sent again every 5 minutes.
        self.assertEqual(unmarked, [])

    def test_a_passing_failure_is_tried_again(self):
        for failure in (
            resend_error(503, {"name": "internal_server_error"}),
            resend_error(429, {"name": "rate_limit_exceeded"}),
            urllib.error.URLError("no route"),
        ):
            emailed, fields, unmarked = self.send(failure)
            self.assertEqual(unmarked, [(["store-2"],)], failure)
            self.assertEqual(fields["storeId"], "store-2")

    def test_a_strange_answer_still_logs(self):
        error = urllib.error.HTTPError("u", 422, "x", {}, io.BytesIO(b"not json"))
        fields = order_reminders.email_failure(error)
        self.assertEqual(fields, {"status": 422, "error": "HTTPError"})


if __name__ == "__main__":
    unittest.main()
