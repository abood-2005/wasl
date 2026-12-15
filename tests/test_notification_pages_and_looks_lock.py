"""Two background-safety rules:

- A tapped notification opens only the app pages Mooda's server sends
  (mobile/src/notifications/push-notifications.tsx ALLOWED_PAGES); every page the server
  builds must be on that list, or its notifications would open nothing.
- The product looks job runs in one process at a time (backend/database.py only_one), so
  the API and the worker can't both pay Voyage for the same photos.
"""

import re
import unittest
from pathlib import Path
from unittest import mock

import psycopg

from backend import database, looks

ROOT = Path(__file__).resolve().parent.parent
APP_FILE = ROOT / "mobile/src/notifications/push-notifications.tsx"


def allowed_pages() -> list[re.Pattern]:
    """The app's ALLOWED_PAGES, read from the TypeScript as Python patterns."""
    text = APP_FILE.read_text(encoding="utf-8")
    block = text[text.index("const ALLOWED_PAGES = [") : text.index("];", text.index("ALLOWED"))]
    sources = re.findall(r"^\s*/(.+)/,$", block, re.M)
    return [re.compile(source.replace("\\/", "/")) for source in sources]


def allowed(url: str) -> bool:
    return any(page.search(url) for page in allowed_pages())


STORE = "3f2b1c9e-1d2a-4b5c-9e8f-0a1b2c3d4e5f"


class NotificationPageTests(unittest.TestCase):
    def test_the_list_is_read(self):
        self.assertEqual(len(allowed_pages()), 4)

    def test_every_page_the_server_sends_is_allowed(self):
        from backend import admin_announcements

        for url in (
            "/",
            "/cart",
            admin_announcements.FLASH_SALE_URL,
            f"/store/{STORE}",
            f"/product/{STORE}",
            "/event/a1b2c3d4e5f60718293a4b5c6d7e8f90",
            f"/order/{STORE}-ORD-1050",
        ):
            with self.subTest(url=url):
                self.assertTrue(allowed(url))

    def test_the_server_builds_only_these_kinds_of_page(self):
        # A new kind of page in a notification needs adding to the app's list (and a new
        # app build) first: this fails when the server starts sending one.
        kinds = set()
        for name in ("push.py", "admin_announcements.py", "cart_reminders.py"):
            text = (ROOT / "backend" / name).read_text(encoding="utf-8")
            kinds.update(re.findall(r'f?"/(order|product|store|event|section|cart)\b', text))
        self.assertLessEqual(kinds, {"order", "product", "store", "event", "section", "cart"})

    def test_anything_else_opens_nothing(self):
        for url in (
            "/sign-in",
            "/checkout",
            "/addresses",
            "/order/x?pay=1",
            "/product/../checkout",
            "//evil.example",
            "https://evil.example",
            "/product/a/b",
            "/section/anything",
            "/cart?x=1",
            "/product/",
        ):
            with self.subTest(url=url):
                self.assertFalse(allowed(url))


class OnlyOneTests(unittest.TestCase):
    def connection(self, got):
        connection = mock.Mock()
        connection.execute.return_value.fetchone.return_value = (got,)
        return connection

    def test_the_lock_holder_runs_and_the_lock_goes_with_the_connection(self):
        connection = self.connection(True)
        with (
            mock.patch.dict("os.environ", {"DATABASE_URL": "postgresql://x"}),
            mock.patch.object(database.psycopg, "connect", return_value=connection) as connect,
        ):
            with database.only_one("mooda-product-looks") as mine:
                self.assertTrue(mine)
                connection.close.assert_not_called()  # held for the whole block
        connect.assert_called_once_with("postgresql://x", autocommit=True, connect_timeout=5)
        sql, values = connection.execute.call_args.args
        self.assertEqual(sql, "SELECT pg_try_advisory_lock(hashtext(%s))")
        self.assertEqual(values, ("mooda-product-looks",))
        connection.close.assert_called_once()

    def test_another_process_holding_it_means_skip(self):
        connection = self.connection(False)
        with (
            mock.patch.dict("os.environ", {"DATABASE_URL": "postgresql://x"}),
            mock.patch.object(database.psycopg, "connect", return_value=connection),
        ):
            with database.only_one("mooda-product-looks") as mine:
                self.assertFalse(mine)
        connection.close.assert_called_once()

    def test_postgres_away_means_skip(self):
        with (
            mock.patch.dict("os.environ", {"DATABASE_URL": "postgresql://x"}),
            mock.patch.object(
                database.psycopg, "connect", side_effect=psycopg.OperationalError("down")
            ),
        ):
            with database.only_one("mooda-product-looks") as mine:
                self.assertFalse(mine)

    def test_closed_even_when_the_job_fails(self):
        connection = self.connection(True)
        with (
            mock.patch.dict("os.environ", {"DATABASE_URL": "postgresql://x"}),
            mock.patch.object(database.psycopg, "connect", return_value=connection),
        ):
            with self.assertRaises(RuntimeError):
                with database.only_one("mooda-product-looks"):
                    raise RuntimeError("Voyage blew up")
        connection.close.assert_called_once()


class LooksJobTests(unittest.TestCase):
    def run_once(self, mine):
        """One round of the job's loop: the minute's wait passes once, then it stops."""

        class Stop:
            waits = iter([False, True])

            def wait(self, _seconds):
                return next(self.waits)

        class Lock:
            def __enter__(self):
                return mine

            def __exit__(self, *args):
                return False

        loops = []
        with (
            mock.patch.object(looks.threading, "Event", Stop),
            mock.patch.object(
                looks.threading,
                "Thread",
                lambda target, **kwargs: mock.Mock(start=lambda: loops.append(target)),
            ),
            mock.patch.object(looks, "available", return_value=True),
            mock.patch.object(looks, "only_one", return_value=Lock()) as only_one,
            mock.patch.object(looks, "fingerprint_some") as job,
        ):
            looks.start_looks_job()
            (loop,) = loops
            loop()
        return only_one, job

    def test_runs_when_it_holds_the_lock(self):
        only_one, job = self.run_once(True)
        only_one.assert_called_once_with("mooda-product-looks")
        job.assert_called_once()

    def test_skips_when_another_process_holds_it(self):
        _only_one, job = self.run_once(False)
        job.assert_not_called()


if __name__ == "__main__":
    unittest.main()
