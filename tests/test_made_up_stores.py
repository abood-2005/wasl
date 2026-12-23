"""Asking for stores that don't exist must leave nothing in memory (backend/short_cache.py),
with a pretend database."""

import threading
import unittest
from contextlib import contextmanager
from unittest import mock

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from backend import customer_stores, looks, short_cache
from backend.short_cache import forget_all, remembered


@contextmanager
def empty_database():
    cursor = mock.MagicMock()
    cursor.fetchone.return_value = None
    connection = mock.Mock()
    connection.cursor.return_value = mock.MagicMock(
        __enter__=lambda _self: cursor, __exit__=lambda *_args: False
    )
    yield connection


def not_found():
    raise HTTPException(status_code=404, detail="Store not found.")


class MadeUpStoresTests(unittest.TestCase):
    def setUp(self):
        forget_all()
        self.addCleanup(forget_all)

    def test_thousands_of_them_leave_nothing(self):
        with mock.patch.object(customer_stores, "open_database", empty_database):
            for number in range(5_000):
                with self.assertRaises(HTTPException) as caught:
                    customer_stores.list_best_sellers(f"made-up-{number}")
                self.assertEqual(caught.exception.status_code, 404)
        self.assertEqual((short_cache._answers, short_cache._working), ({}, {}))

    def test_many_asking_for_the_same_one_at_once(self):
        errors = []

        def ask():
            try:
                remembered("made-up", 60, not_found)
            except HTTPException as error:
                errors.append(error.status_code)

        threads = [threading.Thread(target=ask) for _ in range(20)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(10)
        self.assertEqual(errors, [404] * 20)
        self.assertEqual(short_cache._working, {})

    def test_a_kept_answer_keeps_its_lock(self):
        # So when it runs out, one request works out the new one, as before.
        remembered("k", 60, lambda: "answer")
        self.assertEqual(list(short_cache._working), ["k"])

    def test_very_long_ids_are_refused(self):
        app = FastAPI()
        app.include_router(customer_stores.router)
        app.include_router(looks.router)
        with (
            mock.patch.object(customer_stores, "open_database", empty_database),
            mock.patch.object(looks, "open_database", empty_database),
        ):
            api = TestClient(app)
            for path in ("stores/{}/best-sellers", "products/{}/looks-like"):
                url = "/api/customer/" + path
                self.assertEqual(api.get(url.format("x" * 65)).status_code, 422)
                # A real id is 36 characters long.
                self.assertNotEqual(api.get(url.format("x" * 36)).status_code, 422)


if __name__ == "__main__":
    unittest.main()
