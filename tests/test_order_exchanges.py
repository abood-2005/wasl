"""Exchange requests (backend/order_exchanges.py): the 3 days after delivery, the sizes and
colours offered, what the request checks, and that the store can't change an order with an
exchange."""

import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

from fastapi import BackgroundTasks, HTTPException
from pydantic import ValidationError

from backend import customer_orders, order_exchanges, store_orders
from tests.test_admin_moderation import PretendDatabase

NOW = datetime.now(timezone.utc)


def delivered(hours_ago=1, **more):
    return {
        "status": "Delivered",
        "source": "app",
        "deliveredAt": (NOW - timedelta(hours=hours_ago)).isoformat(),
        **more,
    }


class WindowTests(unittest.TestCase):
    def test_three_days_after_delivery(self):
        until = customer_orders.exchange_until(delivered(hours_ago=0))
        self.assertAlmostEqual((until - NOW).total_seconds(), 3 * 86400, delta=5)

    def test_only_delivered_app_orders(self):
        self.assertIsNone(customer_orders.exchange_until({**delivered(), "status": "Confirmed"}))
        self.assertIsNone(customer_orders.exchange_until({**delivered(), "source": "seller"}))
        self.assertIsNone(customer_orders.exchange_until({"status": "Delivered", "source": "app"}))

    def test_after_three_days_it_is_closed(self):
        with self.assertRaises(HTTPException) as caught:
            order_exchanges.check_can_ask(delivered(hours_ago=73))
        self.assertEqual(caught.exception.detail["code"], "exchange_closed")

    def test_one_exchange_at_a_time(self):
        for state in ("requested", "accepted"):
            with self.assertRaises(HTTPException) as caught:
                order_exchanges.check_can_ask(delivered(exchange={"status": state}))
            self.assertEqual(caught.exception.detail["code"], "exchange_exists")
        for state in ("declined", "cancelled"):
            order_exchanges.check_can_ask(delivered(exchange={"status": state}))

    def test_the_app_gets_the_last_moment(self):
        order = customer_orders.order_json(("s1", "Rose", False, None, "ORD-1", delivered()))
        self.assertIsNotNone(order["exchangeUntil"])
        self.assertIsNone(order["exchange"])


class ChoicesTests(unittest.TestCase):
    def test_sizes_and_colours_in_stock(self):
        product = {
            "stock": 3,
            "sizeStock": {"Small": 0, "Medium": 1, "Large": 2, "XLarge": 0},
            "colorStock": [
                {"color": "Black", "stock": 2, "sizeStock": {"Small": 0, "Medium": 0, "Large": 2, "XLarge": 0}},
                {"color": "White", "stock": 1, "sizeStock": {"Small": 0, "Medium": 1, "Large": 0, "XLarge": 0}},
            ],
        }  # fmt: skip
        self.assertEqual(
            order_exchanges.choices(product), [("Large", "Black"), ("Medium", "White")]
        )

    def test_a_product_with_sizes_only(self):
        product = {"stock": 2, "sizeStock": {"Small": 2, "Medium": 0, "Large": 0, "XLarge": 0}}
        self.assertEqual(order_exchanges.choices(product), [("Small", None)])

    def test_texts(self):
        self.assertEqual(order_exchanges.choice_text("Large", "Black"), "Black, size Large")
        self.assertEqual(order_exchanges.choice_text(None, None), "one size")
        item = {
            "quantity": 1, "name": "T-shirt", "fromSize": "Medium", "fromColor": "Black",
            "toSize": "Large", "toColor": "Black",
        }  # fmt: skip
        self.assertEqual(
            order_exchanges.items_text([item]),
            "1 × T-shirt: Black, size Medium → Black, size Large",
        )


class RequestTests(unittest.TestCase):
    def test_sizes_are_checked(self):
        with self.assertRaises(ValidationError):
            order_exchanges.ExchangeItem(line=1, quantity=1, size="Huge")
        with self.assertRaises(ValidationError):
            order_exchanges.ExchangeRequest(items=[])
        order_exchanges.ExchangeRequest(items=[{"line": 1, "quantity": 2, "size": "Large"}])


class StoreStatusTests(unittest.TestCase):
    def change(self, exchange, to="With courier"):
        order = delivered(exchange={"status": exchange})
        database = PretendDatabase(one=[("s1",), (order, "c1", None)])
        with mock.patch.object(store_orders, "open_database", database.open):
            with self.assertRaises(HTTPException) as caught:
                store_orders.update_store_order_status(
                    "ORD-1",
                    store_orders.UpdateStoreOrderStatusRequest(status=to),
                    BackgroundTasks(),
                    identity={"store_id": "s1"},
                )
        return caught.exception

    def test_answer_the_request_first(self):
        error = self.change("requested")
        self.assertEqual(error.status_code, 409)
        self.assertIn("accept or decline it first", error.detail)

    def test_an_exchanged_order_keeps_its_status(self):
        self.assertIn("was exchanged", self.change("accepted", to="Cancelled").detail)


if __name__ == "__main__":
    unittest.main()
