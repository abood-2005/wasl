"""Many AI answers at once must not stop the rest of the API (backend/ai_chat.py,
backend/complete_look.py), with a pretend Claude: no database, no key, no cost."""

import asyncio
import importlib.util
import json
import threading
import time
import unittest
from types import SimpleNamespace
from unittest import mock

from fastapi import FastAPI, Header, HTTPException

HAS_ANTHROPIC = importlib.util.find_spec("anthropic") is not None
if HAS_ANTHROPIC:
    import httpx2

    from backend import ai, ai_chat, complete_look
    from tests.test_ai_chat import CUSTOMER, final

ASK = {"messages": [{"role": "user", "text": "فستان احمر"}]}


class SlowStream:
    """Claude thinking until `go` is set, then answering."""

    def __init__(self, go):
        self.go = go
        self.response = final("تم", [])

    def __enter__(self):
        return self

    def __exit__(self, *problem):
        return False

    @property
    def text_stream(self):
        self.go.wait(20)
        yield next(b.text for b in self.response.content if b.type == "text")

    def get_final_message(self):
        return self.response


class ChatCase(unittest.TestCase):
    def setUp(self):
        self.go = threading.Event()
        self.addCleanup(self.go.set)
        self.asked = 0

        def stream(**_request):
            self.asked += 1
            return SlowStream(self.go)

        def create(**_request):
            self.asked += 1
            self.go.wait(20)
            return final("تم", [])

        client = SimpleNamespace(messages=SimpleNamespace(stream=stream, create=create))
        self.mocks = {}
        for name, fake in {
            "require_ai": mock.Mock(),
            "use_allowance": mock.Mock(return_value=49),
            "give_back": mock.Mock(),
            "record_usage": mock.Mock(),
            "ai_client": mock.Mock(return_value=client),
            "list_categories": mock.Mock(return_value=[]),
        }.items():
            patcher = mock.patch.object(ai_chat, name, fake)
            self.mocks[name] = patcher.start()
            self.addCleanup(patcher.stop)
        ai_chat._answering.clear()
        self.addCleanup(ai_chat._answering.clear)

    def wait_until(self, true):
        end = time.monotonic() + 10
        while not true() and time.monotonic() < end:
            time.sleep(0.01)
        self.assertTrue(true())


@unittest.skipUnless(HAS_ANTHROPIC, "the anthropic package isn't installed")
class ManyChatsTests(ChatCase):
    def app(self):
        app = FastAPI()
        app.include_router(ai_chat.router)
        app.dependency_overrides[ai_chat.require_customer] = lambda who=Header(): {
            **CUSTOMER,
            "id": who,
        }

        @app.get("/ping")
        def ping():
            return "pong"

        return app

    def test_the_api_answers_while_60_chats_wait_for_claude(self):
        async def run():
            transport = httpx2.ASGITransport(app=self.app())
            async with httpx2.AsyncClient(transport=transport, base_url="http://api") as api:
                chats = [
                    asyncio.create_task(
                        api.post(
                            "/api/customer/ai/chat/stream",
                            json=ASK,
                            headers={"who": f"c{number}"},
                            timeout=30,
                        )
                    )
                    for number in range(60)
                ]
                try:
                    while self.asked < 60:
                        await asyncio.sleep(0.01)
                    # More than the server's 40 threads are waiting for Claude now.
                    ping = await asyncio.wait_for(api.get("/ping"), 5)
                finally:
                    self.go.set()
                return ping, await asyncio.gather(*chats)

        with mock.patch.dict("os.environ", {"AI_ANSWERS_AT_ONCE": "60"}):
            ping, answers = asyncio.run(asyncio.wait_for(run(), 25))
        self.assertEqual(ping.json(), "pong")
        for answer in answers:
            last = json.loads(answer.text.strip().split("\n\n")[-1][len("data: ") :])
            self.assertEqual((last["type"], last["reply"]), ("done", "تم"))
        self.assertEqual(ai_chat._answering, set())


