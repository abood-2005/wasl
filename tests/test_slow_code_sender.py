"""A slow or failing code company must not stop the API (backend/customer_auth.py
request_code), with a pretend database and sender: nothing is really sent."""

import threading
import time
import unittest
from contextlib import contextmanager
from unittest import mock

from fastapi import HTTPException
from starlette.requests import Request

from backend import customer_auth

CONNECTIONS = 10


class Pool:
    """The API's database connections: a request that finds none free fails."""

    def __init__(self):
        self.free = threading.BoundedSemaphore(CONNECTIONS)
        self.open_now = 0
        self.saved = []

    @contextmanager
    def open(self):
        if not self.free.acquire(timeout=1):
            raise TimeoutError("No free connection")
        self.open_now += 1
        pool, statements = self, []

        class Cursor:
            def execute(self, sql, values=None):
                statements.append(" ".join(sql.split()))

            def fetchone(self):
                # An account, not blocked; then the phone's own limits: none used yet.
                return (False,) if "blocked_at" in statements[-1] else (0, None, 0)

        class Connection:
            @contextmanager
            def cursor(self):
                yield Cursor()

        try:
            yield Connection()
            pool.saved += statements  # Only a request that didn't fail inside is saved.
        finally:
            self.open_now -= 1
            self.free.release()

    def count(self, start):
        return sum(1 for sql in self.saved if sql.startswith(start))


class SlowSenderTests(unittest.TestCase):
    def setUp(self):
        self.pool = Pool()
        self.go = threading.Event()
        self.addCleanup(self.go.set)
        self.sending = 0
        for name, fake in {
            "open_database": self.pool.open,
            "new_code": mock.Mock(return_value="123456"),
            "check_person": mock.Mock(),
            "send_code": self.slow_send,
            "log_event": mock.Mock(),
        }.items():
            patcher = mock.patch.object(customer_auth, name, fake)
            patcher.start()
            self.addCleanup(patcher.stop)

    def slow_send(self, _phone, _channel, _code):
        self.sending += 1
        self.go.wait(20)

    def ask(self, number=0):
        request = customer_auth.CodeRequest(phone=f"077012345{number:02d}")
        http_request = Request({"type": "http", "headers": [], "client": ("10.0.0.1", 1)})
        return customer_auth.request_code(request, http_request)

    def start(self, count):
        """That many codes being sent, all waiting for the company."""
        threads = [
            threading.Thread(target=self.ask, args=(number,), daemon=True)
            for number in range(count)
        ]
        for thread in threads:
            thread.start()
            self.addCleanup(thread.join, 10)
        end = time.monotonic() + 10
        while self.sending < count and time.monotonic() < end:
            time.sleep(0.01)
        self.assertEqual(self.sending, count)
        return threads

    def test_the_database_is_free_while_codes_are_being_sent(self):
        threads = self.start(CONNECTIONS)
        self.assertEqual(self.pool.open_now, 0)
        with self.pool.open():
            pass  # Another request, such as an order, gets a connection.
        self.go.set()
        for thread in threads:
            thread.join(10)
        self.assertEqual(self.pool.count("INSERT INTO wasl_customer_codes"), CONNECTIONS)

    def test_one_more_than_the_most_is_refused_and_not_counted(self):
        threads = self.start(customer_auth.CODES_AT_ONCE)
        counted = self.pool.count("INSERT INTO wasl_customer_code_requests")
        with self.assertRaises(HTTPException) as caught:
            self.ask(99)
        self.assertEqual(caught.exception.status_code, 429)
        self.assertEqual(self.pool.count("INSERT INTO wasl_customer_code_requests"), counted)
        self.go.set()
        for thread in threads:
            thread.join(10)
        self.assertEqual(self.ask(99)["resendAfterSeconds"], customer_auth.RESEND_SECONDS)

    def test_a_failed_send_counts_and_frees_its_place(self):
        failed = HTTPException(status_code=503, detail="Couldn't send the code.")
        with mock.patch.object(customer_auth, "send_code", side_effect=failed):
            for _ in range(customer_auth.CODES_AT_ONCE + 1):
                with self.assertRaises(HTTPException) as caught:
                    self.ask()
                self.assertEqual(caught.exception.status_code, 503)
        self.assertEqual(
            self.pool.count("INSERT INTO wasl_customer_code_requests"),
            customer_auth.CODES_AT_ONCE + 1,
        )


if __name__ == "__main__":
    unittest.main()
