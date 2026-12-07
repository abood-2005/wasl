"""Home banners: the admin site's checks (backend/admin_banners.py) and what the app gets
(backend/customer_banners.py)."""

import unittest
from contextlib import contextmanager
from unittest import mock

from pydantic import ValidationError

from backend import customer_banners
from backend.admin_banners import BannerRequest
from backend.short_cache import forget_all


def request(**fields):
    return BannerRequest(**{"titleEn": "Eid collection", "titleAr": "تشكيلة العيد", **fields})


class BannerRequestTests(unittest.TestCase):
    def test_opens_nothing_by_default(self):
        banner = request(linkTarget="ignored")
        self.assertEqual(banner.linkKind, "none")
        self.assertIsNone(banner.linkTarget)
        self.assertTrue(banner.shown)

    def test_a_section_must_be_one_the_app_has(self):
        self.assertEqual(request(linkKind="section", linkTarget="sale").linkTarget, "sale")
        with self.assertRaises(ValidationError):
            request(linkKind="section", linkTarget="saved-stores")

    def test_a_link_needs_a_target(self):
        with self.assertRaises(ValidationError):
            request(linkKind="store")

    def test_titles_are_needed(self):
        with self.assertRaises(ValidationError):
            request(titleAr=" ")


class PretendDatabase:
    def __init__(self, rows):
        self.rows = rows
        self.calls = 0

    @contextmanager
    def open(self):
        database = self

        class Cursor:
            def execute(self, sql, values=None):
                database.calls += 1

            def fetchall(self):
                return database.rows

        class Connection:
            @contextmanager
            def cursor(self):
                yield Cursor()

        yield Connection()


class CustomerBannerTests(unittest.TestCase):
    def setUp(self):
        forget_all()

    def tearDown(self):
        forget_all()

    def test_the_app_gets_links_and_photo_addresses(self):
        database = PretendDatabase(
            [
                ("b1", "Eid", "العيد", "store", "s1", "abc"),
                ("b2", "Sale", "تخفيضات", "section", "sale", "def"),
                ("b3", "Hello", "مرحبا", "none", None, "123"),
            ]
        )
        with mock.patch.object(customer_banners, "open_database", database.open):
            items = customer_banners.list_banners()["items"]
            # Kept for a minute: the database is asked once.
            customer_banners.list_banners()
        self.assertEqual(database.calls, 1)
        self.assertEqual([item["url"] for item in items], ["/store/s1", "/section/sale", None])
        self.assertEqual(items[0]["photoUrl"], "/api/customer/banners/b1/photo?v=abc")
        self.assertEqual(items[1]["title"], {"en": "Sale", "ar": "تخفيضات"})


if __name__ == "__main__":
    unittest.main()
