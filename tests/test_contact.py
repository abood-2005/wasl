"""GET /api/contact: Mooda's WhatsApp number from SUPPORT_WHATSAPP, as WhatsApp links want it."""

import os
import unittest
from unittest import mock

from fastapi.testclient import TestClient

from backend.main import app


class ContactTests(unittest.TestCase):
    def whatsapp(self, setting):
        with mock.patch.dict(os.environ, {"SUPPORT_WHATSAPP": setting, "ORIGIN_SECRET": ""}):
            answer = TestClient(app).get("/api/contact")
        self.assertEqual(answer.status_code, 200)
        return answer.json()["whatsapp"]

    def test_the_usual_ways_of_writing_a_number(self):
        for setting in ("9647701234567", "+964 770 123 4567", "00964-770-123-4567", "07701234567"):
            self.assertEqual(self.whatsapp(setting), "9647701234567", setting)

    def test_no_number_no_button(self):
        for setting in ("", "support", "123", "+964 770 123 4567 ext 2"):
            self.assertIsNone(self.whatsapp(setting), setting)


if __name__ == "__main__":
    unittest.main()
