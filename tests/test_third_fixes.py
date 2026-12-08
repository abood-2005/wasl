"""Push batches survive a stranger's or bad token, and "For you" stays fast when one category
fills the list."""

import io
import json
import random
import time
import unittest
import urllib.error
from datetime import datetime, timedelta, timezone
from unittest import mock

from backend import for_you, push
from backend.for_you import CATEGORY_LIMIT, CATEGORY_WINDOW, Candidate, Profile


def message(token: str) -> dict:
    return {"to": token, "title": "t", "body": "b"}


def token(name: str) -> str:
    return f"ExponentPushToken[{name}]"


class PretendExpo:
    """Refuses a request mixing projects (as Expo does), or one holding a "bad" token; answers
    every other request with an ok ticket per message."""

    def __init__(self, projects: dict[str, str]):
        self.projects = projects  # token -> project
        self.delivered: list[str] = []
        self.requests = 0

    def urlopen(self, request, timeout):
        self.requests += 1
        batch = json.loads(request.data)
        tokens = [m["to"] for m in batch]
        used = {self.projects.get(t, "@us/mooda") for t in tokens}
        if len(used) > 1:
            details = {}
            for t in tokens:
                details.setdefault(self.projects.get(t, "@us/mooda"), []).append(t)
            body = {"errors": [{"code": "PUSH_TOO_MANY_EXPERIENCE_IDS", "details": details}]}
            raise urllib.error.HTTPError("u", 400, "Bad", {}, io.BytesIO(json.dumps(body).encode()))
        if any("bad" in t for t in tokens):
            body = {"errors": [{"code": "VALIDATION_ERROR"}]}
            raise urllib.error.HTTPError("u", 400, "Bad", {}, io.BytesIO(json.dumps(body).encode()))
        self.delivered += tokens
        answer = {"data": [{"status": "ok"} for _ in tokens]}
        return io.BytesIO(json.dumps(answer).encode())


