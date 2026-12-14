"""Size types: tops, trousers, shoes or no sizes, chosen per category (migration 0068)."""

import unittest

from fastapi import HTTPException
from pydantic import ValidationError

from backend import order_exchanges, stock_alerts
from backend import store_product_sheet as sheet
from backend.store_helpers import (
    SHOE_SIZES,
    StockProblem,
    color_stock,
    pieces_change,
    size_stock,
    sizes_text,
)
from backend.store_products import CreateProductRequest, checked_measurements

CLOTHES = {"Small": 2, "Medium": 0, "Large": 1, "XLarge": 0}
SHOES = {size: 0 for size in SHOE_SIZES} | {"40": 3, "42": 1}
ALL_FIVE = {"length": 70, "width": 40, "chest": 50, "sleeve": 20, "shoulder": 45}


def request(**fields):
    base = {"name": "Item", "sku": "SKU-1", "priceIqd": 1000, "stock": 0, "gender": "men"}
    return CreateProductRequest(**(base | fields))


class SizeStockTests(unittest.TestCase):
    def test_shoe_sizes_in_order(self):
        sent = {size: SHOES[size] for size in reversed(SHOE_SIZES)}
        made = request(stock=4, sizeStock=sent)
        self.assertEqual(list(made.sizeStock), list(SHOE_SIZES))
        self.assertEqual(made.sizeStock["40"], 3)

    def test_every_size_of_one_kind(self):
        for sizes in ({"Small": 1}, {**CLOTHES, "40": 0}, {**SHOES, "47": 0}):
            with self.assertRaises(ValidationError):
                request(stock=sum(sizes.values()), sizeStock=sizes)

    def test_colours_take_the_products_sizes(self):
        made = request(
            stock=4,
            sizeStock=SHOES,
            colorStock=[{"color": "Black", "stock": 4, "sizeStock": SHOES}],
        )
        self.assertEqual(made.colorStock[0].sizeStock["42"], 1)
        with self.assertRaises(ValidationError):
            request(
                stock=4,
                sizeStock=SHOES,
                colorStock=[{"color": "Black", "stock": 3, "sizeStock": CLOTHES}],
            )


class MeasurementTests(unittest.TestCase):
    def test_tops_keep_four(self):
        saved = checked_measurements(CLOTHES, {"Small": ALL_FIVE, "Large": ALL_FIVE}, "tops")
        self.assertEqual(saved["Small"], {"length": 70, "chest": 50, "sleeve": 20, "shoulder": 45})
        self.assertIsNone(saved["Medium"])

    def test_trousers_need_length_and_waist(self):
        given = {"Small": {"length": 100, "width": 38}, "Large": {"length": 104}}
        with self.assertRaisesRegex(ValueError, "measurements of Large"):
            checked_measurements(CLOTHES, given, "trousers")
        given["Large"]["width"] = 42
        saved = checked_measurements(CLOTHES, given, "trousers")
        self.assertEqual(saved["Large"], {"length": 104, "width": 42})

    def test_shoes_have_none(self):
        self.assertIsNone(checked_measurements(SHOES, {"Small": ALL_FIVE}, "shoes"))

    def test_sizes_must_suit_the_category(self):
        with self.assertRaisesRegex(ValueError, "35 to 46"):
            checked_measurements(CLOTHES, {"Small": ALL_FIVE, "Large": ALL_FIVE}, "shoes")
        with self.assertRaisesRegex(ValueError, "Small to XLarge"):
            checked_measurements(SHOES, None, "tops")

    def test_a_kept_product_isnt_checked_again(self):
        saved = checked_measurements(
            CLOTHES, {"Small": ALL_FIVE, "Large": ALL_FIVE}, "shoes", check_sizes=False
        )
        self.assertEqual(saved["Small"], ALL_FIVE)

    def test_no_category_needs_all_five(self):
        with self.assertRaises(ValueError):
            checked_measurements(CLOTHES, {"Small": {"length": 1}, "Large": ALL_FIVE}, None)
        self.assertEqual(
            checked_measurements(CLOTHES, {"Small": ALL_FIVE, "Large": ALL_FIVE}, "none")["Small"],
            ALL_FIVE,
        )


