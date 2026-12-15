"""Changing an order's address to another governorate takes that governorate's delivery fee,
after the customer has seen it (backend/customer_orders.py new_delivery_fee)."""

import unittest

from fastapi import HTTPException

from backend.customer_orders import OrderAddressChange, new_delivery_fee

# Baghdad 5,000 (the default), Basra 7,000, Najaf 5,000.
PROFILE = {"deliveryFeeIqd": 5000, "deliveryFeesByGovernorate": {"basra": 7000}}
BAGHDAD_ORDER = {"deliveryFeeIqd": 5000, "addressDetails": {"governorateId": "baghdad"}}


def to(governorate, expected=None):
    return OrderAddressChange(
        text=f"{governorate}, street 1",
        details={"governorateId": governorate, "street": "street 1"},
        expectedDeliveryFee=expected,
    )


class AddressFeeTests(unittest.TestCase):
    def test_another_fee_is_shown_first(self):
        # Baghdad (5,000) to Basra (7,000): not changed until the customer sees 7,000.
        for expected in (None, 5000):
            with self.assertRaises(HTTPException) as caught:
                new_delivery_fee(BAGHDAD_ORDER, PROFILE, to("basra", expected))
            self.assertEqual(caught.exception.status_code, 409)
            self.assertEqual(caught.exception.detail["code"], "delivery_fee_changed")
            self.assertEqual(caught.exception.detail["deliveryFee"], 7000)

    def test_the_new_fee_once_seen(self):
        change, note = new_delivery_fee(BAGHDAD_ORDER, PROFILE, to("basra", 7000))
        self.assertEqual(change, {"deliveryFeeIqd": 7000})
        self.assertEqual(note, "; delivery fee 5,000 IQD → 7,000 IQD")
        # And back: cheaper is shown first too.
        basra = {"deliveryFeeIqd": 7000, "addressDetails": {"governorateId": "basra"}}
        self.assertEqual(
            new_delivery_fee(basra, PROFILE, to("baghdad", 5000))[0], {"deliveryFeeIqd": 5000}
        )
        with self.assertRaises(HTTPException):
            new_delivery_fee(basra, PROFILE, to("baghdad", 7000))

    def test_same_fee_or_same_governorate_changes_nothing(self):
        self.assertEqual(new_delivery_fee(BAGHDAD_ORDER, PROFILE, to("najaf")), ({}, ""))
        # Same governorate, another street: the order keeps its fee even if the store's fees
        # changed since it was placed.
        cheaper = {"deliveryFeeIqd": 5000, "deliveryFeesByGovernorate": {"baghdad": 3000}}
        self.assertEqual(new_delivery_fee(BAGHDAD_ORDER, cheaper, to("baghdad")), ({}, ""))

    def test_free_delivery_stays_free(self):
        # The customer still pays nothing; the courier's fee Mooda pays follows the address.
        free = {
            "deliveryFeeIqd": 0,
            "addressDetails": {"governorateId": "baghdad"},
            "freeDelivery": {"feeIqd": 5000, "goldTier": True},
        }
        change, note = new_delivery_fee(free, PROFILE, to("basra"))
        self.assertEqual(change, {"freeDelivery": {"feeIqd": 7000, "goldTier": True}})
        self.assertEqual(note, "")

    def test_a_store_without_fees_keeps_the_order_fee(self):
        self.assertEqual(new_delivery_fee(BAGHDAD_ORDER, {}, to("basra")), ({}, ""))


if __name__ == "__main__":
    unittest.main()
