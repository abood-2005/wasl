"""The seller site's Activity page filters by dates and times, like the admin site's."""

import os
import unittest
from contextlib import contextmanager
from datetime import datetime
from unittest import mock

from fastapi.testclient import TestClient

from backend import auth, store_activity
from backend.main import app


class StoreActivityDateTests(unittest.TestCase):
    def setUp(self):
        self.queries = []
        queries = self.queries

        @contextmanager
        def database():
            class Cursor:
                def execute(self, sql, values=None):
                    queries.append((sql, values))

                def fetchall(self):
                    return []

            @contextmanager
            def cursor():
                yield Cursor()

            connection = mock.Mock()
            connection.cursor = cursor
            yield connection

        identity = {"store_id": "s1", "email": "o@shop.iq", "role": "Owner"}
        app.dependency_overrides[auth.require_store] = lambda: identity
        app.dependency_overrides[auth.require_ready_store] = lambda: identity
        self.addCleanup(app.dependency_overrides.clear)
        patches = [
            mock.patch.object(store_activity, "open_database", database),
            mock.patch.dict(os.environ, {"ORIGIN_SECRET": ""}),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.client = TestClient(app)

    def get(self, **params):
        return self.client.get("/api/store/activity", params=params)

    def test_dates_are_baghdad_time_and_to_includes_its_minute(self):
        answer = self.get(from_at="2026-11-01T08:00", to_at="2026-11-13T17:30")
        self.assertEqual(answer.status_code, 200)
        sql, values = self.queries[-1]
        self.assertIn("at >= (%s::timestamp AT TIME ZONE 'Asia/Baghdad')", sql)
        self.assertIn("at < (%s::timestamp AT TIME ZONE 'Asia/Baghdad')", sql)
        self.assertEqual(values[0], "s1")
        self.assertEqual(values[1], datetime(2026, 11, 1, 8, 0))
        self.assertEqual(values[2], datetime(2026, 11, 13, 17, 31))

    def test_from_after_to_is_refused(self):
        answer = self.get(from_at="2026-11-13T10:00", to_at="2026-11-01T10:00")
        self.assertEqual(answer.status_code, 422)
        self.assertEqual(self.queries, [])

    def test_a_time_with_an_offset_is_refused(self):
        self.assertEqual(self.get(from_at="2026-11-13T10:00+03:00").status_code, 422)

    def test_no_dates_still_works(self):
        self.assertEqual(self.get().status_code, 200)
        sql, values = self.queries[-1]
        self.assertNotIn("Asia/Baghdad", sql)
        self.assertEqual(values, ("s1", 0))


if __name__ == "__main__":
    unittest.main()
