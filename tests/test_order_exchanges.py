"""Exchange requests (backend/order_exchanges.py): each store's days after delivery, the
sizes and colours offered, what the request checks, that the store can't change an order with
an exchange, and the admin site's rule (backend/admin_exchanges.py)."""

import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

from fastapi import BackgroundTasks, HTTPException
from pydantic import ValidationError

from backend import admin_exchanges, customer_orders, order_exchanges, store_orders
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
    def test_the_stores_days_after_delivery(self):
        for days in (3, 7):
            until = customer_orders.exchange_until(delivered(hours_ago=0), days)
            self.assertAlmostEqual((until - NOW).total_seconds(), days * 86400, delta=5)

    def test_only_delivered_app_orders(self):
        until = customer_orders.exchange_until
        self.assertIsNone(until({**delivered(), "status": "Confirmed"}, 3))
        self.assertIsNone(until({**delivered(), "source": "seller"}, 3))
        self.assertIsNone(until({"status": "Delivered", "source": "app"}, 3))

    def test_a_store_without_exchanges(self):
        self.assertIsNone(customer_orders.exchange_until(delivered(), None))
        with self.assertRaises(HTTPException) as caught:
            order_exchanges.check_can_ask(delivered(), None)
        self.assertEqual(caught.exception.detail["code"], "exchange_closed")
        self.assertIn("doesn't take exchanges", caught.exception.detail["message"])

    def test_after_the_days_it_is_closed(self):
        with self.assertRaises(HTTPException) as caught:
            order_exchanges.check_can_ask(delivered(hours_ago=73), 3)
        self.assertEqual(caught.exception.detail["code"], "exchange_closed")
        self.assertIn("within 3 days", caught.exception.detail["message"])
        order_exchanges.check_can_ask(delivered(hours_ago=73), 7)

    def test_one_exchange_at_a_time(self):
        for state in ("requested", "accepted"):
            with self.assertRaises(HTTPException) as caught:
                order_exchanges.check_can_ask(delivered(exchange={"status": state}), 3)
            self.assertEqual(caught.exception.detail["code"], "exchange_exists")
        for state in ("declined", "cancelled"):
            order_exchanges.check_can_ask(delivered(exchange={"status": state}), 3)

    def test_the_app_gets_the_last_moment(self):
        order = customer_orders.order_json(("s1", "Rose", False, None, "ORD-1", delivered(), 3))
        self.assertIsNotNone(order["exchangeUntil"])
        self.assertIsNone(order["exchange"])
        order = customer_orders.order_json(("s1", "Rose", False, None, "ORD-1", delivered(), None))
        self.assertIsNone(order["exchangeUntil"])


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
        database = PretendDatabase(one=[("s1",), (order, "c1", None, None)])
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


class AdminRuleTests(unittest.TestCase):
    def test_days_are_1_to_30(self):
        for days in (0, 31, "3", 2.5):
            with self.assertRaises(ValidationError):
                admin_exchanges.ExchangeRuleRequest(allowed=True, days=days)
        admin_exchanges.ExchangeRuleRequest(allowed=False, days=30)

    def test_texts(self):
        self.assertEqual(admin_exchanges.rule_text(False, 3), "takes no exchanges")
        self.assertEqual(
            admin_exchanges.rule_text(True, 1),
            "takes exchange requests within 1 day after delivery",
        )


if __name__ == "__main__":
    unittest.main()
