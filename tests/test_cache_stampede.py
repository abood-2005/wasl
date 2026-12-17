"""The shared answer cache works each answer out once at a time (no cache stampede)."""

import threading
import time
import unittest
from unittest import mock

from backend import short_cache
from backend.short_cache import forget_all, remembered


class StampedeTests(unittest.TestCase):
    def setUp(self):
        forget_all()
        self.addCleanup(forget_all)

    def test_many_at_once_work_it_out_once(self):
        calls = []

        def slow():
            calls.append(1)
            time.sleep(0.2)
            return "answer"

        results = []
        threads = [
            threading.Thread(target=lambda: results.append(remembered("k", 60, slow)))
            for _ in range(20)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(len(calls), 1)
        self.assertEqual(results, ["answer"] * 20)

    def keep_old(self):
        with mock.patch.object(short_cache.time, "monotonic", return_value=100.0):
            remembered("k", 60, lambda: "old")

    def test_while_one_refreshes_the_others_get_the_old_answer(self):
        self.keep_old()
        work_out = mock.Mock(return_value="new")
        short_cache._working["k"].acquire()
        try:
            with mock.patch.object(short_cache.time, "monotonic", return_value=170.0):
                self.assertEqual(remembered("k", 60, work_out), "old")
        finally:
            short_cache._working["k"].release()
        work_out.assert_not_called()

    def test_a_slightly_old_answer_is_refreshed(self):
        self.keep_old()
        with mock.patch.object(short_cache.time, "monotonic", return_value=170.0):
            self.assertEqual(remembered("k", 60, lambda: "new"), "new")
            self.assertEqual(remembered("k", 60, lambda: "newer"), "new")

    def test_a_failed_refresh_gives_the_old_answer(self):
        self.keep_old()

        def broken():
            raise RuntimeError("database down")

        with mock.patch.object(short_cache.time, "monotonic", return_value=170.0):
            with self.assertLogs("wasl", level="WARNING"):
                self.assertEqual(remembered("k", 60, broken), "old")
            # Not kept: the next request tries again.
            self.assertEqual(remembered("k", 60, lambda: "new"), "new")

    def test_a_too_old_answer_is_not_given(self):
        self.keep_old()

        def broken():
            raise RuntimeError("database down")

        with mock.patch.object(short_cache.time, "monotonic", return_value=221.0):
            with self.assertRaises(RuntimeError):
                remembered("k", 60, broken)
            self.assertEqual(remembered("k", 60, lambda: "new"), "new")


if __name__ == "__main__":
    unittest.main()
