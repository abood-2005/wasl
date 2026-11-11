"""Colours (clothes): each colour's stock, and taking or returning pieces of a size and colour."""

import unittest

from fastapi import HTTPException
from pydantic import ValidationError

from backend.customer_stores import colors_json
from backend.store_helpers import StockProblem, color_stock, piece_text, pieces_change
from backend.store_products import CreateProductRequest


def sizes(small=0, medium=0, large=0, xlarge=0):
    return {"Small": small, "Medium": medium, "Large": large, "XLarge": xlarge}


# A shirt in black (1 Small, 2 Medium) and white (3 Large).
SHIRT = {
    "stock": 6,
    "sizeStock": sizes(1, 2, 3),
    "colorStock": [
        {"color": "Black", "stock": 3, "sizeStock": sizes(1, 2)},
        {"color": "White", "stock": 3, "sizeStock": sizes(large=3)},
    ],
}
# A cap in red (2) and blue (0), without sizes.
CAP = {
    "stock": 2,
    "sizeStock": None,
    "colorStock": [
        {"color": "Red", "stock": 2, "sizeStock": None},
        {"color": "Blue", "stock": 0, "sizeStock": None},
    ],
}


class PiecesTests(unittest.TestCase):
    def test_takes_from_the_colour_its_size_and_the_totals(self):
        change = pieces_change(SHIRT, "Medium", "Black", -2)
        self.assertEqual(change["stock"], 4)
        self.assertEqual(change["sizeStock"], sizes(1, 0, 3))
        self.assertEqual(
            change["colorStock"],
            [
                {"color": "Black", "stock": 1, "sizeStock": sizes(1, 0)},
                {"color": "White", "stock": 3, "sizeStock": sizes(large=3)},
            ],
        )
        # The product itself is left as it was.
        self.assertEqual(SHIRT["colorStock"][0]["stock"], 3)

    def test_a_size_another_colour_has_is_not_enough(self):
        # 3 Large in all, but none in black.
        with self.assertRaises(StockProblem) as caught:
            pieces_change(SHIRT, "Large", "Black", -1)
        self.assertEqual((caught.exception.kind, caught.exception.available), ("not_enough", 0))

    def test_without_sizes(self):
        change = pieces_change(CAP, None, "Red", -2)
        self.assertEqual(change["stock"], 0)
        self.assertNotIn("sizeStock", change)
        self.assertEqual(change["colorStock"][0], {"color": "Red", "stock": 0, "sizeStock": None})
        with self.assertRaises(StockProblem) as caught:
            pieces_change(CAP, None, "Blue", -1)
        self.assertEqual(caught.exception.kind, "not_enough")

    def test_returning_pieces(self):
        change = pieces_change(CAP, None, "Blue", 4)
        self.assertEqual(change["stock"], 6)
        self.assertEqual(change["colorStock"][1]["stock"], 4)

    def test_choices_must_match_the_product(self):
        for product, size, color, kind in (
            (SHIRT, "Small", None, "choose_color"),
            (SHIRT, None, "Black", "choose_size"),
            (SHIRT, "Small", "Green", "unknown_color"),
            (CAP, "Small", "Red", "no_sizes"),
            ({"stock": 5, "sizeStock": None}, None, "Red", "no_colors"),
        ):
            with self.subTest(kind=kind), self.assertRaises(StockProblem) as caught:
                pieces_change(product, size, color, -1)
            self.assertEqual(caught.exception.kind, kind)

    def test_plain_products_work_as_before(self):
        self.assertEqual(
            pieces_change({"stock": 5, "sizeStock": None}, None, None, -5), {"stock": 0}
        )

    def test_broken_colours_are_refused(self):
        for broken in (
            [],
            [{"color": "Black", "stock": 1, "sizeStock": None}] * 2,
            [{"color": "Rainbow", "stock": 1, "sizeStock": None}],
            [{"color": "Black", "stock": -1, "sizeStock": None}],
            [{"color": "Black", "stock": True, "sizeStock": None}],
            "Black",
        ):
            with self.subTest(broken=broken), self.assertRaises(HTTPException):
                color_stock({"stock": 1, "sizeStock": None, "colorStock": broken})
        # With sizes, each colour's sizes must add up to its stock.
        with self.assertRaises(HTTPException):
            color_stock(
                {
                    "stock": 2,
                    "sizeStock": sizes(2),
                    "colorStock": [{"color": "Black", "stock": 2, "sizeStock": sizes(1)}],
                }
            )

    def test_piece_text(self):
        line = {"quantity": 2, "name": "Shirt", "size": "Large", "color": "Black"}
        self.assertEqual(piece_text(line), "2 × Shirt (Black, size Large)")
        self.assertEqual(piece_text({**line, "size": None}), "2 × Shirt (Black)")
        self.assertEqual(piece_text({**line, "color": None}), "2 × Shirt (size Large)")
        self.assertEqual(piece_text({"quantity": 1, "name": "Cap", "size": None}), "1 × Cap")


def product(**changes):
    request = {
        "name": "Shirt",
        "sku": "SH-1",
        "priceIqd": 15000,
        "stock": 6,
        "gender": "men",
        "sizeStock": sizes(1, 2, 3),
        "sizeMeasurements": {
            size: {"length": 70, "width": 50, "chest": 100, "sleeve": 20, "shoulder": 45}
            for size in ("Small", "Medium", "Large")
        },
        "colorStock": SHIRT["colorStock"],
    }
    request.update(changes)
    return CreateProductRequest(**request)


class ProductRequestTests(unittest.TestCase):
    def test_a_good_product(self):
        self.assertEqual(len(product().colorStock), 2)
        self.assertIsNone(product(colorStock=None).colorStock)

    def test_totals_must_add_up(self):
        black, white = SHIRT["colorStock"]
        for changes in (
            {"stock": 7},
            {"sizeStock": sizes(2, 1, 3)},
            {"colorStock": [black, {**white, "stock": 4}]},
            {"colorStock": [black, black]},
            {"colorStock": [black, {**white, "sizeStock": None}]},
            {"colorStock": []},
            {"colorStock": [{**black, "color": "Rainbow"}]},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValidationError):
                product(**changes)

    def test_without_sizes(self):
        request = product(
            stock=2,
            sizeStock=None,
            sizeMeasurements=None,
            colorStock=[{"color": "Red", "stock": 2}, {"color": "Blue", "stock": 0}],
        )
        self.assertEqual([entry.color for entry in request.colorStock], ["Red", "Blue"])
        with self.assertRaises(ValidationError):
            product(
                stock=2,
                sizeStock=None,
                sizeMeasurements=None,
                colorStock=[{"color": "Red", "stock": 2, "sizeStock": sizes(2)}],
            )


class AppColoursTests(unittest.TestCase):
    def test_only_colours_in_stock_with_their_photos(self):
        shown = colors_json("s1", "p1", CAP, {"Red": "abc"})
        self.assertEqual(
            shown,
            [
                {
                    "color": "Red",
                    "stock": 2,
                    "sizeStock": None,
                    "photoUrl": "/api/customer/stores/s1/products/p1/colors/Red/photo?v=abc",
                }
            ],
        )
        self.assertIsNone(colors_json("s1", "p1", {"stock": 1}, None))
        self.assertEqual(colors_json("s1", "p1", SHIRT, None)[1]["photoUrl"], None)


if __name__ == "__main__":
    unittest.main()
