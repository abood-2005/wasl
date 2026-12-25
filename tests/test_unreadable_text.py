"""Text that can't be saved (a zero character, half an emoji) is refused with a clear 422, not
an error 500, and a seller's text can't become a formula in the admin's CSV files."""

import json
import re
import shutil
import subprocess
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

import psycopg
from fastapi.testclient import TestClient

from backend import customer_stores
from backend.main import UNREADABLE_TEXT, app

CSV_FILE = Path(__file__).resolve().parents[1] / "frontend/admin/main/money-report-view.js"


def database_raising(error):
    @contextmanager
    def open_database():
        raise error
        yield

    return open_database


class UnreadableTextTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app, raise_server_exceptions=False)

    def search(self, error):
        with mock.patch.object(customer_stores, "open_database", database_raising(error)):
            return self.client.get("/api/customer/stores?query=a%00b")

    def test_a_zero_character_is_refused(self):
        # What psycopg itself raises for one.
        with self.assertRaises(psycopg.DataError) as caught:
            psycopg.adapters.get_dumper(str, psycopg.adapt.PyFormat.TEXT)(str).dump("a\x00b")
        for error in (caught.exception, psycopg.errors.UntranslatableCharacter("\\u0000")):
            answer = self.search(error)
            self.assertEqual(answer.status_code, 422)
            self.assertEqual(answer.json()["detail"], UNREADABLE_TEXT)

    def test_other_database_errors_are_still_errors(self):
        answer = self.search(psycopg.errors.NumericValueOutOfRange("integer out of range"))
        self.assertEqual(answer.status_code, 500)
        self.assertEqual(self.search(psycopg.OperationalError("away")).status_code, 503)

    def test_half_an_emoji_is_refused(self):
        answer = self.client.post(
            "/api/customer/auth/code",
            content=b'{"phone": "\\ud83d"}',
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(answer.status_code, 422)
        self.assertEqual(answer.json()["detail"], UNREADABLE_TEXT)

    def test_an_ordinary_mistake_still_names_the_field(self):
        answer = self.client.post("/api/customer/auth/code", json={"phone": 5})
        self.assertEqual(answer.status_code, 422)
        self.assertEqual(answer.json()["detail"][0]["loc"], ["body", "phone"])


@unittest.skipUnless(shutil.which("node"), "Node.js isn't installed")
class CsvFieldTests(unittest.TestCase):
    def fields(self, values):
        """csvField's answers, from the admin site's own code."""
        source = CSV_FILE.read_text("utf-8")
        function = re.search(r"^export (function csvField\(.*?^\})", source, re.M | re.S).group(1)
        script = f"{function}\nconsole.log(JSON.stringify({json.dumps(values)}.map(csvField)));"
        result = subprocess.run(
            ["node", "-"], input=script, capture_output=True, text=True, encoding="utf-8"
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_no_part_starts_a_formula(self):
        names = ["=1+1", "Shirt;=1+1", ";=1", "a; =1", "a\t=1", "a\n=1", "a;+1", "a;@x"]
        names += [";;-1", 'a;"=1+1;', 'a; ""=1', "\t=1"]
        for name, field in zip(names, self.fields(names), strict=True):
            # Excel may separate columns with a semicolon or a tab instead of a comma.
            for part in re.split(r"[;\t\r\n]", field):
                self.assertNotRegex(part, r'^[\s"]*[=+\-@]', name)

    def test_ordinary_text_and_numbers_stay_the_same(self):
        values = ["T-shirt", "Size 40-42", "قميص؛ أزرق", "A; B", "a=b", 25000, -5, ""]
        self.assertEqual(self.fields(values), [str(value) for value in values])
        self.assertEqual(self.fields(["a,b", 'say "hi"', None]), ['"a,b"', '"say ""hi"""', ""])


if __name__ == "__main__":
    unittest.main()
