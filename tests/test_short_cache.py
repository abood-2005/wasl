import unittest
from unittest import mock

from backend import short_cache
from backend.short_cache import forget_all, remembered


class RememberedTests(unittest.TestCase):
    def setUp(self):
        forget_all()

    def test_worked_out_once_within_the_period(self):
        calls = []

        def work_out():
            calls.append(1)
            return ["answer"]

        with mock.patch.object(short_cache.time, "monotonic", return_value=100.0):
            self.assertEqual(remembered("k", 60, work_out), ["answer"])
            self.assertEqual(remembered("k", 60, work_out), ["answer"])
        self.assertEqual(len(calls), 1)

    def test_worked_out_again_after_the_period(self):
        answers = iter(["old", "new"])
        with mock.patch.object(short_cache.time, "monotonic", return_value=100.0):
            self.assertEqual(remembered("k", 60, lambda: next(answers)), "old")
        with mock.patch.object(short_cache.time, "monotonic", return_value=161.0):
            self.assertEqual(remembered("k", 60, lambda: next(answers)), "new")

    def test_keys_are_separate(self):
        self.assertEqual(remembered("trending:10", 60, lambda: 10), 10)
        self.assertEqual(remembered("trending:20", 60, lambda: 20), 20)

    def test_an_error_is_not_kept(self):
        def broken():
            raise RuntimeError("database down")

        with self.assertRaises(RuntimeError):
            remembered("k", 60, broken)
        self.assertEqual(remembered("k", 60, lambda: "works"), "works")


if __name__ == "__main__":
    unittest.main()
