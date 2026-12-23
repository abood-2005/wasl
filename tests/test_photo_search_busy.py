"""Photo searches waiting for Voyage must not use up the API's threads (backend/ai_photo.py),
with a pretend, slow Voyage: no database, no key, no cost."""

import importlib.util
import threading
import time
import unittest
from unittest import mock

from fastapi import HTTPException

HAS_ANTHROPIC = importlib.util.find_spec("anthropic") is not None
if HAS_ANTHROPIC:
    from backend import ai, ai_photo, looks
    from tests.test_ai_photo import CUSTOMER, JPEG, VECTOR


@unittest.skipUnless(HAS_ANTHROPIC, "the anthropic package isn't installed")
class PlacesTests(unittest.TestCase):
    def setUp(self):
        self.go = threading.Event()
        self.addCleanup(self.go.set)
        self.asked = []

        def slow_voyage(_images, timeout):
            self.asked.append(timeout)
            self.go.wait(20)
            return [VECTOR], 1

        self.mocks = {}
        for name, fake in {
            "require_ai": mock.Mock(),
            "available": mock.Mock(return_value=True),
            "use_allowance": mock.Mock(return_value=19),
            "give_back": mock.Mock(),
            "fingerprints": mock.Mock(side_effect=slow_voyage),
            "closest_products": mock.Mock(return_value=[]),
        }.items():
            patcher = mock.patch.object(ai_photo, name, fake)
            self.mocks[name] = patcher.start()
            self.addCleanup(patcher.stop)
        ai_photo._searching.clear()
        self.addCleanup(ai_photo._searching.clear)

    def search(self, who):
        request = ai_photo.PhotoRequest(image=JPEG, language="en")
        return ai_photo.search_by_photo(request, {**CUSTOMER, "id": who})

    def start(self, who):
        """A search left waiting for Voyage."""
        before = len(self.asked)
        thread = threading.Thread(target=self.search, args=(who,), daemon=True)
        thread.start()
        self.addCleanup(thread.join, 10)
        end = time.monotonic() + 10
        while len(self.asked) == before and time.monotonic() < end:
            time.sleep(0.01)
        self.assertEqual(len(self.asked), before + 1)
        return thread

    def assert_busy(self, who):
        used = self.mocks["use_allowance"].call_count
        with self.assertRaises(HTTPException) as caught:
            self.search(who)
        self.assertEqual(caught.exception.status_code, 503)
        self.assertEqual(caught.exception.detail["code"], "ai_unavailable")
        # A refused search isn't one of the day's photos.
        self.assertEqual(self.mocks["use_allowance"].call_count, used)

    def finish(self, *threads):
        self.go.set()
        for thread in threads:
            thread.join(10)
        self.assertEqual(ai_photo._searching, set())

    def test_one_search_at_a_time_for_each_customer(self):
        first = self.start("c1")
        self.assert_busy("c1")
        second = self.start("c2")
        self.finish(first, second)
        self.assertEqual(self.search("c1")["photosLeft"], 19)

    def test_the_most_searches_for_everyone(self):
        with mock.patch.dict("os.environ", {"AI_PHOTOS_AT_ONCE": "2"}):
            waiting = [self.start("c1"), self.start("c2")]
            self.assert_busy("c3")
            self.finish(*waiting)
            self.assertEqual(self.search("c3")["photosLeft"], 19)

    def test_eight_unless_railway_says_otherwise(self):
        for value, most in (("", 8), ("many", 8), ("12", 12), ("0", 1)):
            with mock.patch.dict("os.environ", {"AI_PHOTOS_AT_ONCE": value}):
                self.assertEqual(ai.photos_at_once(), most)

    def test_a_failed_search_frees_the_place(self):
        self.mocks["fingerprints"].side_effect = looks.LooksError("No answer from Voyage")
        with self.assertRaises(HTTPException):
            self.search("c1")
        self.assertEqual(ai_photo._searching, set())

    def test_a_customer_waits_less_than_the_background_job(self):
        self.go.set()
        self.search("c1")
        self.assertEqual(self.asked, [ai_photo.VOYAGE_SECONDS])
        self.assertLess(ai_photo.VOYAGE_SECONDS, looks.TIMEOUT_SECONDS)

    def test_the_wait_reaches_voyages_request(self):
        for given, used in (({"timeout": 10}, 10), ({}, looks.TIMEOUT_SECONDS)):
            with (
                mock.patch.object(looks, "voyage_key", return_value="key"),
                mock.patch.object(
                    looks.urllib.request, "urlopen", side_effect=TimeoutError
                ) as opened,
                self.assertRaises(looks.LooksError),
            ):
                looks.fingerprints([(b"x", "image/jpeg")], **given)
            self.assertEqual(opened.call_args.kwargs["timeout"], used)


if __name__ == "__main__":
    unittest.main()