@unittest.skipUnless(HAS_ANTHROPIC, "the anthropic package isn't installed")
class PlacesTests(ChatCase):
    def ask(self, who):
        return ai_chat.chat(ai_chat.ChatRequest(**ASK), {**CUSTOMER, "id": who})

    def start(self, who):
        thread = threading.Thread(target=self.ask, args=(who,), daemon=True)
        thread.start()
        self.addCleanup(thread.join, 10)
        return thread

    def assert_busy(self, who):
        used = self.mocks["use_allowance"].call_count
        with self.assertRaises(HTTPException) as caught:
            self.ask(who)
        self.assertEqual(caught.exception.status_code, 503)
        self.assertEqual(caught.exception.detail["code"], "ai_unavailable")
        # A refused message isn't one of the day's messages.
        self.assertEqual(self.mocks["use_allowance"].call_count, used)

    def test_one_answer_at_a_time_for_each_customer(self):
        first = self.start("c1")
        self.wait_until(lambda: self.asked == 1)
        self.assert_busy("c1")
        second = self.start("c2")
        self.wait_until(lambda: self.asked == 2)
        self.go.set()
        first.join(10)
        second.join(10)
        self.assertEqual(self.ask("c1")["reply"], "تم")

    def test_the_most_answers_for_everyone(self):
        with mock.patch.dict("os.environ", {"AI_ANSWERS_AT_ONCE": "2"}):
            waiting = [self.start("c1"), self.start("c2")]
            self.wait_until(lambda: self.asked == 2)
            self.assert_busy("c3")
            self.go.set()
            for thread in waiting:
                thread.join(10)
            self.assertEqual(self.ask("c3")["reply"], "تم")

    def test_twenty_unless_railway_says_otherwise(self):
        for value, most in (("", 20), ("many", 20), ("35", 35), ("0", 1)):
            with mock.patch.dict("os.environ", {"AI_ANSWERS_AT_ONCE": value}):
                self.assertEqual(ai.answers_at_once(), most)

    def test_the_place_is_free_after_a_refusal(self):
        self.mocks["use_allowance"].side_effect = HTTPException(429, "used up")
        with self.assertRaises(HTTPException):
            self.ask("c1")
        self.assertEqual(ai_chat._answering, set())

    def test_an_answer_that_takes_too_long_is_stopped(self):
        self.go.set()
        with (
            mock.patch.object(ai_chat, "ANSWER_SECONDS", -1),
            self.assertRaises(HTTPException) as caught,
        ):
            self.ask("c1")
        self.assertEqual(caught.exception.status_code, 503)
        self.assertEqual(ai_chat._answering, set())

    def test_a_customer_who_left_frees_the_place(self):
        async def run():
            response = await ai_chat.chat_stream(ai_chat.ChatRequest(**ASK), CUSTOMER)
            reading = asyncio.create_task(anext(response.body_iterator))
            while not self.asked:
                await asyncio.sleep(0.01)
            reading.cancel()
            await asyncio.gather(reading, return_exceptions=True)

        asyncio.run(run())
        self.assertEqual(ai_chat._answering, {CUSTOMER["id"]})
        # Claude's next words stop it, not the end of the answer.
        self.go.set()
        self.wait_until(lambda: not ai_chat._answering)
        self.mocks["give_back"].assert_not_called()


@unittest.skipUnless(HAS_ANTHROPIC, "the anthropic package isn't installed")
class LookTests(unittest.TestCase):
    def test_a_second_visitor_does_not_wait(self):
        with complete_look.turn_for("p1") as first, complete_look.turn_for("p1") as second:
            self.assertEqual((first, second), (True, False))
        with complete_look.turn_for("p1") as again:
            self.assertTrue(again)

    def test_three_looks_at_once(self):
        with (
            complete_look.turn_for("p1"),
            complete_look.turn_for("p2"),
            complete_look.turn_for("p3") as third,
            complete_look.turn_for("p4") as fourth,
        ):
            self.assertEqual((third, fourth), (True, False))
        self.assertEqual(complete_look._making, set())


if __name__ == "__main__":
    unittest.main()
