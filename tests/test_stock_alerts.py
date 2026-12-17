"""Back-in-stock alerts (backend/stock_alerts.py) and sending them (backend/push.py)."""

import unittest
from contextlib import contextmanager
from datetime import datetime
from unittest import mock

from fastapi import HTTPException

from backend import push, stock_alerts

TOKEN = "ExponentPushToken[abc]"
SIZES = {"Small": 0, "Medium": 2, "Large": 0, "XLarge": 1}
COLOURS = {
    "colorStock": [
        {
            "color": "Black",
            "stock": 2,
            "sizeStock": {"Small": 0, "Medium": 2, "Large": 0, "XLarge": 0},
        },
        {
            "color": "Red",
            "stock": 0,
            "sizeStock": {"Small": 0, "Medium": 0, "Large": 0, "XLarge": 0},
        },
    ]
}


class PretendDatabase:
    """Answers fetchone() from `one` in turn and fetchall() from `rows` in turn."""

    def __init__(self, one=(), rows=()):
        self.one = list(one)
        self.rows = list(rows)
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
                return database.rows.pop(0)

        class Connection:
            @contextmanager
            def cursor(self):
                yield Cursor()

        yield Connection()


class PieceTests(unittest.TestCase):
    def test_stock_of_each_kind_of_piece(self):
        self.assertEqual(stock_alerts.piece_stock({}, 0, "", ""), 0)
        self.assertEqual(stock_alerts.piece_stock({"sizeStock": SIZES}, 3, "", "Medium"), 2)
        self.assertEqual(stock_alerts.piece_stock({"sizeStock": SIZES}, 3, "", "Small"), 0)
        self.assertEqual(stock_alerts.piece_stock(COLOURS, 2, "Black", ""), 2)
        self.assertEqual(stock_alerts.piece_stock(COLOURS, 2, "Black", "Small"), 0)
        self.assertEqual(stock_alerts.piece_stock(COLOURS, 2, "Red", ""), 0)
        # A colour the product doesn't have.
        self.assertEqual(stock_alerts.piece_stock(COLOURS, 2, "Blue", ""), 0)

    def test_only_pieces_the_product_has(self):
        self.assertTrue(stock_alerts.has_piece(COLOURS, "Red", "Small"))
        self.assertFalse(stock_alerts.has_piece(COLOURS, "Blue", ""))
        self.assertFalse(stock_alerts.has_piece(COLOURS, "", "Small"))
        self.assertTrue(stock_alerts.has_piece({"sizeStock": SIZES}, "", "Small"))
        self.assertFalse(stock_alerts.has_piece({}, "", "Small"))


class AddAlertTests(unittest.TestCase):
    def add(self, database, **piece):
        request = stock_alerts.Alert(token=TOKEN, productId="p1", **piece)
        with mock.patch.object(stock_alerts, "open_database", database.open):
            stock_alerts.add_alert(request)

    def test_waits_for_a_sold_out_size(self):
        database = PretendDatabase(one=[(1,), ("s1", {"sizeStock": SIZES}, 3), (0,)])
        self.add(database, size="Small")
        self.assertEqual(database.statements[-1][1], (TOKEN, "s1", "p1", "", "Small"))

    def test_a_piece_in_stock_is_refused(self):
        database = PretendDatabase(one=[(1,), ("s1", {"sizeStock": SIZES}, 3)])
        with self.assertRaises(HTTPException) as caught:
            self.add(database, size="Medium")
        self.assertEqual(caught.exception.status_code, 409)

    def test_a_phone_without_notifications_is_refused(self):
        database = PretendDatabase(one=[None])
        with self.assertRaises(HTTPException) as caught:
            self.add(database, color="Red")
        self.assertEqual(caught.exception.status_code, 409)

    def test_an_unknown_colour_is_refused(self):
        with self.assertRaises(HTTPException) as caught:
            self.add(PretendDatabase(), color="Rainbow")
        self.assertEqual(caught.exception.status_code, 400)


MADE = datetime(2026, 12, 1, 9, 0)
PRODUCTS = [("s1", "p1", "Dress", COLOURS, 2)]


