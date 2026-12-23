"""The assistant's answer while Claude writes it (POST /api/customer/ai/chat/stream), with a
pretend Claude: no database, no key, no cost."""

import asyncio
import importlib.util
import json
import unittest
from types import SimpleNamespace
from unittest import mock

HAS_ANTHROPIC = importlib.util.find_spec("anthropic") is not None
if HAS_ANTHROPIC:
    from backend import ai_chat
    from tests.test_ai_chat import CUSTOMER, PRODUCT, SEARCH, final, tool_call


class FakeStream:
    def __init__(self, response, pieces=()):
        self.response = response
        self.text_stream = iter(pieces)

    def __enter__(self):
        return self

    def __exit__(self, *problem):
        return False

    def get_final_message(self):
        return self.response


def pieces_of(response, size=4):
    text = next(b.text for b in response.content if b.type == "text")
    return [text[i : i + size] for i in range(0, len(text), size)]


@unittest.skipUnless(HAS_ANTHROPIC, "the anthropic package isn't installed")
class ReplyReaderTests(unittest.TestCase):
    def test_the_reply_comes_out_piece_by_piece(self):
        reader = ai_chat.ReplyReader()
        pieces = ['{"rep', 'ly" : "Hi \\"', 'there\\"\\n\\u06', "45", 'x", "productIds": ["a"]}']
        self.assertEqual("".join(reader.feed(p) for p in pieces), 'Hi "there"\nمx')
        self.assertTrue(reader.started)

    def test_two_halves_of_one_character(self):
        reader = ai_chat.ReplyReader()
        self.assertEqual(reader.feed('{"reply": "\\ud83d\\ude00"}'), "😀")

    def test_no_reply_no_words(self):
        reader = ai_chat.ReplyReader()
        self.assertEqual(reader.feed('{"productIds": ["reply"], "orders": []}'), "")
        self.assertFalse(reader.started)


@unittest.skipUnless(HAS_ANTHROPIC, "the anthropic package isn't installed")
class StreamTests(unittest.TestCase):
    def setUp(self):
        self.streams = []

        def stream(**request):
            next_one = self.streams.pop(0)
            if isinstance(next_one, Exception):
                raise next_one
            return next_one

        fake_client = SimpleNamespace(messages=SimpleNamespace(stream=stream))
        patches = {
            "require_ai": mock.Mock(),
            "use_allowance": mock.Mock(return_value=49),
            "give_back": mock.Mock(),
            "record_usage": mock.Mock(),
            "ai_client": mock.Mock(return_value=fake_client),
            "list_categories": mock.Mock(return_value=[]),
            "list_products": mock.Mock(return_value={"items": [PRODUCT], "nextPage": None}),
            "list_my_orders": mock.Mock(return_value=[]),
            "list_products_by_ids": mock.Mock(side_effect=lambda ids: [{"id": i} for i in ids]),
        }
        self.mocks = {}
        for name, fake in patches.items():
            patcher = mock.patch.object(ai_chat, name, fake)
            self.mocks[name] = patcher.start()
            self.addCleanup(patcher.stop)

    def events(self):
        request = ai_chat.ChatRequest(messages=[{"role": "user", "text": "فستان احمر"}])

        async def read():
            response = await ai_chat.chat_stream(request, CUSTOMER)
            self.assertEqual(response.media_type, "text/event-stream")
            return [chunk async for chunk in response.body_iterator]

        chunks = asyncio.run(read())
        text = "".join(c.decode() if isinstance(c, bytes) else c for c in chunks)
        return [json.loads(block[len("data: ") :]) for block in text.split("\n\n") if block]

    def test_words_come_then_the_whole_answer(self):
        answer = final("لقيتلك فستان أحمر حلو", ["p1"])
        self.streams = [
            FakeStream(tool_call("search_products", SEARCH)),
            FakeStream(answer, pieces_of(answer)),
        ]
        events = self.events()
        deltas = [e["text"] for e in events if e["type"] == "delta"]
        self.assertGreater(len(deltas), 1)
        self.assertEqual("".join(deltas), "لقيتلك فستان أحمر حلو")
        done = events[-1]
        self.assertEqual(done["type"], "done")
        self.assertEqual(done["reply"], "لقيتلك فستان أحمر حلو")
        self.assertEqual(done["products"], [{"id": "p1"}])
        self.assertEqual(done["messagesLeft"], 49)

    def test_words_of_a_round_that_used_a_tool_are_taken_back(self):
        early = tool_call("search_products", SEARCH)
        answer = final("تم", [])
        self.streams = [
            FakeStream(early, ['{"reply": "دقيقة', '"']),
            FakeStream(answer, pieces_of(answer)),
        ]
        kinds = [e["type"] for e in self.events()]
        self.assertEqual(kinds[:2], ["delta", "reset"])
        self.assertEqual(kinds[-1], "done")

    def test_a_failure_is_an_error_event_and_the_message_is_given_back(self):
        self.streams = [RuntimeError("down")]
        events = self.events()
        self.assertEqual(
            events, [{"type": "error", "code": "ai_unavailable", "message": ai_chat.BUSY}]
        )
        self.mocks["give_back"].assert_called_once_with("c1", "messages")


if __name__ == "__main__":
    unittest.main()
