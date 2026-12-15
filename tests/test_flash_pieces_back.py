"""Cancelling an order gives its flash sale pieces back, so one account can't order a whole
limited sale and cancel to end it for everyone; reopening counts them again
(backend/flash_sales.py, backend/store_orders.py, backend/customer_orders.py)."""

import unittest
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from unittest import mock

from fastapi import BackgroundTasks, HTTPException

from backend import customer_orders, flash_sales, store_orders

NOW = datetime.now(timezone.utc)
SOON = NOW + timedelta(hours=3)
PAST = NOW - timedelta(minutes=1)
IDENTITY = {"store_id": "s1", "account_id": "a1", "role": "Owner", "email": "o@shop.iq"}
ORDER = {
    "status": "New",
    "lines": [
        {"productId": "p1", "quantity": 2, "flashSale": True, "flashSaleId": "f1"},
        {"productId": "p1", "quantity": 1, "flashSale": True, "flashSaleId": "f1"},
        {"productId": "p2", "quantity": 4},
    ],
}
# The product while its sale runs, and after the sale sold out (the price came back).
RUNNING = {"priceIqd": 24000, "flashSale": {"id": "f1", "price": 24000, "left": 0}}
SOLD_OUT = {"priceIqd": 30000, "wasPriceIqd": None, "flashSale": None}


class Cursor:
    """Answers fetchone() from a list, in order, and keeps what was run."""

    def __init__(self, answers):
        self.answers = list(answers)
        self.statements = []

    def execute(self, sql, values=None):
        self.statements.append((" ".join(sql.split()), values))

    def fetchone(self):
        return self.answers.pop(0)

    def fetchall(self):
        return []

    def ran(self, words):
        return [values for sql, values in self.statements if words in sql]


def sale(state="running", limit=30, sold=30, ends=SOON, reason=None):
    """lock_order_sale's sale row."""
    return ("p1", state, limit, sold, ends, 30000, None, 24000, reason)


def locked(product, row, deleted_at=None):
    """The answers for one sale: its product id, the product, the sale."""
    return [("p1",), (product, deleted_at), row]


def saved(cursor):
    return [values[0].obj for values in cursor.ran("UPDATE wasl_products SET data")]


class OrderLineTests(unittest.TestCase):
    def test_a_line_bought_at_the_flash_price_keeps_its_sale(self):
        product = {
            "name": "Tshirt",
            "priceIqd": 24000,
            "wasPriceIqd": 30000,
            "stock": 10,
            "flashSale": {"id": "f1", "price": 24000, "endsAt": SOON.isoformat(), "left": 10},
        }
        cursor = Cursor([(product, False, None), ("f1", 30, 20, SOON, 30000, None, 24000)])
        (line,) = customer_orders.take_from_stock(cursor, "s1", {("p1", None, None): 2})
        self.assertEqual((line["flashSale"], line["flashSaleId"]), (True, "f1"))
        self.assertEqual(flash_sales.order_flash_pieces({"lines": [line]}), {"f1": 2})


class GiveBackTests(unittest.TestCase):
    def test_only_lines_bought_at_the_flash_price(self):
        self.assertEqual(flash_sales.order_flash_pieces(ORDER), {"f1": 3})
        self.assertEqual(flash_sales.order_flash_pieces({"lines": [{"flashSale": True}]}), {})

    def test_back_to_a_running_sale(self):
        running = {**RUNNING, "flashSale": {"id": "f1", "price": 24000, "left": 2}}
        cursor = Cursor(locked(running, sale(sold=28)))
        self.assertEqual(flash_sales.give_back_flash_pieces(cursor, "s1", ORDER), {"f1": 3})
        self.assertEqual(cursor.ran("SET sold = %s WHERE"), [(25, "f1")])
        # The app shows 5 left again.
        self.assertEqual(saved(cursor), [{"flashSale": {"id": "f1", "price": 24000, "left": 5}}])
        # Only this store's sale.
        self.assertEqual(cursor.statements[0][1], ("f1", "s1"))

    def test_a_sold_out_sale_runs_again_while_its_time_lasts(self):
        # One account ordered all 30 and cancels: the sale isn't over for everyone else.
        whole = {"lines": [{"quantity": 30, "flashSale": True, "flashSaleId": "f1"}]}
        cursor = Cursor([*locked(SOLD_OUT, sale("ended", reason="all pieces sold")), None])
        self.assertEqual(flash_sales.give_back_flash_pieces(cursor, "s1", whole), {"f1": 30})
        self.assertEqual(cursor.ran("SET state = 'running', sold = %s"), [(0, "f1")])
        (product,) = saved(cursor)
        self.assertEqual((product["priceIqd"], product["wasPriceIqd"]), (24000, 30000))
        self.assertEqual(product["flashSale"]["left"], 30)
        self.assertEqual(product["flashSale"]["endsAt"], SOON.isoformat())

    def test_a_sale_that_is_over_keeps_them(self):
        cases = [
            locked(SOLD_OUT, sale("ended", ends=PAST, reason="all pieces sold")),
            locked(SOLD_OUT, sale("ended", reason="time up")),
            locked(SOLD_OUT, sale("ended", reason="ended by the store")),
            locked(RUNNING, sale(ends=PAST)),
            # The product was deleted, or the seller changed its price since.
            locked(SOLD_OUT, sale("ended", reason="all pieces sold"), deleted_at=NOW),
            locked({**SOLD_OUT, "priceIqd": 28000}, sale("ended", reason="all pieces sold")),
            # The product has a new sale now: it keeps that one.
            [*locked(SOLD_OUT, sale("ended", reason="all pieces sold")), (1,)],
        ]
        for answers in cases:
            cursor = Cursor(answers)
            self.assertEqual(flash_sales.give_back_flash_pieces(cursor, "s1", ORDER), {})
            self.assertEqual(cursor.ran("UPDATE wasl_flash_sales"), [])
            self.assertEqual(saved(cursor), [])

    def test_a_deleted_sale(self):
        cursor = Cursor([None])
        self.assertEqual(flash_sales.give_back_flash_pieces(cursor, "s1", ORDER), {})


