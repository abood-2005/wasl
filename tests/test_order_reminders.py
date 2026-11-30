"""Reminder emails for orders still New after 5 hours (backend/order_reminders.py)."""

import os
import unittest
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


if __name__ == "__main__":
    unittest.main()
