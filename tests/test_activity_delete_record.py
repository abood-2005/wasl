"""Deleting activity log entries leaves a record the admin site can't delete: a security
alert saying who deleted which entries (backend/admin_activity.py delete_admin_activity,
backend/security_watch.py note_activity_deleted)."""

import unittest
from contextlib import contextmanager
from datetime import datetime, timezone
from unittest import mock

from fastapi import HTTPException

from backend import admin_activity

AT1 = datetime(2026, 12, 1, 9, 30, tzinfo=timezone.utc)
AT2 = datetime(2026, 12, 3, 18, 5, tzinfo=timezone.utc)


class Database:
    """fetchone() and fetchall() answer from lists, in turn; keeps every statement."""

    def __init__(self, one, many):
        self.one = list(one)
        self.many = list(many)
        self.statements = []

    @contextmanager
    def open(self):
        database = self

        class Cursor:
            def execute(self, sql, values=None):
                database.statements.append((" ".join(sql.split()), values))

            def fetchone(self):
                return database.one.pop(0)

            def fetchall(self):
                return database.many.pop(0)

        class Connection:
            @contextmanager
            def cursor(self):
                yield Cursor()

        yield Connection()

    def ran(self, text):
        return [values for sql, values in self.statements if text in sql]


def delete(database, ids, password_ok=True):
    request = admin_activity.DeleteActivityRequest(ids=ids, current_password="pw")
    with (
        mock.patch.object(admin_activity, "open_database", database.open),
        mock.patch.object(admin_activity, "client_ip", return_value="203.0.113.7"),
        mock.patch.object(admin_activity, "refuse_if_limited"),
        mock.patch.object(admin_activity, "verify_password", return_value=password_ok),
        mock.patch.object(admin_activity, "send_alerts") as send_alerts,
    ):
        try:
            result = admin_activity.delete_admin_activity(
                request, mock.Mock(), "boss@mooda.company"
            )
        except HTTPException as error:
            result = error
    return result, send_alerts


class DeleteRecordTests(unittest.TestCase):
    def test_a_delete_raises_an_alert_with_what_was_removed(self):
        selected = [
            (12, "Sunny store", "Product deleted", AT2),
            (5, "Rose", "Coupon added", AT1),
            (7, "Rose", "Coupon added", AT1),
        ]
        database = Database(one=[("hash",), (41,)], many=[selected, [(5,), (7,), (12,)]])
        result, send_alerts = delete(database, [5, 7, 12])
        self.assertEqual(result, {"deleted": 3})
        (saved,) = database.ran("INSERT INTO wasl_security_alerts")
        self.assertEqual(saved["key"], "activity-deleted:5:12:3")
        self.assertEqual(saved["title"], "Activity log entries deleted")
        details = saved["details"]
        self.assertIn(
            "boss@mooda.company deleted 3 activity log entries for Rose, Sunny store", details
        )
        self.assertIn("dated 2026-12-01 09:30 to 2026-12-03 18:05 (UTC)", details)
        self.assertIn("Coupon added (2), Product deleted (1)", details)
        # Saved before the rows go, in the same transaction.
        sqls = [sql for sql, _ in database.statements]
        alert_at = next(i for i, sql in enumerate(sqls) if "wasl_security_alerts" in sql)
        delete_at = next(
            i for i, sql in enumerate(sqls) if sql.startswith("DELETE FROM wasl_admin_activity")
        )
        self.assertLess(alert_at, delete_at)
        (alerts,) = send_alerts.call_args.args
        self.assertEqual([alert["id"] for alert in alerts], [41])

    def test_one_entry(self):
        database = Database(
            one=[("hash",), (42,)], many=[[(9, "Rose", "Order cancelled", AT1)], [(9,)]]
        )
        delete(database, [9])
        (saved,) = database.ran("INSERT INTO wasl_security_alerts")
        self.assertIn("deleted 1 activity log entry for Rose", saved["details"])

    def test_a_wrong_password_deletes_nothing_and_raises_nothing(self):
        database = Database(one=[("hash",)], many=[])
        result, send_alerts = delete(database, [9], password_ok=False)
        self.assertEqual(result.status_code, 403)
        # Counted like a wrong sign-in.
        (counted,) = database.ran("INSERT INTO wasl_login_failures")
        self.assertEqual(counted, ("admin", "boss@mooda.company", "203.0.113.7"))
        self.assertEqual(database.ran("wasl_security_alerts"), [])
        self.assertEqual(database.ran("DELETE FROM wasl_admin_activity"), [])
        send_alerts.assert_not_called()

    def test_entries_already_gone_raise_nothing(self):
        database = Database(one=[("hash",)], many=[[(9, "Rose", "Order cancelled", AT1)]])
        result, send_alerts = delete(database, [9, 10])
        self.assertEqual(result.status_code, 404)
        self.assertEqual(database.ran("wasl_security_alerts"), [])
        send_alerts.assert_not_called()


if __name__ == "__main__":
    unittest.main()
