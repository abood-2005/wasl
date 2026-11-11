"""backend/origin_guard.py: with ORIGIN_SECRET set, only requests carrying it get through."""

import os
import unittest
from unittest import mock

from fastapi.testclient import TestClient

from backend.main import app

SECRET = "test-secret-" + "x" * 30


class OriginGuardTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_without_a_secret_everything_passes(self):
        with mock.patch.dict(os.environ, {"ORIGIN_SECRET": ""}):
            self.assertEqual(self.client.get("/robots.txt").status_code, 200)

    def test_with_a_secret_only_cloudflare_requests_pass(self):
        with mock.patch.dict(os.environ, {"ORIGIN_SECRET": SECRET}):
            refused = self.client.get("/robots.txt")
            self.assertEqual(refused.status_code, 403)
            self.assertEqual(refused.json(), {"detail": "Use https://api.mooda.company."})
            self.assertNotIn(SECRET, refused.text)
            wrong = self.client.get("/robots.txt", headers={"X-Mooda-Origin": "guess"})
            self.assertEqual(wrong.status_code, 403)
            right = self.client.get("/robots.txt", headers={"X-Mooda-Origin": SECRET})
            self.assertEqual(right.status_code, 200)

    def test_health_is_always_answered(self):
        with mock.patch.dict(os.environ, {"ORIGIN_SECRET": SECRET}):
            self.assertEqual(self.client.get("/health").status_code, 200)
            self.assertEqual(self.client.get("/health/database").status_code, 403)


if __name__ == "__main__":
    unittest.main()
