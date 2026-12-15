"""A store's own link and the page it opens (backend/store_links.py)."""

import base64
import hashlib
import os
import unittest
from contextlib import contextmanager
from unittest import mock

from fastapi import HTTPException
from psycopg.errors import UniqueViolation
from pydantic import ValidationError
from starlette.requests import Request

from backend import customer_stores, store_links

IDENTITY = {"store_id": "s1", "email": "owner@sunny.iq", "role": "Owner"}
STORE_ID = "2f1c0d4e-1111-4222-8333-944455556666"


def request(agent: str = "", host: str = "api.mooda.company") -> Request:
    headers = [(b"host", host.encode()), (b"user-agent", agent.encode())]
    return Request({"type": "http", "method": "GET", "path": "/", "headers": headers})


class Database:
    """Answers fetchone() in order, and the old-links question from `old` (code: store id);
    an UPDATE whose code is in `taken` fails as taken."""

    def __init__(self, rows=(), taken=(), old=None):
        self.rows = list(rows)
        self.taken = set(taken)
        self.old = old or {}
        self.statements = []

    @contextmanager
    def open(self):
        database = self

        class Cursor:
            def execute(self, sql, values=None):
                database.statements.append((" ".join(sql.split()), values))
                if sql.startswith("UPDATE") and values[0] in database.taken:
                    raise UniqueViolation("taken")

            def fetchone(self):
                sql, values = database.statements[-1]
                if sql.startswith("SELECT store_id FROM wasl_store_old_links"):
                    store = database.old.get(values[0])
                    return (store,) if store else None
                return database.rows.pop(0)

        class Connection:
            @contextmanager
            def cursor(self):
                yield Cursor()

            @contextmanager
            def transaction(self):
                yield

        yield Connection()

    def updates(self):
        return [values[0] for sql, values in self.statements if sql.startswith("UPDATE")]

    def inserts(self):
        return [values for sql, values in self.statements if sql.startswith("INSERT")]


class CodeTests(unittest.TestCase):
    def test_a_code_from_the_store_name(self):
        self.assertEqual(store_links.name_code("Sunny Store!"), "sunny-store")
        self.assertEqual(store_links.name_code("  --Zara__Kids 2--"), "zara-kids-2")

    def test_no_code_from_an_arabic_or_short_name(self):
        self.assertEqual(store_links.name_code("متجر الشمس"), "")
        self.assertEqual(store_links.name_code("Ab!"), "")

    def test_choices_are_all_valid(self):
        for name in ("Sunny Store", "متجر", "x" * 80):
            for code in store_links.code_choices(name):
                self.assertTrue(store_links.valid_code(code), code)

    def test_the_request_rules(self):
        self.assertEqual(store_links.ShareLinkRequest(code=" Sunny-Store ").code, "sunny-store")
        for code in ("ab", "a--b", "-abc", "abc-", "sunny store", "متجر", "a" * 31):
            with self.assertRaises(ValidationError, msg=code):
                store_links.ShareLinkRequest(code=code)


class ReadTests(unittest.TestCase):
    def read(self, database):
        with mock.patch.object(store_links, "open_database", database.open):
            return store_links.read_share_link(request(), identity=IDENTITY)

    def test_the_first_time_it_takes_the_store_name(self):
        database = Database(rows=[("Sunny Store", None)])
        result = self.read(database)
        self.assertEqual(database.updates(), ["sunny-store"])
        self.assertEqual(result["url"], "https://api.mooda.company/s/sunny-store")
        self.assertEqual(result["storeName"], "Sunny Store")
        self.assertIn("<svg", result["qrSvg"])

    def test_another_stores_old_name_is_not_taken(self):
        database = Database(rows=[("Sunny Store", None)], old={"sunny-store": "s2"})
        result = self.read(database)
        self.assertEqual(len(database.updates()), 1)
        self.assertNotEqual(result["code"], "sunny-store")

    def test_a_taken_name_gets_three_more_letters(self):
        database = Database(rows=[("Sunny Store", None)], taken={"sunny-store"})
        result = self.read(database)
        self.assertEqual(len(database.updates()), 2)
        self.assertRegex(result["code"], r"^sunny-store-[a-z2-9]{3}$")

    def test_a_saved_code_stays(self):
        database = Database(rows=[("Sunny Store", "sunny")])
        self.assertEqual(self.read(database)["code"], "sunny")
        self.assertEqual(database.updates(), [])

    def test_store_link_base_from_the_settings(self):
        with mock.patch.dict(os.environ, {"STORE_LINK_BASE": "https://mooda.company/"}):
            self.assertEqual(
                store_links.store_link(request(), "sunny"), "https://mooda.company/s/sunny"
            )


