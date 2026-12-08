"""Free delivery (backend/free_delivery.py, backend/admin_free_delivery.py): when a store's
offer runs, which orders get it, who pays the courier, and what the admin can set."""

import unittest
from datetime import date

from pydantic import ValidationError

from backend import admin_free_delivery, order_exchanges
from backend.free_delivery import free_delivery_for, offer_now

TODAY = date(2026, 12, 10)


def offer(**more):
    return {
        "on": True,
        "minimumIqd": 50_000,
        "storeSharePercent": 50,
        "startsOn": None,
        "endsOn": None,
        **more,
    }


class OfferNowTests(unittest.TestCase):
    def test_runs_while_on_and_within_its_days(self):
        self.assertEqual(offer_now(offer(), TODAY), {"minimumIqd": 50_000, "endsOn": None})
        both = offer(startsOn="2026-12-10", endsOn="2026-12-10")
        self.assertEqual(offer_now(both, TODAY)["endsOn"], "2026-12-10")

    def test_not_running(self):
        self.assertIsNone(offer_now(None, TODAY))
        self.assertIsNone(offer_now(offer(on=False), TODAY))
        self.assertIsNone(offer_now(offer(startsOn="2026-12-11"), TODAY))
        self.assertIsNone(offer_now(offer(endsOn="2026-12-09"), TODAY))
        self.assertIsNone(offer_now(offer(minimumIqd=0), TODAY))
        self.assertIsNone(offer_now(offer(storeSharePercent=30), TODAY))


class OrderTests(unittest.TestCase):
    def given(self, subtotal=50_000, fee=5_000, *, coupon=False, points=False, **more):
        return free_delivery_for(offer(**more), TODAY, subtotal, fee, coupon=coupon, points=points)

    def test_at_the_minimum_or_more(self):
        self.assertEqual(
            self.given(),
            {
                "feeIqd": 5_000,
                "minimumIqd": 50_000,
                "storeSharePercent": 50,
                "storePaysIqd": 2_500,
                "moodaPaysIqd": 2_500,
            },
        )
        self.assertIsNone(self.given(subtotal=49_999))

    def test_never_with_a_coupon_or_points(self):
        self.assertIsNone(self.given(coupon=True))
        self.assertIsNone(self.given(points=True))

    def test_who_pays(self):
        self.assertEqual(self.given(storeSharePercent=100)["moodaPaysIqd"], 0)
        self.assertEqual(self.given(storeSharePercent=0)["storePaysIqd"], 0)
        self.assertEqual(self.given(fee=5_001, storeSharePercent=50)["moodaPaysIqd"], 2_501)

    def test_no_fee_nothing_to_give(self):
        self.assertIsNone(self.given(fee=0))

    def test_the_exchange_trip_costs_the_couriers_fee(self):
        self.assertEqual(order_exchanges.trip_fee({"deliveryFeeIqd": 4_000}), 4_000)
        free = {"deliveryFeeIqd": 0, "freeDelivery": {"feeIqd": 5_000}}
        self.assertEqual(order_exchanges.trip_fee(free), 5_000)


class AdminTests(unittest.TestCase):
    def test_what_can_be_set(self):
        request = admin_free_delivery.FreeDeliveryRequest
        base = {"on": True, "minimumIqd": 50_000, "storeSharePercent": 0}
        request(**base, startsOn="2026-12-01", endsOn="2026-12-01")
        for wrong in (
            {"minimumIqd": 500},
            {"minimumIqd": "50000"},
            {"storeSharePercent": 25},
            {"startsOn": "2026-12-02", "endsOn": "2026-12-01"},
            {"extra": 1},
        ):
            with self.assertRaises(ValidationError):
                request(**{**base, **wrong})

    def test_texts(self):
        text = admin_free_delivery.offer_text
        self.assertEqual(text(offer(on=False)), "off")
        self.assertEqual(
            text(offer(endsOn="2026-12-31")),
            "on orders of 50,000 IQD or more without a coupon or points"
            " (half each, until 2026-12-31)",
        )


if __name__ == "__main__":
    unittest.main()
