"""The store's area (Karkh or Risafa, shown in the Mooda app): only Mooda sets it, in the admin
site (backend/admin_stores.py); the seller site's settings no longer change it."""

import unittest
from contextlib import contextmanager
from datetime import date
from unittest import mock

from backend import admin_stores, store_settings
from backend.store_models import CreateStoreRequest, SetStoreAreaRequest
from backend.store_settings import UpdateStoreSettingsRequest


class PretendDatabase:
    """Records every statement; answers `rows` to the store's lock."""

    def __init__(self, locked):
        self.locked = locked
        self.statements = []

    @contextmanager
    def open(self):
        database = self

        class Cursor:
            def execute(self, sql, values=None):
                database.statements.append((" ".join(sql.split()), values))

            def fetchone(self):
                last = database.statements[-1][0]
                if last.startswith("SELECT (now()"):
                    return (date(2026, 12, 9),)
                if last.startswith("SELECT totp_secret"):
                    return (True,)
                return None

        @contextmanager
        def cursor():
            yield Cursor()

        connection = mock.Mock()
        connection.cursor = cursor
        yield connection

    def updates(self):
        return [s for s in self.statements if s[0].startswith("UPDATE wasl_stores")]


class SellerSettingsTests(unittest.TestCase):
    def test_the_area_a_seller_page_sends_is_ignored(self):
        database = PretendDatabase(None)
        identity = {"store_id": "store-1", "email": "owner@gmail.com"}
        request = UpdateStoreSettingsRequest(storeName="Rose", requireTwoFactor=False, area="karkh")
        with (
            mock.patch.object(store_settings, "open_database", database.open),
            mock.patch.object(
                store_settings, "lock_active_store", return_value=("Rose", False)
            ) as locked,
            mock.patch.object(store_settings, "record_store_activity") as activity,
        ):
            answer = store_settings.update_store_settings(request, identity)
        self.assertEqual(answer, {"storeName": "Rose", "requireTwoFactor": False})
        self.assertNotIn("seller_profile", locked.call_args.kwargs["columns"])
        (update,) = database.updates()
        self.assertNotIn("seller_profile", update[0])
        activity.assert_not_called()


class AdminAreaTests(unittest.TestCase):
    def set_area(self, area, old_profile):
        database = PretendDatabase(None)
        with (
            mock.patch.object(admin_stores, "open_database", database.open),
            mock.patch.object(admin_stores, "lock_active_store", return_value=(old_profile,)),
            mock.patch.object(admin_stores, "record_admin_activity") as activity,
        ):
            answer = admin_stores.set_store_area(
                "store-1", SetStoreAreaRequest(area=area), actor_email="admin@mooda.company"
            )
        return answer, database.updates(), activity

    def test_setting_the_area(self):
        answer, (update,), activity = self.set_area("risafa", {"area": "karkh"})
        self.assertEqual(answer, {"area": "risafa"})
        self.assertEqual(update[1][0].obj, {"area": "risafa"})
        self.assertEqual(update[1][1], "store-1")
        self.assertEqual(
            activity.call_args.args[1:4], ("store-1", "admin@mooda.company", "Store area changed")
        )
        self.assertEqual(activity.call_args.args[4], "Karkh → Risafa.")

    def test_clearing_the_area(self):
        _, (update,), activity = self.set_area(None, {"area": "karkh", "deliveryFeeIqd": 5000})
        self.assertIn("seller_profile - 'area'", update[0])
        self.assertEqual(activity.call_args.args[4], "Karkh → not set.")

    def test_the_same_area_is_not_logged_again(self):
        _, _, activity = self.set_area("karkh", {"area": "karkh"})
        activity.assert_not_called()

    def test_only_karkh_or_risafa(self):
        for bad in ("mansour", "", 1):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                SetStoreAreaRequest(area=bad)
        with self.assertRaises(ValueError):
            SetStoreAreaRequest()

    def test_a_new_store_can_start_with_its_area(self):
        database = PretendDatabase(None)
        request = CreateStoreRequest(
            name="Rose",
            owner_name="Sara",
            owner_email="sara@gmail.com",
            amount_iqd=25000,
            delivery_fee_iqd=5000,
            area="karkh",
        )
        with (
            mock.patch.object(admin_stores, "open_database", database.open),
            mock.patch.object(admin_stores, "record_admin_activity") as activity,
        ):
            admin_stores.create_store(request, actor_email="admin@mooda.company")
        insert = next(s for s in database.statements if s[0].startswith("INSERT INTO wasl_stores"))
        self.assertEqual(insert[1][-1].obj, {"deliveryFeeIqd": 5000, "area": "karkh"})
        self.assertTrue(activity.call_args.args[4].endswith("; area Karkh"))


if __name__ == "__main__":
    unittest.main()
