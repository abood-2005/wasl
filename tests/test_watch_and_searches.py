"""Customers to watch (backend/admin_customers.py) and what customers search for
(backend/search_log.py)."""

import unittest
from datetime import datetime, timezone
from unittest import mock

from backend import admin_customers, search_log
from tests.test_store_payouts import Database

JOINED = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)


class WatchTests(unittest.TestCase):
    def test_each_reason(self):
        reasons = admin_customers.watch_reasons(
            [("c1", 3, 4)], [("ExponentPushToken[a]", ["c2", "c3", "c4"])], [("c5", "c6")]
        )
        self.assertEqual(reasons["c1"], [{"kind": "cancelled", "cancelled": 3, "orders": 4}])
        self.assertEqual(reasons["c3"], [{"kind": "phone", "others": ["c2", "c4"]}])
        self.assertEqual(reasons["c5"], [{"kind": "inviteUsedOnOwnPhone", "others": ["c6"]}])
        self.assertEqual(reasons["c6"], [{"kind": "usedInviteOnSamePhone", "others": ["c5"]}])

    def test_list_with_names_and_no_blocked_ones(self):
        database = Database(
            many=[
                [("c1", 3, 3)],
                [],
                [("c1", "c2")],
                [
                    ("c1", "Sara", "+9647701111111", JOINED, None),
                    ("c2", "Ali", "+9647702222222", JOINED, JOINED),
                ],
            ]
        )
        with mock.patch.object(admin_customers, "open_database", database.open):
            result = admin_customers.customers_to_watch(_admin="admin@mooda.company")
        # Ali is blocked: only on the Database page, but still named in Sara's reason.
        [sara] = result["items"]
        self.assertEqual(sara["name"], "Sara")
        self.assertEqual(
            [reason["kind"] for reason in sara["reasons"]], ["cancelled", "inviteUsedOnOwnPhone"]
        )
        self.assertEqual(sara["reasons"][1]["others"][0]["name"], "Ali")
        cancelled_sql, values = database.statements[0]
        self.assertIn("status = 'Cancelled'", cancelled_sql)
        self.assertEqual(values["days"], 90)

    def test_watch_is_not_a_customer_id(self):
        paths = [route.path for route in admin_customers.router.routes]
        self.assertLess(
            paths.index("/api/admin/customers/watch"),
            paths.index("/api/admin/customers/{customer_id}"),
        )


class SearchLogTests(unittest.TestCase):
    def test_words_as_saved(self):
        self.assertEqual(search_log.search_words("  Black   DRESS "), "black dress")
        self.assertEqual(len(search_log.search_words("x" * 300)), 100)

    def test_only_searches_of_two_letters_or_more(self):
        background = mock.Mock()
        searcher = search_log.Searcher("k1", background)
        searcher.record("products", " a ", 3)
        background.add_task.assert_not_called()
        searcher.record("stores", "Sunny", 0)
        background.add_task.assert_called_once_with(
            search_log.record_search, "stores", "sunny", 0, "k1", None
        )

    def test_the_key_changes_with_the_day_and_hides_who(self):
        request = mock.Mock()
        with mock.patch.object(search_log, "baghdad_today", return_value="2026-12-15"):
            first = search_log.searcher(request, mock.Mock(), customer={"id": "c1"}).key
            again = search_log.searcher(request, mock.Mock(), customer={"id": "c1"}).key
        with mock.patch.object(search_log, "baghdad_today", return_value="2026-12-16"):
            next_day = search_log.searcher(request, mock.Mock(), customer={"id": "c1"}).key
        self.assertEqual(first, again)
        self.assertNotEqual(first, next_day)
        self.assertNotIn("c1", first)

    def test_a_store_page_search_keeps_the_store(self):
        background = mock.Mock()
        search_log.Searcher("k1", background).record("products", "Hoodie", 0, in_store="s1")
        background.add_task.assert_called_once_with(
            search_log.record_search, "products", "hoodie", 0, "k1", "s1"
        )

    def test_finished_searches_are_per_store(self):
        self.assertIn("PARTITION BY searcher, kind, in_store", search_log.FINISHED)

    def test_a_failed_save_is_only_logged(self):
        with (
            mock.patch.object(search_log, "open_database", side_effect=RuntimeError("down")),
            mock.patch.object(search_log, "log_event") as logged,
        ):
            search_log.record_search("products", "dress", 0, "k1")
        logged.assert_called_once()

    def test_finished_searches_only(self):
        finished = " ".join(search_log.FINISHED.split())
        # Still typing: a longer search that starts with it, within 30 seconds.
        self.assertIn(
            "interval '30 seconds' AND char_length(next_query) > char_length(query)"
            " AND starts_with(next_query, query)",
            finished,
        )
        # A typo put right at once: within 5 seconds only, so searching again counts again.
        self.assertIn("interval '5 seconds' AND starts_with(query, next_query)", finished)

    def test_top_and_found_nothing(self):
        database = Database(
            one=[(12, 3)],
            many=[
                [("products", "black dress", 5, 0, JOINED, "s1", "Sunny")],
                [("stores", "zara", 3, 3, JOINED, None, None)],
            ],
        )
        with mock.patch.object(search_log, "open_database", database.open):
            result = search_log.top_searches(days=7, _admin="admin@mooda.company")
        self.assertEqual((result["searches"], result["foundNothing"]), (12, 3))
        self.assertEqual(result["top"][0]["query"], "black dress")
        self.assertEqual(result["top"][0]["storeName"], "Sunny")
        self.assertEqual(
            result["nothing"][0],
            {
                "kind": "stores",
                "query": "zara",
                "storeId": None,
                "storeName": "",
                "times": 3,
                "foundNothing": 3,
                "lastAt": JOINED.isoformat(),
            },
        )
        self.assertEqual(database.statements[0][1]["days"], 7)


if __name__ == "__main__":
    unittest.main()
