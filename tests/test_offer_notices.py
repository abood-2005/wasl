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
            any("bundle_sent_at <= now() - interval '1 day'" in s for s in cursor.statements)
        )

    def test_each_kind_has_its_own_day(self):
        _, coupon = run(
            [("Rose", {}), ("s1",)], [("t1", "en")], kind="coupon", url="/s", amount=5, code="X"
        )
        self.assertTrue(any("SET coupon_sent_at = now()" in s for s in coupon.statements))
        self.assertFalse(any("bundle_sent_at" in s for s in coupon.statements))

    def test_not_while_closed(self):
        closed = {"pausedUntil": "2999-01-01"}
        send, _ = run(
            [("Rose", closed)], [("t1", "en")], kind="bundle", url="/s", percent=10, pieces=2
        )
        send.assert_not_called()

    def test_no_phones_no_claim(self):
        send, cursor = run([("Rose", {})], [], kind="bundle", url="/s", percent=10, pieces=2)
        send.assert_not_called()
        self.assertFalse(any("bundle_sent_at" in s for s in cursor.statements))


class MigrationTests(unittest.TestCase):
    def test_column(self):
        with open("migration/versions/0073_offer_notices.py", encoding="utf-8") as file:
            text = file.read()
        self.assertIn("ADD COLUMN offer_sent_at timestamptz", text)
        self.assertIn('down_revision = "0072_flash_sale_amount"', text)

    def test_coupon_columns(self):
        with open("migration/versions/0074_announce_later.py", encoding="utf-8") as file:
            text = file.read()
        self.assertIn("ADD COLUMN notify_saved boolean NOT NULL DEFAULT false", text)
        self.assertIn("ADD COLUMN announced_at timestamptz", text)
        for column in push.OFFER_COLUMNS.values():
            self.assertIn(f"ADD COLUMN {column} timestamptz", text)


class Rows:
    """A cursor answering each execute() with the next rows, for fetchall and fetchone."""

    def __init__(self, answers):
        self.answers = list(answers)
        self.statements = []
        self.current = []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, sql, values=None):
        self.statements.append((" ".join(sql.split()), values))
        self.current = self.answers.pop(0) if self.answers else []

    def fetchall(self):
        return self.current

    def fetchone(self):
        return self.current[0] if self.current else None


def database_with(cursor):
    database = mock.MagicMock()
    database.return_value.__enter__.return_value.cursor.return_value = cursor
    return database


class AnnounceTests(unittest.TestCase):
    def test_coupons_claimed_then_sent(self):
        cursor = Rows([[("c1", "s1", "SAVE5", "amount", 5000)], []])
        with (
            mock.patch.object(push, "open_database", database_with(cursor)),
            mock.patch.object(push, "notify_store_offer") as offer,
        ):
            push.announce_coupons()
        self.assertIn("UPDATE wasl_coupons SET announced_at = now()", cursor.statements[1][0])
        offer.assert_called_once_with(
            "s1", "coupon", "/store/s1", percent=None, amount=5000, code="SAVE5"
        )

    def test_no_coupons_waiting(self):
        cursor = Rows([[]])
        with (
            mock.patch.object(push, "open_database", database_with(cursor)),
            mock.patch.object(push, "notify_store_offer") as offer,
        ):
            push.announce_coupons()
        offer.assert_not_called()
        self.assertEqual(len(cursor.statements), 1)

    def test_bundle_deal_on_its_first_day(self):
        from datetime import date

        deals = [
            {"id": "a", "on": True, "minPieces": 2, "percent": 10, "productIds": None},
            {"id": "b", "on": True, "minPieces": 3, "percent": 20, "productIds": ["p1"]},
            {
                "id": "c",
                "on": True,
                "minPieces": 2,
                "percent": 30,
                "productIds": ["p2"],
                "startsOn": "2026-12-20",
            },
        ]
        cursor = Rows([[("s1", deals)], [(deals,)], []])
        with (
            mock.patch.object(push, "open_database", database_with(cursor)),
            mock.patch.object(push, "notify_bundle") as notify,
        ):
            push.announce_bundle_deals(date(2026, 12, 14))
        notify.assert_called_once_with("s1", 3, 20)
        saved = cursor.statements[2][1][0].obj
        self.assertEqual([deal.get("announcedOn") for deal in saved], ["2026-12-14"] * 2 + [None])

    def test_bundle_deal_not_started_waits(self):
        from datetime import date

        deals = [
            {
                "id": "c",
                "on": True,
                "minPieces": 2,
                "percent": 30,
                "productIds": None,
                "startsOn": "2026-12-20",
            }
        ]
        cursor = Rows([[("s1", deals)]])
        with (
            mock.patch.object(push, "open_database", database_with(cursor)),
            mock.patch.object(push, "notify_bundle") as notify,
        ):
            push.announce_bundle_deals(date(2026, 12, 14))
        notify.assert_not_called()
        self.assertEqual(len(cursor.statements), 1)


if __name__ == "__main__":
    unittest.main()