class ChangeTests(unittest.TestCase):
    def change(self, database, code):
        body = store_links.ShareLinkRequest(code=code)
        with (
            mock.patch.object(store_links, "open_database", database.open),
            mock.patch.object(store_links, "record_store_activity") as recorded,
        ):
            result = store_links.change_share_link(body, request(), identity=IDENTITY)
        return result, recorded

    def test_a_new_name_keeps_the_old_one(self):
        database = Database(rows=[("Sunny Store", "sunny-store")])
        result, recorded = self.change(database, "sunny")
        self.assertEqual(database.updates(), ["sunny"])
        self.assertEqual(database.inserts(), [("sunny-store", "s1")])
        self.assertEqual(result["url"], "https://api.mooda.company/s/sunny")
        recorded.assert_called_once()

    def test_another_stores_old_name(self):
        database = Database(rows=[("Sunny Store", "sunny-store")], old={"zara": "s2"})
        with self.assertRaises(HTTPException) as caught:
            self.change(database, "zara")
        self.assertEqual(caught.exception.status_code, 409)
        self.assertEqual(database.updates(), [])

    def test_its_own_old_name_back(self):
        database = Database(rows=[("Sunny Store", "sunny")], old={"sunny-store": "s1"})
        self.change(database, "sunny-store")
        self.assertEqual(database.updates(), ["sunny-store"])

    def test_another_stores_name(self):
        database = Database(rows=[("Sunny Store", "sunny-store")], taken={"zara"})
        with self.assertRaises(HTTPException) as caught:
            self.change(database, "zara")
        self.assertEqual(caught.exception.status_code, 409)

    def test_the_same_name_changes_nothing(self):
        database = Database(rows=[("Sunny Store", "sunny")])
        _, recorded = self.change(database, "sunny")
        self.assertEqual(database.updates(), [])
        recorded.assert_not_called()


class PageTests(unittest.TestCase):
    def page(self, code="sunny", agent="", row=(STORE_ID, "Sunny <b>", True, "v3")):
        database = Database(rows=[row])
        with mock.patch.object(store_links, "open_database", database.open):
            response = store_links.store_link_page(code, request(agent))
        return response, response.body.decode(), database

    def test_android_opens_the_app_or_google_play(self):
        response, body, _ = self.page(agent="Mozilla/5.0 (Linux; Android 14)")
        self.assertEqual(response.status_code, 200)
        self.assertIn(
            f"intent://store/{STORE_ID}?from=link#Intent;scheme=mooda;package=company.mooda.app;",
            body,
        )
        self.assertIn("S.browser_fallback_url=https%3A%2F%2Fplay.google.com", body)
        # Google Play keeps the store for the app's first open (install referrer).
        self.assertIn(f"&amp;referrer=store%3D{STORE_ID}", body)
        self.assertIn(f"%26referrer%3Dstore%253D{STORE_ID};end", body)
        self.assertNotIn("App Store", body)

    def test_iphone_opens_the_app_or_the_app_store(self):
        agent = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) Instagram"
        with mock.patch.dict(os.environ, {"APP_STORE_URL": "https://apps.apple.com/app/id1"}):
            _, body, _ = self.page(agent=agent)
        self.assertIn(f'href="mooda://store/{STORE_ID}?from=link"', body)
        self.assertIn("https://apps.apple.com/app/id1", body)
        self.assertNotIn("play.google.com", body)

    def test_no_app_store_button_before_the_app_is_there(self):
        with mock.patch.dict(os.environ, {"APP_STORE_URL": ""}):
            _, body, _ = self.page(agent="Mozilla/5.0 (iPhone)")
        self.assertNotIn("App Store", body)

    def test_the_name_is_escaped_and_the_photo_shown(self):
        _, body, _ = self.page()
        self.assertIn("Sunny &lt;b&gt;", body)
        self.assertNotIn("Sunny <b>", body)
        self.assertIn(f'src="/api/customer/stores/{STORE_ID}/photo?v=v3"', body)
        self.assertIn(
            f'content="https://api.mooda.company/api/customer/stores/{STORE_ID}/photo?v=v3"', body
        )

    def test_the_style_is_allowed_and_nothing_else(self):
        response, _, _ = self.page()
        digest = hashlib.sha256(store_links.PAGE_STYLE.encode()).digest()
        csp = response.headers["content-security-policy"]
        self.assertIn(f"'sha256-{base64.b64encode(digest).decode()}'", csp)
        self.assertIn("default-src 'none'", csp)
        self.assertNotIn("script-src", csp)

    def test_by_code_or_by_store_id(self):
        _, _, database = self.page(code="Sunny")
        sql, values = database.statements[0]
        self.assertIn("share_code = %s OR id = (SELECT store_id FROM wasl_store_old_links", sql)
        self.assertEqual(values, ("sunny", "sunny"))
        _, _, database = self.page(code=STORE_ID)
        self.assertIn("WHERE id = %s", database.statements[0][0])

    def test_an_unknown_store(self):
        response, body, _ = self.page(row=None)
        self.assertEqual(response.status_code, 404)
        self.assertIn("isn't on Mooda", body)
        self.assertEqual(response.headers["cache-control"], "no-store")


class AppStoreTests(unittest.TestCase):
    def test_the_store_has_its_share_url(self):
        database = Database(rows=[("sunny",)])
        with (
            mock.patch.object(customer_stores, "open_database", database.open),
            mock.patch.object(customer_stores, "find_store"),
            mock.patch.object(customer_stores, "store_json", return_value={"id": STORE_ID}),
        ):
            store = customer_stores.get_store(STORE_ID, request())
        self.assertEqual(store["shareUrl"], "https://api.mooda.company/s/sunny")

    def test_by_id_until_it_has_a_link_name(self):
        database = Database(rows=[(None,)])
        with (
            mock.patch.object(customer_stores, "open_database", database.open),
            mock.patch.object(customer_stores, "find_store"),
            mock.patch.object(customer_stores, "store_json", return_value={"id": STORE_ID}),
        ):
            store = customer_stores.get_store(STORE_ID, request())
        self.assertEqual(store["shareUrl"], f"https://api.mooda.company/s/{STORE_ID}")


if __name__ == "__main__":
    unittest.main()