class SendTests(unittest.TestCase):
    def test_only_pieces_back_in_stock_are_sent_once(self):
        pieces = [("s1", "p1", "Black", "Medium"), ("s1", "p1", "Red", "")]
        claimed = [(TOKEN, "p1", "Black", "Medium", "s1", MADE, "en")]
        database = PretendDatabase(rows=[PRODUCTS, pieces, claimed])
        with (
            mock.patch.object(push, "open_database", database.open),
            mock.patch.object(push, "send") as send,
            mock.patch.object(push, "log_event"),
        ):
            push.send_back_in_stock_alerts()
        # Only Black, Medium is claimed (Red is still sold out), and at most a round's worth.
        sql, values = database.statements[-1]
        self.assertEqual(values[2], ["Black"])
        self.assertIn("LIMIT %s", sql)
        self.assertEqual(values[4], push.MOST_ALERTS_PER_ROUND)
        (sent,) = send.call_args.args[0]
        self.assertEqual(sent["data"], {"url": "/product/p1"})
        self.assertIn('"Dress" (Black, Medium) is back in stock', sent["body"])

    def test_a_round_never_reads_every_alert(self):
        database = PretendDatabase(rows=[PRODUCTS, [("s1", "p1", "Red", "")]])
        with (
            mock.patch.object(push, "open_database", database.open),
            mock.patch.object(push, "send") as send,
        ):
            push.send_back_in_stock_alerts()
        # Products waited for, then their pieces; nothing back in stock, nothing claimed.
        self.assertIn("EXISTS", database.statements[1][0])
        self.assertTrue(database.statements[2][0].startswith("SELECT DISTINCT"))
        self.assertEqual(3, len(database.statements))
        send.assert_not_called()

    def test_nothing_waited_for_has_stock(self):
        database = PretendDatabase(rows=[[]])
        with mock.patch.object(push, "open_database", database.open):
            push.send_back_in_stock_alerts()
        self.assertEqual(len(database.statements), 2)

    def test_arabic_names_of_the_piece(self):
        self.assertEqual(push.piece_words("ar", "Black", "Small"), " (أسود، صغير)")
        self.assertEqual(push.piece_words("en", "", ""), "")


BLACK = (TOKEN, "p1", "Black", "Medium", "s1", MADE)
OTHER = ("ExponentPushToken[b]", "p1", "Black", "Medium", "s1", MADE)


def two_claimed():
    """Two phones waited for Black, Medium; both alerts are claimed."""
    pieces = [("s1", "p1", "Black", "Medium")]
    return PretendDatabase(rows=[PRODUCTS, pieces, [(*BLACK, "en"), (*OTHER, "ar")]])


def run_with(database, send):
    with (
        mock.patch.object(push, "open_database", database.open),
        mock.patch.object(push, "send", send),
        mock.patch.object(push, "log_event"),
    ):
        push.send_back_in_stock_alerts()


class PutBackTests(unittest.TestCase):
    """An alert whose notification didn't get through for a passing reason is put back."""

    def test_all_sent_nothing_put_back(self):
        database = two_claimed()
        run_with(database, lambda messages, retry: len(messages))
        self.assertEqual(len(database.statements), 4)

    def test_expo_away_puts_them_all_back(self):
        def away(messages, retry):
            retry.extend(messages)
            return 0

        database = two_claimed()
        run_with(database, away)
        sql, values = database.statements[4]
        self.assertTrue(sql.startswith("INSERT INTO wasl_stock_alerts"))
        self.assertIn("ON CONFLICT DO NOTHING", sql)
        self.assertIn("FROM wasl_push_devices", sql)  # not for a phone that's gone
        self.assertEqual(
            values,
            (
                [TOKEN, OTHER[0]],
                ["p1", "p1"],
                ["Black", "Black"],
                ["Medium", "Medium"],
                ["s1", "s1"],
                [MADE, MADE],  # same day made: still ends on time
            ),
        )

    def test_only_the_ones_not_through_are_put_back(self):
        def one_lost(messages, retry):
            retry.append(messages[1])
            return 1

        database = two_claimed()
        run_with(database, one_lost)
        self.assertEqual(database.statements[4][1][0], [OTHER[0]])

    def test_a_crash_while_sending_puts_them_back(self):
        def broken(messages, retry):
            raise RuntimeError("network stack broke")

        database = two_claimed()
        with self.assertRaises(RuntimeError):  # the minute loop logs it
            run_with(database, broken)
        self.assertEqual(database.statements[4][1][0], [TOKEN, OTHER[0]])


if __name__ == "__main__":
    unittest.main()
