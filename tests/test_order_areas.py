"""The Arabic area name of an app order's map pin (backend/order_areas.py)."""

import io
import json
import unittest
import urllib.error
from contextlib import contextmanager
from unittest import mock

from backend import order_areas

PIN = {"latitude": 33.312345, "longitude": 44.361234}


class AreaNameTests(unittest.TestCase):
    # Real answers for Baghdad (OpenStreetMap, December 2026), shortened.
    def test_city_area_quarter_and_block(self):
        answer = {
            "address": {
                "road": "613-23",
                "neighbourhood": "محلة 613",
                "quarter": "حي الاندلس",
                "subdistrict": "ناحية المنصور",
                "district": "قضاء الکرخ",
                "city": "بغداد",
                "municipality": "بلدية المنصور",
                "state": "محافظة بغداد",
            }
        }
        self.assertEqual(order_areas.area_name(answer), "بغداد، المنصور، حي الاندلس، محلة 613")

    def test_karrada(self):
        answer = {
            "address": {
                "neighbourhood": "محلة 915",
                "quarter": "الجامعة",
                "subdistrict": "ناحية الكرادة",
                "city_district": "قضاء الرصافة",
                "city": "بغداد",
            }
        }
        self.assertEqual(order_areas.area_name(answer), "بغداد، الكرادة، الجامعة، محلة 915")

    def test_skips_the_district_centre_and_repeats(self):
        answer = {
            "address": {
                "neighbourhood": "محلة 211",
                "quarter": "الكندي",
                "suburb": "ناحية مرکز قضاء الکرخ",
                "municipality": "بلدية الكرخ",
                "city": "بغداد",
            }
        }
        self.assertEqual(order_areas.area_name(answer), "بغداد، الكرخ، الكندي، محلة 211")
        answer = {"address": {"quarter": "المنصور", "suburb": "المنصور", "city": "بغداد"}}
        self.assertEqual(order_areas.area_name(answer), "بغداد، المنصور")

    def test_nothing_known(self):
        self.assertIsNone(order_areas.area_name({"error": "Unable to geocode"}))
        self.assertIsNone(order_areas.area_name({"address": {"road": "طريق"}}))
        self.assertIsNone(order_areas.area_name([]))


class LookUpTests(unittest.TestCase):
    def test_asks_in_arabic_and_names_itself(self):
        body = json.dumps({"address": {"suburb": "المنصور", "city": "بغداد"}}).encode()
        with mock.patch("urllib.request.urlopen", return_value=io.BytesIO(body)) as urlopen:
            self.assertEqual(order_areas.look_up(33.3, 44.4), "بغداد، المنصور")
        request = urlopen.call_args.args[0]
        self.assertIn("accept-language=ar", request.full_url)
        self.assertIn("lat=33.300000", request.full_url)
        self.assertIn("lon=44.400000", request.full_url)
        self.assertTrue(request.get_header("User-agent").startswith("Mooda-API"))


class ClaimTests(unittest.TestCase):
    def test_recent_pinned_orders_not_looked_up(self):
        cursor = mock.Mock()
        cursor.fetchall.return_value = [("s1", "ORD-1", PIN)]
        self.assertEqual(order_areas.claim_pinned_orders(cursor), [("s1", "ORD-1", PIN)])
        sql, params = cursor.execute.call_args.args
        self.assertEqual(params, (14, 20))
        self.assertIn("NOT (data ? 'areaLookedUpAt')", sql)
        self.assertIn("deleted_at IS NULL", sql)
        self.assertIn("FOR UPDATE SKIP LOCKED", sql)


def fake_database(cursor):
    @contextmanager
    def open_database():
        connection = mock.MagicMock()
        connection.cursor.return_value.__enter__.return_value = cursor
        yield connection

    return open_database


class NamePinnedOrdersTests(unittest.TestCase):
    def setUp(self):
        self.cursor = mock.Mock()
        self.cursor.fetchall.return_value = [("s1", "ORD-1", PIN), ("s1", "ORD-2", PIN)]
        patcher = mock.patch.object(order_areas, "open_database", fake_database(self.cursor))
        patcher.start()
        self.addCleanup(patcher.stop)

    def sql_run(self):
        return [call.args[0] for call in self.cursor.execute.call_args_list]

    def test_saves_each_name_one_second_apart(self):
        sleep = mock.Mock()
        with mock.patch.object(order_areas, "look_up", return_value="المنصور، بغداد"):
            self.assertEqual(order_areas.name_pinned_orders(sleep=sleep), 2)
        sleep.assert_called_once_with(order_areas.LOOKUP_GAP_SECONDS)
        saves = [sql for sql in self.sql_run() if "location' = %s" in sql]
        self.assertEqual(len(saves), 2)

    def test_no_name_found_stays_marked(self):
        with mock.patch.object(order_areas, "look_up", return_value=None):
            self.assertEqual(order_areas.name_pinned_orders(sleep=mock.Mock()), 0)
        self.assertFalse(any("- 'areaLookedUpAt'" in sql for sql in self.sql_run()))

    def test_unreachable_unmarks_the_rest_for_next_time(self):
        error = urllib.error.URLError("down")
        with mock.patch.object(order_areas, "look_up", side_effect=error) as look_up:
            self.assertEqual(order_areas.name_pinned_orders(sleep=mock.Mock()), 0)
        look_up.assert_called_once()
        unclaims = [
            call.args[1]
            for call in self.cursor.execute.call_args_list
            if "- 'areaLookedUpAt'" in call.args[0]
        ]
        self.assertEqual(unclaims, [("s1", "ORD-1"), ("s1", "ORD-2")])


if __name__ == "__main__":
    unittest.main()
