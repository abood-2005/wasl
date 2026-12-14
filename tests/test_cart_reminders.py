"""The smart cart reminder (backend/cart_reminders.py, push.send_cart_reminders, migration 0069)."""

import unittest
from contextlib import contextmanager
from datetime import datetime, timezone
from unittest import mock

from fastapi import HTTPException
from pydantic import ValidationError

from backend import cart_reminders, push

TOKEN = "ExponentPushToken[abc]"
OTHER = "ExponentPushToken[def]"
SIZES = {"Small": 0, "Medium": 2, "Large": 9, "XLarge": 0}


def piece(left, price=20000, was=20000, name="Jacket", size="", color=""):
    return {"name": name, "left": left, "price": price, "was": was, "size": size, "color": color}


class PickTests(unittest.TestCase):
    def test_a_price_drop_comes_first(self):
        kind, chosen, others = cart_reminders.pick_reminder(
            [piece(1, name="Shirt"), piece(9, 25000, 30000, "Jacket"), piece(9, 9000, 10000)]
        )
        self.assertEqual((kind, chosen["name"], others), ("price", "Jacket", 2))

    def test_then_the_fewest_left(self):
        kind, chosen, _others = cart_reminders.pick_reminder(
            [piece(9, name="Cap"), piece(4, name="Shirt"), piece(2, name="Boots")]
        )
        self.assertEqual((kind, chosen["name"]), ("low", "Boots"))

    def test_then_the_first(self):
        kind, chosen, others = cart_reminders.pick_reminder([piece(9, name="Cap"), piece(0)])
        self.assertEqual((kind, chosen["name"], others), ("plain", "Cap", 0))

    def test_nothing_to_buy(self):
        self.assertIsNone(cart_reminders.pick_reminder([piece(0, 1000, 5000)]))
        self.assertIsNone(cart_reminders.pick_reminder([]))


class TimeTests(unittest.TestCase):
    def test_baghdad_daytime_only(self):
        # Baghdad is UTC+3.
        self.assertFalse(push.reminder_time(datetime(2026, 12, 14, 6, 59, tzinfo=timezone.utc)))
        self.assertTrue(push.reminder_time(datetime(2026, 12, 14, 7, 0, tzinfo=timezone.utc)))
        self.assertTrue(push.reminder_time(datetime(2026, 12, 14, 18, 59, tzinfo=timezone.utc)))
        self.assertFalse(push.reminder_time(datetime(2026, 12, 14, 19, 0, tzinfo=timezone.utc)))


class MessageTests(unittest.TestCase):
    def test_one_message_per_phone(self):
        rows = [
            (TOKEN, "p1", "Medium", "", 30000),
            (TOKEN, "p2", "", "", 5000),
            (OTHER, "p1", "Small", "", 25000),
            (OTHER, "gone", "", "", 1000),
        ]
        products = {
            "p1": ("Jacket", {"sizeStock": SIZES}, 11, 25000),
            "p2": ("Cap", {}, 40, 5000),
        }
        messages = push.cart_messages(rows, products, {TOKEN: "en", OTHER: "ar"})
        # OTHER's jacket in Small is sold out and its other product is gone: nothing to send.
        self.assertEqual(len(messages), 1)
        note = messages[0]
        self.assertEqual((note["to"], note["data"]["url"]), (TOKEN, "/cart"))
        self.assertEqual(note["title"], "Cheaper now in your cart")
        self.assertEqual(
            note["body"],
            '"Jacket" (Medium) is now 25,000 IQD (was 30,000 IQD). And 1 more in your cart.',
        )

    def test_arabic_low_stock(self):
        rows = [(TOKEN, "p1", "Medium", "", 25000)]
        products = {"p1": ("جاكيت", {"sizeStock": SIZES}, 11, 25000)}
        note = push.cart_messages(rows, products, {TOKEN: "ar"})[0]
        self.assertEqual(note["title"], "قارب على النفاد")
        self.assertIn("بقي 2 فقط", note["body"])


