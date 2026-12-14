"""Bundle deals (backend/bundle_deals.py, store_bundle_deals.py)."""

import unittest
from datetime import date
from unittest import mock

from fastapi.testclient import TestClient

from backend import bundle_deals, customer_stores, store_bundle_deals
from backend.auth import require_ready_store
from backend.main import app

TODAY = date(2026, 12, 14)
ALL = {"id": "all", "minPieces": 2, "percent": 10, "productIds": None, "endsOn": None}
SHOES = {"id": "shoes", "minPieces": 3, "percent": 20, "productIds": ["s1", "s2"], "endsOn": None}


def line(product_id, price, quantity, flash=False):
    found = {"productId": product_id, "priceIqd": price, "quantity": quantity}
    if flash:
        found["flashSale"] = True
    return found


class RunningTests(unittest.TestCase):
    def test_on_and_days(self):
        deal = {"id": "d", "on": True, "minPieces": 2, "percent": 10, "productIds": None}
        self.assertTrue(bundle_deals.running(deal, TODAY))
        self.assertFalse(bundle_deals.running({**deal, "on": False}, TODAY))
        self.assertFalse(bundle_deals.running({**deal, "startsOn": "2026-12-15"}, TODAY))
        self.assertFalse(bundle_deals.running({**deal, "endsOn": "2026-12-13"}, TODAY))
        self.assertTrue(bundle_deals.running({**deal, "endsOn": "2026-12-14"}, TODAY))

    def test_deals_now(self):
        deals = [
            {"id": "a", "on": True, "minPieces": 2, "percent": 10, "productIds": None},
            {"id": "b", "on": False, "minPieces": 2, "percent": 10, "productIds": None},
        ]
        self.assertEqual([deal["id"] for deal in bundle_deals.deals_now(deals, TODAY)], ["a"])
        self.assertEqual(bundle_deals.deals_now(None, TODAY), [])


class AppStoreTests(unittest.TestCase):
    def test_store_shows_running_deals(self):
        deals = [
            {"id": "a", "on": True, "minPieces": 2, "percent": 10, "productIds": None},
            {"id": "b", "on": False, "minPieces": 3, "percent": 20, "productIds": None},
        ]
        row = ("s1", "Rose", {"deliveryFeeIqd": 5000}, False, None, None, 0, None, deals)
        shown = customer_stores.store_json(row)["bundleDeals"]
        self.assertEqual([deal["id"] for deal in shown], ["a"])
        self.assertNotIn("on", shown[0])


class DiscountTests(unittest.TestCase):
    def test_reached_across_sizes_and_products(self):
        reached = bundle_deals.bundle_discounts([line("p1", 10000, 1), line("p2", 15000, 1)], [ALL])
        self.assertEqual(len(reached), 1)
        self.assertEqual((reached[0]["pieces"], reached[0]["discountIqd"]), (2, 2500))

    def test_not_enough_pieces(self):
        self.assertEqual(bundle_deals.bundle_discounts([line("p1", 10000, 1)], [ALL]), [])

    def test_each_deal_on_its_own_products(self):
        reached = bundle_deals.bundle_discounts(
            [line("s1", 30000, 2), line("s2", 20000, 1), line("p1", 10000, 2)], [ALL, SHOES]
        )
        found = {each["dealId"]: each["discountIqd"] for each in reached}
        # Shoes: 80,000 × 20%; the rest: 20,000 × 10%.
        self.assertEqual(found, {"shoes": 16000, "all": 2000})

    def test_named_product_leaves_the_all_deal(self):
        # 2 shoes don't reach the shoes deal (3), and don't count for the all-products one.
        reached = bundle_deals.bundle_discounts(
            [line("s1", 30000, 2), line("p1", 10000, 1)], [ALL, SHOES]
        )
        self.assertEqual(reached, [])

    def test_flash_sale_pieces_left_out(self):
        reached = bundle_deals.bundle_discounts(
            [line("p1", 10000, 1), line("p2", 8000, 3, flash=True)], [ALL]
        )
        self.assertEqual(reached, [])

    def test_rounded_down(self):
        reached = bundle_deals.bundle_discounts([line("p1", 9999, 3)], [ALL])
        self.assertEqual(reached[0]["discountIqd"], 2999)


