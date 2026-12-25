"""Seller and admin passwords: saved more strongly, older ones still work and are saved again
at the next sign-in (backend/security.py), and leaked or easy ones are refused
(backend/new_password.py)."""

import hashlib
import os
import unittest
import urllib.error
from contextlib import contextmanager
from unittest import mock

from fastapi.testclient import TestClient

from backend import auth, new_password, security
from backend.main import app

PASSWORD = "the seller password"


def old_hash(password: str) -> str:
    """As saved before 2026-12."""
    salt = b"0123456789abcdef"
    digest = hashlib.scrypt(password.encode(), salt=salt, n=16384, r=8, p=1, dklen=32)
    return f"scrypt${salt.hex()}${digest.hex()}"


class SavedPasswordTests(unittest.TestCase):
    def test_a_new_one_says_its_strength(self):
        saved = security.hash_password(PASSWORD)
        self.assertTrue(saved.startswith("scrypt$16384$8$5$"))
        self.assertTrue(security.verify_password(PASSWORD, saved))
        self.assertFalse(security.verify_password("another password", saved))
        self.assertFalse(security.needs_upgrade(saved))

    def test_an_old_one_still_works_and_is_due(self):
        saved = old_hash(PASSWORD)
        self.assertTrue(security.verify_password(PASSWORD, saved))
        self.assertFalse(security.verify_password("another password", saved))
        self.assertTrue(security.needs_upgrade(saved))

    def test_anything_else_is_refused(self):
        for saved in (
            None,
            "",
            "scrypt$aa",
            "md5$aa$bb",
            "scrypt$1$2$aa$bb",
            "scrypt$zz$" + "z" * 64,
        ):
            self.assertFalse(security.verify_password(PASSWORD, saved), saved)

    def test_every_answer_takes_the_same_work(self):
        for saved in (security.hash_password(PASSWORD), old_hash(PASSWORD), None):
            with mock.patch.object(security, "_scrypt", return_value=b"x" * 32) as scrypt:
                security.verify_password("a guess", saved)
            self.assertEqual(sum(call.args[4] for call in scrypt.call_args_list), security.P)


class UpgradeAtSignInTests(unittest.TestCase):
    def sign_in(self, saved, password=PASSWORD):
        statements = []
        cursor = mock.Mock(rowcount=1)
        cursor.fetchall.return_value = [("s1", "Shop", "a@shop.iq", saved, None, None)]
        cursor.execute.side_effect = lambda sql, values=None: statements.append((sql, values))

        @contextmanager
        def database():
            connection = mock.Mock()
            connection.cursor = lambda: contextmanager(lambda: (yield cursor))()
            yield connection

        with (
            mock.patch.object(auth, "open_database", database),
            mock.patch.object(auth, "refuse_if_limited", return_value={"s1"}),
            mock.patch.object(auth, "end_expired_blocks"),
            mock.patch.object(auth, "is_blocked", return_value=False),
            mock.patch.object(auth, "note_sign_in", return_value=[]),
            mock.patch.dict(os.environ, {"ORIGIN_SECRET": ""}),
        ):
            answer = TestClient(app).post(
                "/api/auth/store/login", json={"email": "a@shop.iq", "password": password}
            )
        return answer.status_code, [v for sql, v in statements if "SET password_hash" in sql]

    def test_an_old_one_is_saved_again(self):
        saved = old_hash(PASSWORD)
        status, ((new, *where),) = self.sign_in(saved)
        self.assertEqual(status, 200)
        self.assertEqual(where, ["s1", "a@shop.iq", saved])
        self.assertTrue(security.verify_password(PASSWORD, new))
        self.assertFalse(security.needs_upgrade(new))

    def test_a_new_one_or_a_wrong_password_changes_nothing(self):
        self.assertEqual(self.sign_in(security.hash_password(PASSWORD)), (200, []))
        self.assertEqual(self.sign_in(old_hash(PASSWORD), "a wrong password"), (401, []))


class EasyPasswordTests(unittest.TestCase):
    def easy(self, password):
        return new_password.easy_to_guess(password, "sara.ali77@shop.iq", "Sunny Shop بغداد")

    def test_mostly_known_words(self):
        for password in (
            "password1234",
            "Mooda-2026-2026",
            "SunnyShop!2026",
            "sunny shop shop",
            "Sara.Ali77.2026",
            "بغداد٢٠٢٦١٢٣٤٥",
            "mooda.password",
        ):
            self.assertTrue(self.easy(password), password)

    def test_others_are_fine(self):
        for password in (
            "green table walks home",
            "sunny river table",
            "839201748392",
            "x9$Lq2!vRt7#",
            "mooda horse staple",
            "شمس قهوة كتاب باب",
        ):
            self.assertFalse(self.easy(password), password)


class LeakedPasswordTests(unittest.TestCase):
    def ask(self, answer):
        with mock.patch.object(new_password.urllib.request, "urlopen", side_effect=answer) as asked:
            result = new_password.leaked(PASSWORD)
        return result, asked.call_args.args[0]

    def body(self, text):
        response = mock.MagicMock()
        response.__enter__.return_value.read.return_value = text.encode()
        return [response]

    def test_only_five_characters_are_sent(self):
        digest = hashlib.sha1(PASSWORD.encode()).hexdigest().upper()
        others = "0" * 35 + ":3\r\n"
        result, request = self.ask(self.body(f"{others}{digest[5:]}:42"))
        self.assertTrue(result)
        self.assertEqual(request.full_url, new_password.RANGE_URL + digest[:5])
        self.assertIsNone(request.data)
        self.assertFalse(self.ask(self.body(others))[0])
        # A made-up line, sent to hide how long the real answer is.
        self.assertFalse(self.ask(self.body(f"{digest[5:]}:0"))[0])

    def test_when_it_cant_be_asked_the_password_is_accepted(self):
        for error in (urllib.error.URLError("down"), TimeoutError()):
            with self.assertLogs("wasl", "WARNING") as logged:
                self.assertFalse(self.ask(error)[0])
            self.assertNotIn(PASSWORD, str(logged.output))


if __name__ == "__main__":
    unittest.main()