class StockTests(unittest.TestCase):
    def test_shoe_stock_is_valid(self):
        self.assertEqual(size_stock({"sizeStock": SHOES}), SHOES)
        self.assertTrue(sizes_text(SHOES).startswith("35 0, 36 0"))
        with self.assertRaises(HTTPException):
            size_stock({"sizeStock": {**CLOTHES, "40": 1}})

    def test_colours_match_the_products_sizes(self):
        product = {
            "stock": 4,
            "sizeStock": SHOES,
            "colorStock": [{"color": "Black", "stock": 4, "sizeStock": SHOES}],
        }
        self.assertEqual(len(color_stock(product)), 1)
        product["colorStock"][0]["sizeStock"] = CLOTHES
        product["colorStock"][0]["stock"] = 3
        with self.assertRaises(HTTPException):
            color_stock(product)

    def test_taking_a_shoe_size(self):
        product = {"stock": 4, "sizeStock": SHOES}
        self.assertEqual(pieces_change(product, "40", None, -1)["sizeStock"]["40"], 2)
        with self.assertRaises(StockProblem) as caught:
            pieces_change(product, "Large", None, -1)
        self.assertEqual(caught.exception.kind, "unknown_size")

    def test_exchange_choices(self):
        self.assertEqual(
            order_exchanges.choices({"stock": 4, "sizeStock": SHOES}), [("40", None), ("42", None)]
        )

    def test_notify_me_needs_a_real_size(self):
        data = {"sizeStock": SHOES}
        self.assertTrue(stock_alerts.has_piece(data, "", "41"))
        self.assertFalse(stock_alerts.has_piece(data, "", "Large"))


class SheetTests(unittest.TestCase):
    CATEGORIES = [
        ("shoes", "Shoes", "أحذية", "shoes"),
        ("trousers", "Trousers", "بناطيل", "trousers"),
    ]

    def read(self, rows):
        titles = [title for _key, title in sheet.COLUMNS]
        cells = [(1, titles)] + [(number, row) for number, row in enumerate(rows, start=2)]
        types = {row[0]: row[3] for row in self.CATEGORIES}
        return sheet.read_products(cells, sheet.category_lookup(self.CATEGORIES), types)

    def test_shoes(self):
        products, errors = self.read(
            [
                ["SH-1", "Sneaker", 40000, "Men", "Shoes", "", "", 40, 3],
                ["SH-1", "", "", "", "", "", "", "42", 1],
            ]
        )
        self.assertEqual(errors, [])
        self.assertEqual(products[0]["request"].sizeStock["40"], 3)
        self.assertIsNone(products[0]["measurements"])

    def test_one_kind_of_size(self):
        _products, errors = self.read(
            [
                ["SH-1", "Sneaker", 40000, "Men", "Shoes", "", "", 40, 3],
                ["SH-1", "", "", "", "", "", "", "Large", 1],
            ]
        )
        self.assertIn("not both", errors[0]["message"])

    def test_trousers_with_length_and_waist(self):
        products, errors = self.read(
            [["TR-1", "Jeans", 30000, "Men", "Trousers", "", "", "Medium", 2, 104, 40]]
        )
        self.assertEqual(errors, [])
        self.assertEqual(products[0]["measurements"]["Medium"], {"length": 104, "width": 40})

    def test_shoe_sizes_in_a_clothes_category(self):
        _products, errors = self.read([["TR-1", "Jeans", 30000, "Men", "Trousers", "", "", 40, 2]])
        self.assertIn("Small to XLarge", errors[0]["message"])


if __name__ == "__main__":
    unittest.main()