class SellerTests(unittest.TestCase):
    identity = {"store_id": "s1", "role": "Owner", "email": "owner@example.com"}

    def put(self, deals, products=(), before=None):
        app.dependency_overrides[require_ready_store] = lambda: self.identity
        self.addCleanup(app.dependency_overrides.clear)
        with (
            mock.patch.object(store_bundle_deals, "open_database") as database,
            mock.patch.object(store_bundle_deals, "record_store_activity") as activity,
        ):
            cursor = database.return_value.__enter__.return_value.cursor.return_value
            cursor = cursor.__enter__.return_value
            cursor.fetchall.return_value = [(product,) for product in products]
            cursor.fetchone.return_value = (before,)
            answer = TestClient(app).put("/api/store/bundle-deals", json={"deals": deals})
        return answer, activity

    def test_saves_with_new_ids(self):
        answer, activity = self.put([{"minPieces": 2, "percent": 10}])
        self.assertEqual(answer.status_code, 200)
        deal = answer.json()["deals"][0]
        self.assertTrue(deal["id"] and deal["on"])
        self.assertIsNone(deal["productIds"])
        self.assertIn("buy 2, get 10% off, all products", activity.call_args.args[3])

    def test_announced_stays_while_on(self):
        before = [
            {
                "id": "a",
                "on": True,
                "minPieces": 2,
                "percent": 10,
                "productIds": None,
                "announcedOn": "2026-12-14",
            },
            {
                "id": "b",
                "on": True,
                "minPieces": 3,
                "percent": 20,
                "productIds": ["p1"],
                "announcedOn": "2026-12-14",
            },
        ]
        answer = self.put(
            [
                {"id": "a", "minPieces": 2, "percent": 15},
                {"id": "b", "on": False, "minPieces": 3, "percent": 20, "productIds": ["p1"]},
            ],
            ["p1"],
            before,
        )[0]
        a, b = answer.json()["deals"]
        self.assertEqual(a["announcedOn"], "2026-12-14")
        # Turned off: announced again when it is turned back on.
        self.assertNotIn("announcedOn", b)

    def test_limits(self):
        for deal in (
            {"minPieces": 1, "percent": 10},
            {"minPieces": 2, "percent": 60},
            {"minPieces": 2, "percent": 10, "startsOn": "2026-12-20", "endsOn": "2026-12-19"},
            {"minPieces": 2, "percent": 10, "productIds": []},
        ):
            self.assertEqual(self.put([deal])[0].status_code, 422, deal)

    def test_one_deal_per_piece(self):
        two_all = [{"minPieces": 2, "percent": 10}, {"minPieces": 3, "percent": 15}]
        self.assertEqual(self.put(two_all)[0].status_code, 409)
        same_product = [
            {"minPieces": 2, "percent": 10, "productIds": ["p1"]},
            {"minPieces": 3, "percent": 15, "productIds": ["p1", "p2"]},
        ]
        self.assertEqual(self.put(same_product, ["p1", "p2"])[0].status_code, 409)
        # One of them off: fine.
        same_product[0]["on"] = False
        self.assertEqual(self.put(same_product, ["p1", "p2"])[0].status_code, 200)

    def test_deleted_or_other_products_leave_the_deal(self):
        deal = [{"minPieces": 2, "percent": 10, "productIds": ["p1", "other"]}]
        answer = self.put(deal, ["p1"])[0]
        self.assertEqual(answer.status_code, 200)
        self.assertEqual(answer.json()["deals"][0]["productIds"], ["p1"])
        self.assertEqual(self.put(deal, [])[0].status_code, 422)


class MigrationTests(unittest.TestCase):
    def test_column(self):
        with open("migration/versions/0071_bundle_deals.py", encoding="utf-8") as file:
            text = file.read()
        self.assertIn("ADD COLUMN bundle_deals jsonb", text)
        self.assertIn('down_revision = "0070_flash_sales"', text)


if __name__ == "__main__":
    unittest.main()
