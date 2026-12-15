"""Reminder emails for orders still New after 5 hours (backend/order_reminders.py)."""

import io
import os
import unittest
import urllib.error
from datetime import datetime, timezone
from unittest import mock

from backend import order_reminders


class ReminderRulesTests(unittest.TestCase):
    def test_after_5_hours_for_owner_admin_and_seller(self):
        self.assertEqual(order_reminders.REMIND_AFTER_HOURS, 5)
        self.assertEqual(order_reminders.ROLES, ["Owner", "Admin", "Seller"])

    def test_claim_marks_only_new_orders_in_the_window(self):
        cursor = mock.Mock()
        cursor.fetchall.return_value = []
        order_reminders.claim_waiting_orders(cursor)
        sql, params = cursor.execute.call_args.args
        self.assertIn("o.status = 'New'", sql)
        self.assertIn("o.new_reminder_at IS NULL", sql)
        self.assertIn("o.deleted_at IS NULL", sql)
        self.assertIn("SET new_reminder_at = now()", sql)
        self.assertEqual(params, (5, order_reminders.SKIP_AFTER_HOURS))

    def test_too_old_new_orders_leave_the_reminder_index(self):
        cursor = mock.MagicMock()
        cursor.rowcount = 3
        connection = mock.MagicMock()
        connection.__enter__.return_value.cursor.return_value.__enter__.return_value = cursor
        with mock.patch.object(order_reminders, "open_database", return_value=connection):
            self.assertEqual(order_reminders.retire_old_orders(), 3)
        sql, params = cursor.execute.call_args.args
        # The index's own rule, so they drop out of it, and only past the window.
        self.assertIn("status = 'New'", sql)
        self.assertIn("new_reminder_at IS NULL", sql)
        self.assertIn("SET new_reminder_at = now()", sql)
        self.assertIn("created_at <= now() - make_interval(hours => %s)", sql)
        self.assertEqual(params, (order_reminders.SKIP_AFTER_HOURS,))

    def test_off_without_email_settings(self):
        with mock.patch.dict(os.environ, {"RESEND_API_KEY": "", "ALERT_EMAIL_FROM": ""}):
            self.assertFalse(order_reminders.configured())


class EmailTextTests(unittest.TestCase):
    PLACED = datetime(2026, 11, 30, 9, 15, tzinfo=timezone.utc)

    def test_one_order(self):
        subject, text = order_reminders.email_text("Rose", [("ORD-1028", self.PLACED)])
        self.assertEqual(subject, "Mooda: order ORD-1028 is still waiting for confirmation")
        self.assertIn("ORD-1028, placed 30/11/2026 12:15 (Baghdad time)", text)
        self.assertIn("more than 5 hours", text)

    def test_several_orders_oldest_first(self):
        later = datetime(2026, 11, 30, 10, 0, tzinfo=timezone.utc)
        subject, text = order_reminders.email_text(
            "Rose", [("ORD-1030", later), ("ORD-1028", self.PLACED)]
        )
        self.assertEqual(subject, "Mooda: 2 orders are still waiting for confirmation")
        self.assertLess(text.index("ORD-1028"), text.index("ORD-1030"))


class FailureTests(unittest.TestCase):
    def send(self, failure):
        cursor = mock.MagicMock()
        connection = mock.MagicMock()
        connection.__enter__.return_value.cursor.return_value.__enter__.return_value = cursor
        claimed = [("store-1", "ORD-1", datetime(2026, 12, 8, 9, 0, tzinfo=timezone.utc))]
        with (
            mock.patch.object(order_reminders, "open_database", return_value=connection),
            mock.patch.object(order_reminders, "claim_waiting_orders", return_value=claimed),
            mock.patch.object(
                order_reminders, "store_recipients", return_value={"store-1": ("Rose", ["a@b"])}
            ),
            mock.patch.object(order_reminders, "send_email", side_effect=failure),
            mock.patch.object(order_reminders.logger, "warning") as warned,
        ):
            order_reminders.send_reminders()
        unmarked = [
            c for c in cursor.execute.call_args_list if "new_reminder_at = NULL" in c.args[0]
        ]
        return warned.call_args.kwargs["extra"]["fields"], unmarked

    def refusal(self, code):
        body = io.BytesIO(b'{"name": "validation_error", "message": "Bad: x@y"}')
        return urllib.error.HTTPError("u", code, "x", {}, body)

    def test_refused_is_not_tried_again(self):
        fields, unmarked = self.send(self.refusal(422))
        self.assertEqual(fields["event"], "reminder_email_failed")
        self.assertEqual(fields["reason"], "validation_error")
        self.assertEqual(fields["detail"], "Bad: <address>")
        self.assertEqual(unmarked, [])

    def test_a_passing_failure_is_tried_again(self):
        fields, unmarked = self.send(self.refusal(500))
        self.assertEqual(fields["status"], 500)
        self.assertEqual(len(unmarked), 1)


class RecipientTests(unittest.TestCase):
    """Who gets the "orders waiting" and "with courier" emails (store_recipients)."""

    def recipients(self, rows):
        cursor = mock.MagicMock()
        cursor.fetchall.return_value = rows
        return cursor, order_reminders.store_recipients(cursor, ["store-1"])

    def test_accounts_mooda_blocked_are_left_out(self):
        cursor, stores = self.recipients([("store-1", "Rose", ["owner@rose.iq"])])
        sql = " ".join(cursor.execute.call_args.args[0].split())
        self.assertIn(
            "AND NOT (a.blocked AND a.blocked_reason IS DISTINCT FROM 'failed_sign_ins')", sql
        )
        self.assertIn("a.deleted_at IS NULL", sql)
        self.assertEqual(stores, {"store-1": ("Rose", ["owner@rose.iq"])})

    def test_a_store_with_no_one_left_gets_no_email(self):
        _cursor, stores = self.recipients([])
        self.assertEqual(stores, {})


if __name__ == "__main__":
    unittest.main()
