"""The looks job moves past a photo Voyage keeps failing on, and the backup scripts keep the
database password out of their command lines."""

import os
import shutil
import subprocess
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

from backend import looks

ROOT = Path(__file__).resolve().parent.parent


class PretendDatabase:
    """Products C (newest), B and A waiting for a fingerprint; the looks saved go in `saved`."""

    def __init__(self):
        self.products = [("s1", "C", "v1"), ("s2", "B", "v1"), ("s1", "A", "v1")]
        self.saved = []

    @contextmanager
    def open(self):
        database = self

        class Cursor:
            result = []

            def execute(self, sql, values):
                if "LIMIT" in sql:
                    self.result = [
                        (store, product, version, "image/jpeg")
                        for store, product, version in database.products
                        if product not in database.saved
                    ]
                elif "SELECT photo_key FROM" in sql:
                    self.result = [("key of " + values[1],)]
                else:
                    database.saved.append(values[1])
                    self.result = []

            def fetchall(self):
                return self.result

            def fetchone(self):
                return self.result[0] if self.result else None

        @contextmanager
        def cursor():
            yield Cursor()

        connection = mock.Mock()
        connection.cursor = cursor
        yield connection


def voyage(images):
    """Voyage fails on B's photo every time and answers for every other photo."""
    data, _ = images[0]
    if data == b"photo of B":
        raise looks.LooksError("Voyage answered 500")
    return [[0.0] * looks.DIMENSIONS], 1000


class LooksJobTests(unittest.TestCase):
    def setUp(self):
        looks._refused.clear()
        looks._failed.clear()
        self.database = PretendDatabase()
        patches = [
            mock.patch.object(looks, "open_database", self.database.open),
            mock.patch.object(looks, "fingerprints", side_effect=voyage),
            # Each product's photo, from R2.
            mock.patch.object(
                looks.photo_store,
                "load",
                side_effect=lambda key: b"photo of " + key.removeprefix("key of ").encode(),
            ),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def run_at(self, seconds):
        with mock.patch.object(looks.time, "monotonic", return_value=seconds):
            return looks.fingerprint_some()

    def test_a_failing_photo_does_not_hold_up_older_ones(self):
        self.assertEqual(self.run_at(1000), 1)  # C saved, B failed, the run stopped.
        self.assertEqual(self.database.saved, ["C"])
        self.assertEqual(self.run_at(1060), 1)  # B waits: A gets its turn.
        self.assertEqual(self.database.saved, ["C", "A"])

    def test_the_failing_photo_is_tried_again_less_and_less_often(self):
        self.run_at(1000)
        self.assertEqual(looks._failed[("s2", "B")][1:], (1, 1000 + 120))
        self.run_at(1000 + 121)
        self.assertEqual(looks._failed[("s2", "B")][1:], (2, 1121 + 240))
        for step in range(10):
            looks._note_failure(("s2", "B"), "v1", 5000)
        self.assertEqual(looks._failed[("s2", "B")][2], 5000 + looks.RETRY_MOST_SECONDS)

    def test_a_new_photo_is_tried_at_once(self):
        self.run_at(1000)
        self.database.products[1] = ("s2", "B", "v2")
        self.assertFalse(looks._waiting(("s2", "B"), "v2", 1001))


@unittest.skipUnless(shutil.which("sh"), "needs a POSIX shell")
class HidePasswordTests(unittest.TestCase):
    def hidden(self, url):
        script = f'. "{(ROOT / "backup" / "receipt.sh").as_posix()}"; hide_password; '
        script += 'printf "%s\\n%s\\n" "$DATABASE_URL" "${PGPASSWORD:-}"'
        result = subprocess.run(
            ["sh", "-c", script],
            env={**os.environ, "DATABASE_URL": url, "PGPASSWORD": ""},
            capture_output=True,
            text=True,
            check=True,
        )
        return result.stdout.splitlines()

    def test_the_password_moves_out_of_the_url(self):
        self.assertEqual(
            self.hidden("postgresql://postgres:Secret123abc@db.internal:5432/railway?sslmode=x"),
            ["postgresql://postgres@db.internal:5432/railway?sslmode=x", "Secret123abc"],
        )

    def test_urls_without_a_plain_password_stay_as_they_are(self):
        for url in ("postgresql://postgres@db:5432/railway", "postgresql://u:a%40b@db/railway"):
            self.assertEqual(self.hidden(url), [url, ""])


if __name__ == "__main__":
    unittest.main()
