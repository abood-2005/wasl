"""Sale prices: the seller's "price before the sale" and what the app is sent."""

import unittest

from pydantic import ValidationError

from backend.customer_stores import was_price
from backend.store_products import (
    CreateProductRequest,
    UpdateProductRequest,
    describe_product_changes,
)

PRODUCT = {
    "name": "Dress",
    "sku": "D-1",
    "priceIqd": 22000,
    "stock": 3,
    "gender": "women",
}


class SellerTests(unittest.TestCase):
    def test_a_sale_price_more_than_the_price(self):
        request = CreateProductRequest(**PRODUCT, wasPriceIqd=30000)
        self.assertEqual(request.wasPriceIqd, 30000)

    def test_not_on_sale_by_default(self):
        self.assertIsNone(CreateProductRequest(**PRODUCT).wasPriceIqd)

    def test_a_price_before_the_sale_not_more_than_the_price_is_refused(self):
        for was in (22000, 15000):
            with self.assertRaises(ValidationError) as caught:
                CreateProductRequest(**PRODUCT, wasPriceIqd=was)
            self.assertIn("must be more than the price", str(caught.exception))

    def test_an_edit_from_an_older_page_keeps_the_sale(self):
        request = UpdateProductRequest(**PRODUCT, expectedStock=3)
        self.assertNotIn("wasPriceIqd", request.model_fields_set)
        ending = UpdateProductRequest(**PRODUCT, expectedStock=3, wasPriceIqd=None)
        self.assertIn("wasPriceIqd", ending.model_fields_set)

    def test_a_price_over_the_most_is_refused(self):
        product = {**PRODUCT, "priceIqd": 10_000_000}
        self.assertEqual(CreateProductRequest(**product).priceIqd, 10_000_000)
        product["priceIqd"] += 1
        for request, extra in (
            (CreateProductRequest, {}),
            (UpdateProductRequest, {"expectedStock": 3}),
        ):
            with self.assertRaises(ValidationError) as caught:
                request(**product, **extra)
            self.assertIn("at most 10,000,000 IQD", str(caught.exception))

    def test_the_activity_line(self):
        old = {"priceIqd": 30000}
        new = {"priceIqd": 22000, "wasPriceIqd": 30000}
        self.assertEqual(
            describe_product_changes(old, new),
            ["price 30,000 IQD → 22,000 IQD", "sale none → was 30,000 IQD"],
        )


class AppTests(unittest.TestCase):
    def test_on_sale_only_when_the_price_before_is_more(self):
        self.assertEqual(was_price({"wasPriceIqd": 30000}, 22000), 30000)
        # The seller raised the price above it later (a sheet import, an older page).
        self.assertIsNone(was_price({"wasPriceIqd": 30000}, 30000))
        self.assertIsNone(was_price({"wasPriceIqd": None}, 22000))
        self.assertIsNone(was_price({}, 22000))
        self.assertIsNone(was_price({"wasPriceIqd": True}, 0))
        self.assertIsNone(was_price({"wasPriceIqd": "30000"}, 22000))


if __name__ == "__main__":
    unittest.main()
