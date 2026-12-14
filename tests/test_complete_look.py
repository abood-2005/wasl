"""The product page's "Complete the look" (backend/complete_look.py, migration 0067)."""

import json
import unittest
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest import mock

import anthropic
import httpx2

from backend import complete_look

NOW = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)
FOUND = [("p2", "White shirt"), ("p3", "Dark jeans"), ("p4", "Boots"), ("p5", "Grey jeans")]


class PretendDatabase:
    """Answers fetchone() from `one` and fetchall() from `rows`, each in turn."""

    def __init__(self, one=(), rows=()):
        self.one = list(one)
        self.rows = list(rows)
        self.statements = []

    @contextmanager
    def open(self):
        database = self

        class Cursor:
            def execute(self, sql, values=None):
                database.statements.append((" ".join(sql.split()), values))

            def fetchone(self):
                return database.one.pop(0) if database.one else None

            def fetchall(self):
                return database.rows.pop(0) if database.rows else []

        class Connection:
            @contextmanager
            def cursor(self):
                yield Cursor()

        yield Connection()


def answer(picks, stop="end_turn"):
    return SimpleNamespace(
        stop_reason=stop,
        content=[SimpleNamespace(type="text", text=json.dumps({"picks": picks}))],
        usage=SimpleNamespace(input_tokens=300, output_tokens=12),
    )


class TextTests(unittest.TestCase):
    def test_a_product_as_the_ai_reads_it(self):
        text = complete_look.describe(
            "Leather jacket",
            "Jackets",
            "men",
            {
                "colorStock": [{"color": "Brown"}, {"color": "Black"}],
                "description": "Soft  \n lamb",
            },
        )
        self.assertEqual(
            text,
            "Leather jacket; category: Jackets; for: men; colours: Brown, Black; about: Soft lamb",
        )

    def test_long_descriptions_are_cut(self):
        text = complete_look.describe("Shirt", None, None, {"description": "x" * 1000})
        self.assertEqual(len(text), len("Shirt; about: ") + complete_look.DESCRIPTION_CHARACTERS)

    def test_the_question_numbers_the_candidates(self):
        text = complete_look.question("Leather jacket", FOUND[:2])
        self.assertIn("1. White shirt\n2. Dark jeans", text)
        self.assertNotIn("p2", text)

    def test_the_fingerprint_follows_the_products(self):
        first = complete_look.fingerprint("Jacket", FOUND)
        self.assertEqual(first, complete_look.fingerprint("Jacket", list(reversed(FOUND))))
        self.assertNotEqual(first, complete_look.fingerprint("Jacket", FOUND[:3]))
        self.assertNotEqual(first, complete_look.fingerprint("Black jacket", FOUND))


class PickTests(unittest.TestCase):
    def picks(self, numbers):
        return complete_look.picks_from(json.dumps({"picks": numbers}), FOUND)

    def test_the_ais_order(self):
        self.assertEqual(self.picks([3, 1, 2]), ["p4", "p2", "p3"])

    def test_only_real_numbers_once_and_at_most_four(self):
        self.assertEqual(self.picks([9, 0, 1, 1, True, 2]), ["p2", "p3"])
        found = FOUND + [("p6", "Belt")]
        self.assertEqual(
            len(complete_look.picks_from(json.dumps({"picks": [1, 2, 3, 4, 5]}), found)), 4
        )

    def test_one_piece_is_no_look(self):
        self.assertEqual(self.picks([1]), [])
        self.assertEqual(self.picks([]), [])

    def test_an_unreadable_answer(self):
        with self.assertRaises(ValueError):
            complete_look.picks_from("not json", FOUND)


class LookTests(unittest.TestCase):
    def run_look(self, saved, available=True, reply=None, failure=None):
        # describe() is replaced by the name alone below.
        print_ = complete_look.fingerprint("Leather jacket", FOUND)
        database = PretendDatabase(
            one=[PRODUCT_ROW, saved(print_) if saved else None, saved(print_) if saved else None],
            rows=[[CANDIDATE_ROW(i) for i in range(4)]],
        )
        create = mock.Mock(return_value=reply, side_effect=failure)
        with (
            mock.patch.object(complete_look, "open_database", database.open),
            mock.patch.object(complete_look.ai, "available", return_value=available),
            mock.patch.object(
                complete_look.ai,
                "client",
                return_value=SimpleNamespace(messages=SimpleNamespace(create=create)),
            ),
            mock.patch.object(complete_look, "describe", side_effect=lambda name, *_: name),
            mock.patch.object(complete_look, "log_context"),
            mock.patch.object(complete_look.logger, "warning"),
        ):
            ids = complete_look.look_ids("p1")
        self.database = database
        self.create = create
        return ids

    def saves(self):
        return [s for s in self.database.statements if s[0].startswith("INSERT INTO")]

    def test_a_saved_look_needs_no_ai(self):
        ids = self.run_look(lambda p: (p, ["p3", "p2"], False, NOW))
        self.assertEqual(ids, ["p3", "p2"])
        self.create.assert_not_called()

    def test_a_new_look_is_asked_for_and_saved(self):
        ids = self.run_look(None, reply=answer([2, 1, 3]))
        self.assertEqual(ids, ["p3", "p2", "p4"])
        self.assertEqual(self.saves()[0][1][3:], (["p3", "p2", "p4"], False))
        sent = self.create.call_args.kwargs
        self.assertEqual(sent["output_config"]["format"], complete_look.ANSWER_FORMAT)
        self.assertIn("1. White shirt", sent["messages"][0]["content"])

    def test_changed_products_ask_again(self):
        ids = self.run_look(lambda p: ("old print", ["p9", "p8"], False, NOW), reply=answer([1, 2]))
        self.assertEqual(ids, ["p2", "p3"])
        self.create.assert_called_once()

    def test_the_ai_off(self):
        self.assertEqual(self.run_look(None, available=False), [])
        self.create.assert_not_called()

    def test_a_failure_is_saved_and_not_retried_at_once(self):
        error = anthropic.APIConnectionError(request=httpx2.Request("POST", "https://x"))
        self.assertEqual(self.run_look(None, failure=error), [])
        self.assertEqual(self.saves()[0][1][3:], ([], True))
        # Within the hour: the failure stands.
        recent = datetime.now(timezone.utc) - timedelta(minutes=5)
        self.assertEqual(self.run_look(lambda p: (p, [], True, recent)), [])
        self.create.assert_not_called()

    def test_too_few_candidates(self):
        database = PretendDatabase(one=[PRODUCT_ROW], rows=[[CANDIDATE_ROW(0)]])
        with mock.patch.object(complete_look, "open_database", database.open):
            self.assertEqual(complete_look.look_ids("p1"), [])

    def test_the_candidates_rules(self):
        self.run_look(lambda p: (p, ["p3", "p2"], False, NOW))
        sql, values = self.database.statements[1]
        self.assertIn("p.store_id = %s AND p.id <> %s", sql)
        self.assertIn("IS DISTINCT FROM", sql)
        self.assertIn("p.stock > 0", sql)
        self.assertEqual(values[:2], ("s1", "p1"))


PRODUCT_ROW = ("s1", "jackets", "men", "Leather jacket", "Jackets", {})


def CANDIDATE_ROW(index):
    product_id, name = FOUND[index]
    return (product_id, name, None, None, {})


if __name__ == "__main__":
    unittest.main()
