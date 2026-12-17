"""Cloudflare Turnstile before a sign-in code is sent (backend/turnstile.py)."""

import json
import os
import unittest
import urllib.error
import urllib.parse
from unittest import mock

from fastapi import HTTPException
from fastapi.testclient import TestClient

from backend import customer_auth, turnstile
from backend.main import app

KEYS = {"TURNSTILE_SITE_KEY": "site-key", "TURNSTILE_SECRET_KEY": "secret-key"}


class Answer:
    def __init__(self, body):
        self.body = json.dumps(body).encode()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self, _size=None):
        return self.body


def cloudflare_says(body):
    sent = []

    def urlopen(request, timeout):
        sent.append(urllib.parse.parse_qs(request.data.decode()))
        return Answer(body)

    return mock.patch.object(turnstile.urllib.request, "urlopen", urlopen), sent


class CheckTests(unittest.TestCase):
    def check(self, token, env=KEYS, body=None):
        patcher, sent = cloudflare_says(body or {"success": True, "action": turnstile.ACTION})
        with mock.patch.dict(os.environ, env, clear=False), patcher:
            for name in ("TURNSTILE_SITE_KEY", "TURNSTILE_SECRET_KEY", "TURNSTILE_REQUIRED"):
                if name not in env:
                    os.environ.pop(name, None)
            turnstile.check_person(token, "203.0.113.5")
        return sent

    def refused(self, *args, **kwargs):
        with self.assertRaises(HTTPException) as caught:
            self.check(*args, **kwargs)
        return caught.exception

    def test_off_without_keys(self):
        self.assertEqual(self.check(None, env={}), [])
        self.assertEqual(self.check("anything", env={}), [])

    def test_a_good_token_passes(self):
        (sent,) = self.check("token-1")
        self.assertEqual(sent["secret"], ["secret-key"])
        self.assertEqual(sent["response"], ["token-1"])
        self.assertEqual(sent["remoteip"], ["203.0.113.5"])

    def test_cloudflares_test_keys_pass_without_an_action(self):
        self.check("token-1", body={"success": True})

    def test_a_bad_token_is_refused(self):
        error = self.refused(
            "token-1", body={"success": False, "error-codes": ["timeout-or-duplicate"]}
        )
        self.assertEqual(error.status_code, 403)
        self.assertEqual(error.detail["code"], "bot_check_failed")

    def test_a_token_for_something_else_is_refused(self):
        error = self.refused("token-1", body={"success": True, "action": "other"})
        self.assertEqual(error.status_code, 403)

    def test_no_token_from_an_older_build(self):
        self.assertEqual(self.check(None), [])
        error = self.refused(None, env={**KEYS, "TURNSTILE_REQUIRED": "true"})
        self.assertEqual(error.status_code, 426)
        self.assertEqual(error.detail["code"], "bot_check_needed")

    def test_cloudflare_not_answering(self):
        def fails(request, timeout):
            raise urllib.error.URLError("down")

        with (
            mock.patch.dict(os.environ, KEYS),
            mock.patch.object(turnstile.urllib.request, "urlopen", fails),
        ):
            with self.assertRaises(HTTPException) as caught:
                turnstile.check_person("token-1", "203.0.113.5")
        self.assertEqual(caught.exception.status_code, 503)


class PageTests(unittest.TestCase):
    def get(self, env, path="/api/customer/auth/check?lang=ar"):
        with mock.patch.dict(os.environ, env):
            for name in ("TURNSTILE_SITE_KEY", "TURNSTILE_SECRET_KEY"):
                if name not in env:
                    os.environ.pop(name, None)
            return TestClient(app).get(path)

    def test_off_is_not_found(self):
        self.assertEqual(self.get({}).status_code, 404)

    def test_the_page(self):
        response = self.get({**KEYS, "TURNSTILE_SITE_KEY": 'key"><script>'})
        self.assertEqual(response.status_code, 200)
        self.assertIn('data-sitekey="key&quot;&gt;&lt;script&gt;"', response.text)
        self.assertIn('data-language="ar"', response.text)
        self.assertIn(turnstile.PAGE_SCRIPT, response.text)
        csp = response.headers["content-security-policy"]
        self.assertIn("script-src https://challenges.cloudflare.com 'sha256-", csp)
        self.assertNotIn("unsafe", csp)

    def test_only_two_languages(self):
        self.assertEqual(self.get(KEYS, "/api/customer/auth/check?lang=xx").status_code, 422)


class CodeRequestTests(unittest.TestCase):
    def test_checked_before_anything_is_saved_or_sent(self):
        request = customer_auth.CodeRequest(phone="07701234567")
        http_request = mock.Mock(headers={}, client=mock.Mock(host="10.0.0.1"))
        with (
            mock.patch.dict(os.environ, {**KEYS, "TURNSTILE_REQUIRED": "true"}),
            mock.patch.object(customer_auth, "new_code", return_value="123456"),
            mock.patch.object(customer_auth, "client_ip", return_value="10.0.0.1"),
            mock.patch.object(customer_auth, "open_database") as open_database,
            mock.patch.object(customer_auth, "send_code") as send_code,
        ):
            with self.assertRaises(HTTPException) as caught:
                customer_auth.request_code(request, http_request)
        self.assertEqual(caught.exception.status_code, 426)
        open_database.assert_not_called()
        send_code.assert_not_called()

    def test_the_token_is_part_of_the_request(self):
        request = customer_auth.CodeRequest(phone="07701234567", check="token-1")
        self.assertEqual(request.check, "token-1")
        with self.assertRaises(ValueError):
            customer_auth.CodeRequest(phone="07701234567", check="x" * 3000)


if __name__ == "__main__":
    unittest.main()
