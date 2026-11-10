"""backend/ai.py's checks of the Railway key and how AI failures are written to the log.
Skipped when the anthropic package isn't installed (pip install -r requirements.txt)."""

import importlib.util
import os
import unittest
from unittest import mock

HAS_ANTHROPIC = importlib.util.find_spec("anthropic") is not None
if HAS_ANTHROPIC:
    import anthropic
    import httpx2

    from backend import ai

GOOD_KEY = "sk-ant-api03-" + "a1B2_c3-D4" * 9


@unittest.skipUnless(HAS_ANTHROPIC, "the anthropic package isn't installed")
class ApiKeyTests(unittest.TestCase):
    def key(self, value):
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": value}):
            return ai.api_key()

    def test_a_key_alone_is_used_without_spaces_around_it(self):
        self.assertEqual(self.key(GOOD_KEY), GOOD_KEY)
        self.assertEqual(self.key(f"  {GOOD_KEY}\n"), GOOD_KEY)

    def test_a_pasted_command_or_quoted_key_counts_as_no_key(self):
        pasted = (
            "curl https://api.anthropic.com/v1/messages \\\n"
            f'  --header "x-api-key: {GOOD_KEY}" \\\n'
            '  --header "anthropic-version: 2023-06-01"'
        )
        for value in (pasted, f'"{GOOD_KEY}"', f"'{GOOD_KEY}'", f"{GOOD_KEY} extra", "", "مفتاح"):
            with self.subTest(value=value[:20]):
                self.assertIsNone(self.key(value))

    def test_ai_is_unavailable_with_a_wrong_key_and_says_why_once(self):
        environ = {"AI_ENABLED": "on", "ANTHROPIC_API_KEY": "curl https://x \\\n --header"}
        with (
            mock.patch.dict(os.environ, environ),
            mock.patch.object(ai, "_warned", False),
            self.assertLogs(ai.logger, "WARNING") as logs,
        ):
            self.assertFalse(ai.available())
            self.assertFalse(ai.available())
        self.assertEqual(len(logs.records), 1)
        self.assertIn("paste only the key", logs.output[0])
        self.assertNotIn("curl", logs.output[0])

    def test_ai_is_available_with_a_good_key(self):
        with mock.patch.dict(os.environ, {"AI_ENABLED": "on", "ANTHROPIC_API_KEY": GOOD_KEY}):
            self.assertTrue(ai.available())
        with mock.patch.dict(os.environ, {"AI_ENABLED": "", "ANTHROPIC_API_KEY": GOOD_KEY}):
            self.assertFalse(ai.available())


@unittest.skipUnless(HAS_ANTHROPIC, "the anthropic package isn't installed")
class FailureTests(unittest.TestCase):
    def test_a_connection_failure_is_named_without_its_message(self):
        request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
        try:
            try:
                raise ValueError(f"Illegal header value b'Bearer {GOOD_KEY}'")
            except ValueError as cause:
                raise anthropic.APIConnectionError(request=request) from cause
        except anthropic.APIConnectionError as error:
            text = ai.failure(error)
        self.assertEqual(text, "APIConnectionError <- ValueError")
        self.assertNotIn("sk-ant", text)

    def test_an_answer_from_anthropic_keeps_its_status_and_type(self):
        request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
        response = httpx2.Response(529, request=request)
        body = {"type": "error", "error": {"type": "overloaded_error", "message": "Overloaded"}}
        error = anthropic.APIStatusError("Overloaded", response=response, body=body)
        self.assertEqual(ai.failure(error), "APIStatusError 529 overloaded_error")


if __name__ == "__main__":
    unittest.main()