class TakeBackTests(unittest.TestCase):
    def test_counted_again(self):
        running = {**RUNNING, "flashSale": {"id": "f1", "price": 24000, "left": 10}}
        cursor = Cursor(locked(running, sale(sold=20)))
        self.assertTrue(flash_sales.take_back_flash_pieces(cursor, "s1", {"f1": 3}))
        self.assertEqual(cursor.ran("SET sold = %s WHERE"), [(23, "f1")])
        self.assertEqual(saved(cursor)[0]["flashSale"]["left"], 7)

    def test_the_last_pieces_end_the_sale_again(self):
        cursor = Cursor(locked(RUNNING, sale(sold=27)))
        self.assertTrue(flash_sales.take_back_flash_pieces(cursor, "s1", {"f1": 3}))
        self.assertEqual(cursor.ran("state = 'ended'"), [(30, "all pieces sold", "f1")])
        self.assertEqual(saved(cursor)[0]["priceIqd"], 30000)

    def test_refused_when_others_bought_them(self):
        cursor = Cursor(locked(RUNNING, sale(sold=29)))
        self.assertFalse(flash_sales.take_back_flash_pieces(cursor, "s1", {"f1": 3}))
        self.assertEqual(cursor.ran("UPDATE wasl_flash_sales"), [])

    def test_an_ended_sale_with_room(self):
        cursor = Cursor(locked(SOLD_OUT, sale("ended", sold=10, reason="time up")))
        self.assertTrue(flash_sales.take_back_flash_pieces(cursor, "s1", {"f1": 3}))
        self.assertEqual(cursor.ran("SET sold = %s WHERE"), [(13, "f1")])
        self.assertEqual(saved(cursor), [])

    def test_what_the_order_gave_back(self):
        self.assertEqual(flash_sales.pieces_back({"flashPiecesBack": {"f1": 3}}), {"f1": 3})
        self.assertEqual(flash_sales.pieces_back({"flashPiecesBack": None}), {})
        self.assertEqual(flash_sales.pieces_back({"flashPiecesBack": {"f1": True}}), {})

    def test_texts(self):
        self.assertEqual(
            flash_sales.flash_pieces_text({"f1": 3}, "given back"),
            "; 3 flash sale pieces given back",
        )
        self.assertEqual(
            flash_sales.flash_pieces_text({"f1": 1}, "counted again"),
            "; 1 flash sale piece counted again",
        )
        self.assertEqual(flash_sales.flash_pieces_text({}, "given back"), "")


class Past(Exception):
    """The update went past what the test looks at."""


class SellerStatusTests(unittest.TestCase):
    """The seller's status change: cancelling gives pieces back, reopening counts them."""

    def change(self, order, status, flash):
        statements = []

        @contextmanager
        def open_database():
            class Cursor:
                last = ""

                def execute(self, sql, values=None):
                    statements.append((" ".join(sql.split()), values))
                    self.last = sql

                def fetchone(self):
                    if "FROM wasl_orders" in self.last:
                        return (dict(order), "c1", None, None)
                    raise Past

            class Connection:
                @contextmanager
                def cursor(self):
                    yield Cursor()

            yield Connection()

        with (
            mock.patch.object(store_orders, "open_database", open_database),
            mock.patch.object(store_orders, "lock_active_store"),
            mock.patch.object(
                store_orders,
                "order_lines",
                return_value=[{"name": "Tshirt", "size": None, "color": None, "quantity": 3}],
            ),
            mock.patch.object(store_orders, "move_line_stock", return_value=True),
            mock.patch.object(store_orders, "settle_order", side_effect=Past),
            flash,
        ):
            try:
                store_orders.update_store_order_status(
                    "R-1",
                    store_orders.UpdateStoreOrderStatusRequest(status=status),
                    BackgroundTasks(),
                    identity=IDENTITY,
                )
            except Past:
                pass
        return [values for sql, values in statements if "UPDATE wasl_orders" in sql]

    def test_cancelling_keeps_what_it_gave_back(self):
        give = mock.patch.object(store_orders, "give_back_flash_pieces", return_value={"f1": 3})
        (update,) = self.change(ORDER, "Cancelled", give)
        self.assertEqual(update[0].obj["flashPiecesBack"], {"f1": 3})

    def test_reopen_refused_when_the_pieces_went_to_others(self):
        order = {**ORDER, "status": "Cancelled", "flashPiecesBack": {"f1": 3}}
        take = mock.patch.object(store_orders, "take_back_flash_pieces", return_value=False)
        with self.assertRaises(HTTPException) as caught:
            self.change(order, "New", take)
        self.assertEqual(caught.exception.status_code, 409)
        self.assertEqual(caught.exception.detail, store_orders.FLASH_PIECES_TAKEN)

    def test_reopen_counts_them_again(self):
        order = {**ORDER, "status": "Cancelled", "flashPiecesBack": {"f1": 3}}
        take = mock.patch.object(store_orders, "take_back_flash_pieces", return_value=True)
        (update,) = self.change(order, "New", take)
        # Counted again: nothing left to give back to the sale.
        self.assertIsNone(update[0].obj["flashPiecesBack"])


if __name__ == "__main__":
    unittest.main()
