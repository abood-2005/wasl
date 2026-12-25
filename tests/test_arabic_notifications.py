"""Notifications are always in Arabic, whatever language the app is in."""

import re
import unittest
from contextlib import contextmanager
from types import SimpleNamespace
from unittest import mock

from backend import cart_reminders, customer_push, first_order_nudge, push, weekly_news

TOKEN = "ExponentPushToken[abc]"
ARABIC = re.compile("[\\u0600-\\u06ff]")


class ArabicNotificationsTests(unittest.TestCase):
    def saved_values(self, language):
        statements = []

        class Cursor:
            def execute(self, sql, values=None):
                statements.append((sql, values))

            def fetchone(self):
                return ([],)

            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

        @contextmanager
        def database():
            yield SimpleNamespace(cursor=Cursor)

        request = customer_push.PushDeviceRequest(token=TOKEN, language=language)
        with mock.patch.object(customer_push, "open_database", database):
            customer_push.save_push_device(request, SimpleNamespace(), None)
        return next(v for sql, v in statements if "INSERT INTO wasl_push_devices" in sql)

    def test_a_phone_is_saved_as_arabic(self):
        for language in ("en", "ar"):
            with self.subTest(language=language):
                self.assertEqual(self.saved_values(language)[2], "ar")

    def test_every_notification_has_arabic_words(self):
        found = []

        def look(name, value):
            if isinstance(value, dict) and set(value) == {"en", "ar"}:
                found.append(name)
                words = value["ar"]
                if isinstance(words, dict):
                    words = list(words.values())
                for text in [words] if isinstance(words, str) else words:
                    self.assertRegex(str(text), ARABIC, name)
            elif isinstance(value, dict):
                for key, part in value.items():
                    look(f"{name}[{key}]", part)

        for module in (push, cart_reminders, first_order_nudge, weekly_news):
            before = len(found)
            for name in dir(module):
                if name.isupper():
                    look(f"{module.__name__}.{name}", getattr(module, name))
            self.assertGreater(len(found), before, module.__name__)