class SendTests(unittest.TestCase):
    NOON = datetime(2026, 12, 14, 9, 0, tzinfo=timezone.utc)

    def run_send(self, rows, sent_back=()):
        claimed_at = datetime(2026, 12, 14, 9, 0, tzinfo=timezone.utc)
        products = {"p1": ("Cap", {}, 40, 5000)}

        def fake_send(messages, retry):
            retry.extend(note for note in messages if note["to"] in sent_back)
            return len(messages) - len(retry)

        with (
            mock.patch.object(push, "claim_cart_reminders", return_value=(rows, claimed_at)),
            mock.patch.object(push, "cart_details", return_value=(products, {TOKEN: "en"})),
            mock.patch.object(push, "send", side_effect=fake_send) as sender,
            mock.patch.object(push, "put_back_cart_reminders") as put_back,
            mock.patch.object(push, "log_event"),
        ):
            push.send_cart_reminders(self.NOON)
        return sender, put_back, claimed_at

    def test_sent(self):
        sender, put_back, _claimed = self.run_send([(TOKEN, "p1", "", "", 5000)])
        self.assertEqual(sender.call_args.args[0][0]["title"], "Still in your cart")
        put_back.assert_called_once_with([], mock.ANY)

    def test_tried_again_when_expo_is_busy(self):
        _sender, put_back, claimed = self.run_send([(TOKEN, "p1", "", "", 5000)], [TOKEN])
        put_back.assert_called_once_with([TOKEN], claimed)

    def test_not_at_night(self):
        with mock.patch.object(push, "claim_cart_reminders") as claim:
            push.send_cart_reminders(datetime(2026, 12, 14, 22, 0, tzinfo=timezone.utc))
        claim.assert_not_called()


class PretendDatabase:
    def __init__(self, device=True):
        self.device = device
        self.statements = []

    @contextmanager
    def open(self):
        database = self

        class Cursor:
            def execute(self, sql, values=None):
                database.statements.append((" ".join(sql.split()), values))

            def fetchone(self):
                return (1,) if database.device else None

        class Connection:
            @contextmanager
            def cursor(self):
                yield Cursor()

        yield Connection()


class SaveTests(unittest.TestCase):
    def save(self, database, items):
        request = cart_reminders.Cart(token=TOKEN, items=items)
        with mock.patch.object(cart_reminders, "open_database", database.open):
            cart_reminders.save_cart(request)

    def test_the_cart_is_saved(self):
        database = PretendDatabase()
        self.save(
            database,
            [
                {"productId": "p1", "size": "Medium", "color": "Black"},
                {"productId": "p1", "size": "Medium", "color": "Black"},
                {"productId": "p2"},
                {"productId": "p3", "size": "Huge"},
            ],
        )
        insert = database.statements[-1]
        self.assertTrue(insert[0].startswith("INSERT INTO wasl_cart_reminders"))
        self.assertIn("p.hidden_at IS NULL", insert[0])
        self.assertEqual(insert[1][1:], (["p1", "p2"], ["Medium", ""], ["Black", ""]))
        # Out of the cart: dropped unless reminded, kept (out of the cart) once reminded.
        self.assertIn("reminded_at IS NULL", database.statements[1][0])
        self.assertIn("SET in_cart = false", database.statements[2][0])

    def test_needs_a_registered_phone(self):
        with self.assertRaises(HTTPException) as caught:
            self.save(PretendDatabase(device=False), [])
        self.assertEqual(caught.exception.status_code, 409)

    def test_limits(self):
        with self.assertRaises(ValidationError):
            cart_reminders.Cart(token="not a token", items=[])
        with self.assertRaises(ValidationError):
            cart_reminders.Cart(token=TOKEN, items=[{"productId": "p"}] * 51)


if __name__ == "__main__":
    unittest.main()
