"""A store's new discount, to the phones that saved it (backend/push.py notify_store_offer)."""

import unittest
from unittest import mock

from backend import push


class Cursor:
    def __init__(self, answers, rows):
        self.answers = list(answers)
        self.rows = rows
        self.statements = []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, sql, values=None):
        self.statements.append(" ".join(sql.split()))

    def fetchone(self):
        return self.answers.pop(0)

    def fetchall(self):
        return self.rows


def run(answers, devices, **offer):
    cursor = Cursor(answers, devices)
    with (
        mock.patch.object(push, "open_database") as database,
        mock.patch.object(push, "send", return_value=len(devices)) as send,
    ):
        database.return_value.__enter__.return_value.cursor.return_value = cursor
        push.notify_store_offer("s1", **offer)
    return send, cursor


class OfferTests(unittest.TestCase):
    def test_sent_in_each_phones_language(self):
        send, _ = run(
            [("Rose", {}), ("s1",)],
            [("t1", "en"), ("t2", "ar")],
            kind="coupon",
            url="/store/s1",
            amount=5000,
            code="SAVE5",
        )
        english, arabic = send.call_args.args[0]
        self.assertEqual(english["title"], "New coupon from Rose")
        self.assertIn("SAVE5", english["body"])
        self.assertIn("5,000 IQD", english["body"])
        self.assertIn("5,000 د.ع", arabic["body"])
        self.assertEqual(english["data"], {"url": "/store/s1"})

    def test_percent(self):
        send, _ = run(
            [("Rose", {}), ("s1",)],
            [("t1", "en")],
            kind="bundle",
            url="/store/s1",
            percent=10,
            pieces=2,
        )
        self.assertEqual(send.call_args.args[0][0]["body"], "Buy 2 or more and get 10% off.")

    def test_once_a_day(self):
        send, cursor = run(
            [("Rose", {}), None], [("t1", "en")], kind="bundle", url="/s", percent=10, pieces=2
        )
        send.assert_not_called()
        self.assertTrue(
            any("offer_sent_at <= now() - interval '1 day'" in s for s in cursor.statements)
        )

    def test_not_while_closed(self):
        closed = {"pausedUntil": "2999-01-01"}
        send, _ = run(
            [("Rose", closed)], [("t1", "en")], kind="bundle", url="/s", percent=10, pieces=2
        )
        send.assert_not_called()

    def test_no_phones_no_claim(self):
        send, cursor = run([("Rose", {})], [], kind="bundle", url="/s", percent=10, pieces=2)
        send.assert_not_called()
        self.assertFalse(any("offer_sent_at" in s for s in cursor.statements))


class MigrationTests(unittest.TestCase):
    def test_column(self):
        with open("migration/versions/0073_offer_notices.py", encoding="utf-8") as file:
            text = file.read()
        self.assertIn("ADD COLUMN offer_sent_at timestamptz", text)
        self.assertIn('down_revision = "0072_flash_sale_amount"', text)


if __name__ == "__main__":
    unittest.main()