class PushBatchTests(unittest.TestCase):
    def count(self, urlopen, messages):
        """What send() says Expo took."""
        with (
            mock.patch.object(push.urllib.request, "urlopen", urlopen),
            mock.patch.object(push, "log_event"),
            mock.patch.object(push, "forget_devices"),
            mock.patch.object(push.logger, "warning"),
        ):
            return push.send(messages)

    def test_send_says_how_many_got_through(self):
        good = [token(f"good{n}") for n in range(149)]
        expo = PretendExpo({})
        self.assertEqual(self.count(expo.urlopen, [message(t) for t in good]), 149)
        with_bad = good[:40] + [token("bad")] + good[40:]
        self.assertEqual(self.count(PretendExpo({}).urlopen, [message(t) for t in with_bad]), 149)

    def kept(self, urlopen, messages):
        """The messages send() says are worth sending again later."""
        retry = []
        with (
            mock.patch.object(push.urllib.request, "urlopen", urlopen),
            mock.patch.object(push, "log_event"),
            mock.patch.object(push, "forget_devices"),
            mock.patch.object(push.logger, "warning"),
        ):
            push.send(messages, retry)
        return [m["to"] for m in retry]

    def test_expo_away_or_down_is_worth_another_go(self):
        def away(request, timeout):
            raise urllib.error.URLError("no route")

        def down(request, timeout):
            raise urllib.error.HTTPError("u", 503, "Down", {}, io.BytesIO(b"{}"))

        pair = [message(token("a")), message(token("b"))]
        self.assertEqual(self.kept(away, pair), [token("a"), token("b")])
        self.assertEqual(self.kept(down, pair), [token("a"), token("b")])

    def test_a_refused_message_is_not_tried_again(self):
        good = [token(f"good{n}") for n in range(9)]
        with_bad = [message(t) for t in good[:4] + [token("bad")] + good[4:]]
        self.assertEqual(self.kept(PretendExpo({}).urlopen, with_bad), [])

    def test_only_a_busy_phone_is_tried_again(self):
        def tickets(request, timeout):
            answer = {
                "data": [
                    {"status": "ok"},
                    {"status": "error", "details": {"error": "MessageRateExceeded"}},
                    {"status": "error", "details": {"error": "DeviceNotRegistered"}},
                    {"status": "error", "details": {"error": "MessageTooBig"}},
                ]
            }
            return io.BytesIO(json.dumps(answer).encode())

        four = [message(token(name)) for name in ("ok", "busy", "gone", "big")]
        self.assertEqual(self.kept(tickets, four), [token("busy")])

    def test_send_says_none_when_expo_is_away(self):
        def away(request, timeout):
            raise urllib.error.URLError("no route")

        self.assertEqual(self.count(away, [message(token("a")), message(token("b"))]), 0)

    def send(self, expo, messages):
        with (
            mock.patch.object(push.urllib.request, "urlopen", expo.urlopen),
            mock.patch.object(push, "log_event"),
            mock.patch.object(push, "forget_devices"),
            mock.patch.object(push.logger, "warning") as warning,
        ):
            push.send(messages)
        return warning

    def test_a_token_of_another_project_does_not_stop_the_batch(self):
        ours = [token(f"ours{n}") for n in range(60)]
        stranger = token("stranger")
        expo = PretendExpo({stranger: "@someone/other-app"})
        self.send(expo, [message(t) for t in ours[:30] + [stranger] + ours[30:]])
        self.assertEqual(sorted(expo.delivered), sorted(ours + [stranger]))
        self.assertEqual(expo.requests, 3)  # the refused one, then one per project

    def test_a_refused_message_loses_only_itself(self):
        good = [token(f"good{n}") for n in range(99)]
        expo = PretendExpo({})
        warning = self.send(expo, [message(t) for t in good[:40] + [token("bad")] + good[40:]])
        self.assertEqual(sorted(expo.delivered), sorted(good))
        self.assertEqual(warning.call_count, 1)  # only the bad message is reported lost

    def test_expo_away_is_reported_once_per_batch(self):
        def away(request, timeout):
            raise urllib.error.URLError("down")

        with (
            mock.patch.object(push.urllib.request, "urlopen", away),
            mock.patch.object(push.logger, "warning") as warning,
        ):
            push.send([message(token(f"n{n}")) for n in range(150)])
        self.assertEqual(warning.call_count, 2)


def candidates(count: int, categories: int, seed: int = 1) -> list[Candidate]:
    pick = random.Random(seed)
    now = datetime(2026, 11, 13, tzinfo=timezone.utc)
    return [
        Candidate(
            id=f"p{n}",
            store_id=f"s{pick.randrange(5)}",
            category_id=None if pick.random() < 0.05 else f"c{pick.randrange(categories)}",
            gender=pick.choice(["women", "men", "unisex", None]),
            created_at=now - timedelta(days=pick.randrange(40)),
            recent_pieces=pick.randrange(20),
        )
        for n in range(count)
    ]


class ForYouTests(unittest.TestCase):
    NOW = datetime(2026, 11, 14, tzinfo=timezone.utc)

    def test_one_full_category_is_fast(self):
        same = [Candidate(f"p{n}", "s1", "c1", "women", self.NOW, n % 7) for n in range(5000)]
        started = time.perf_counter()
        order = for_you.rank(same, Profile(categories={"c1": 1.0}), seed=3, now=self.NOW)
        self.assertLess(time.perf_counter() - started, 2.0)
        self.assertEqual(sorted(order), sorted(c.id for c in same))

    def test_the_category_rule_still_holds(self):
        products = candidates(800, categories=6)
        # No discovery picks for an empty profile: every pick follows the category rule.
        order = for_you.rank(products, Profile(), seed=9, now=self.NOW)
        self.assertEqual(sorted(order), sorted(c.id for c in products))
        category = {c.id: c.category_id for c in products}
        for end in range(1, 300):
            recent = [category[i] for i in order[max(0, end - CATEGORY_WINDOW + 1) : end]]
            picked = category[order[end]]
            if picked is not None:
                self.assertLess(recent.count(picked), CATEGORY_LIMIT, end)


if __name__ == "__main__":
    unittest.main()
