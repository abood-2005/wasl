"""Search by photo with a pretend Claude and pretend products: no database, no key, no cost.
Skipped when the anthropic package isn't installed (pip install -r requirements.txt)."""

import base64
import importlib.util
import json
import unittest
from types import SimpleNamespace
from unittest import mock

from fastapi import HTTPException

HAS_ANTHROPIC = importlib.util.find_spec("anthropic") is not None
if HAS_ANTHROPIC:
    import anthropic
    import httpx2

    from backend import ai_photo

CUSTOMER = {"id": "c1", "phone": "+9647700000000", "name": "Sara", "token_hash": "h"}
JPEG = base64.b64encode(b"\xff\xd8\xff\xe0" + b"\x00" * 300).decode()
PNG = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"\x00" * 300).decode()


def usage():
    return SimpleNamespace(
        input_tokens=1500,
        output_tokens=80,
        cache_creation_input_tokens=0,
        cache_read_input_tokens=0,
    )


def reading(**changes):
    answer = {
        "found": True,
        "description": "قميص أبيض قطني",
        "searches": ["قميص ابيض", "قميص", "shirt"],
        "gender": "men",
        "categoryIds": ["shirts", "made-up"],
    }
    answer.update(changes)
    return SimpleNamespace(
        stop_reason="end_turn",
        content=[
            SimpleNamespace(type="thinking", thinking="", signature="x"),
            SimpleNamespace(type="text", text=json.dumps(answer)),
        ],
        usage=usage(),
    )


def page(*ids):
    return {"items": [{"id": i} for i in ids], "nextPage": None}


@unittest.skipUnless(HAS_ANTHROPIC, "the anthropic package isn't installed")
class PhotoTests(unittest.TestCase):
    def setUp(self):
        self.sent = []
        self.answer = reading()

        def create(**request):
            self.sent.append(request)
            if isinstance(self.answer, Exception):
                raise self.answer
            return self.answer

        patches = {
            "require_ai": mock.Mock(),
            "use_allowance": mock.Mock(return_value=4),
            "give_back": mock.Mock(),
            "record_usage": mock.Mock(),
            "ai_client": mock.Mock(
                return_value=SimpleNamespace(messages=SimpleNamespace(create=create))
            ),
            "list_categories": mock.Mock(
                return_value=[{"id": "shirts", "name": {"en": "Shirts", "ar": "قمصان"}}]
            ),
            "list_products": mock.Mock(return_value=page()),
            "list_products_by_ids": mock.Mock(side_effect=lambda ids: [{"id": i} for i in ids]),
        }
        self.mocks = {}
        for name, fake in patches.items():
            patcher = mock.patch.object(ai_photo, name, fake)
            self.mocks[name] = patcher.start()
            self.addCleanup(patcher.stop)

    def search(self, image=JPEG, language="ar"):
        return ai_photo.search_by_photo(
            ai_photo.PhotoRequest(image=image, language=language), CUSTOMER
        )

    def test_reads_the_photo_then_shows_matching_products(self):
        self.mocks["list_products"].side_effect = [page("p1", "p2"), page("p2", "p3"), page("p4")]
        answer = self.search()

        self.assertEqual(answer["reply"], "قميص أبيض قطني")
        self.assertEqual(
            answer["products"], [{"id": "p1"}, {"id": "p2"}, {"id": "p3"}, {"id": "p4"}]
        )
        self.assertEqual(answer["photosLeft"], 4)
        first = self.mocks["list_products"].call_args_list[0].kwargs
        self.assertEqual(first["query"], "قميص ابيض")
        self.assertEqual(first["gender"], "men")
        # Only categories that exist are used.
        self.assertEqual(first["categoryIds"], ["shirts"])
        self.assertIs(first["customer"], CUSTOMER)

        request = self.sent[0]
        self.assertEqual(request["model"], "claude-sonnet-5-5")
        image, words = request["messages"][0]["content"]
        self.assertEqual(
            image["source"], {"type": "base64", "media_type": "image/jpeg", "data": JPEG}
        )
        self.assertEqual(words["type"], "text")
        self.assertEqual(request["output_config"]["effort"], "low")
        self.assertEqual(request["output_config"]["format"]["type"], "json_schema")
        self.assertNotIn("tool_choice", request)
        self.assertNotIn("thinking", request)
        self.mocks["give_back"].assert_not_called()
        self.assertEqual(self.mocks["record_usage"].call_args.args[1], "claude-sonnet-5-5")

    def test_png_is_read_as_png(self):
        self.search(PNG)
        self.assertEqual(
            self.sent[0]["messages"][0]["content"][0]["source"]["media_type"], "image/png"
        )

    def test_few_matches_search_again_without_the_gender_then_the_category(self):
        self.mocks["list_products"].side_effect = (
            [page("p1"), page(), page()] + [page(), page(), page()] + [page("p2"), page(), page()]
        )
        answer = self.search()
        self.assertEqual(answer["products"], [{"id": "p1"}, {"id": "p2"}])
        calls = [c.kwargs for c in self.mocks["list_products"].call_args_list]
        self.assertEqual([c["gender"] for c in calls], ["men"] * 3 + [None] * 6)
        self.assertEqual([c["categoryIds"] for c in calls[-3:]], [None] * 3)

    def test_nothing_in_the_photo_searches_nothing(self):
        self.answer = reading(found=False, description="", searches=[])
        answer = self.search(language="en")
        self.assertEqual(answer["reply"], ai_photo.NOTHING_SEEN["en"])
        self.assertEqual(answer["products"], [])
        self.mocks["list_products"].assert_not_called()

    def test_no_products_like_it_says_so(self):
        answer = self.search(language="en")
        self.assertEqual(answer["reply"], "قميص أبيض قطني " + ai_photo.NOTHING_FOUND["en"])
        self.assertEqual(answer["products"], [])

    def test_a_refusal_answers_politely_and_still_counts(self):
        self.answer = SimpleNamespace(stop_reason="refusal", content=[], usage=usage())
        answer = self.search()
        self.assertEqual(answer["reply"], ai_photo.DECLINED["ar"])
        self.mocks["give_back"].assert_not_called()
        self.mocks["record_usage"].assert_called_once()

    def test_when_claude_fails_the_photo_is_given_back(self):
        request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
        self.answer = anthropic.APIConnectionError(request=request)
        with self.assertRaises(HTTPException) as caught:
            self.search()
        self.assertEqual(caught.exception.status_code, 503)
        self.mocks["give_back"].assert_called_once_with("c1", "photos")
        self.mocks["record_usage"].assert_not_called()

    def test_files_that_are_not_photos_are_refused_before_counting(self):
        for image in (
            base64.b64encode(b"GIF89a" + b"\x00" * 300).decode(),
            "not base64 at all " * 10,
            base64.b64encode(b"\xff\xd8\xff" + b"\x00" * (ai_photo.MOST_BYTES + 1)).decode()[
                : ai_photo.MOST_BYTES * 4 // 3 + 8
            ],
        ):
            with self.subTest(image=image[:12]):
                with self.assertRaises(HTTPException) as caught:
                    self.search(image)
                self.assertEqual(caught.exception.status_code, 422)
        self.mocks["use_allowance"].assert_not_called()
        self.assertEqual(self.sent, [])


if __name__ == "__main__":
    unittest.main()
