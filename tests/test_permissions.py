import unittest

from backend.permissions import Permission, StorePermissionPolicy, StoreRole


class StorePermissionPolicyTests(unittest.TestCase):
    def setUp(self):
        self.policy = StorePermissionPolicy()

    def test_owner_has_every_permission(self):
        for permission in Permission:
            with self.subTest(permission=permission):
                self.assertTrue(self.policy.allows(StoreRole.OWNER, permission))

    def test_seller_can_view_and_manage_products(self):
        self.assertTrue(
            self.policy.allows(StoreRole.SELLER, Permission.VIEW_PRODUCTS)
        )
        self.assertTrue(
            self.policy.allows(StoreRole.SELLER, Permission.MANAGE_PRODUCTS)
        )

    def test_seller_cannot_manage_settlements_or_settings(self):
        for permission in (
            Permission.VIEW_SETTLEMENTS,
            Permission.RECORD_RECEIPTS,
            Permission.RECORD_COURIER_STATEMENTS,
            Permission.MANAGE_SETTINGS,
        ):
            with self.subTest(permission=permission):
                self.assertFalse(self.policy.allows(StoreRole.SELLER, permission))

    def test_accountant_can_view_but_not_manage_products(self):
        self.assertTrue(
            self.policy.allows(StoreRole.ACCOUNTANT, Permission.VIEW_PRODUCTS)
        )
        self.assertFalse(
            self.policy.allows(StoreRole.ACCOUNTANT, Permission.MANAGE_PRODUCTS)
        )

    def test_accountant_can_manage_settlements(self):
        for permission in (
            Permission.VIEW_SETTLEMENTS,
            Permission.RECORD_RECEIPTS,
            Permission.RECORD_COURIER_STATEMENTS,
        ):
            with self.subTest(permission=permission):
                self.assertTrue(
                    self.policy.allows(StoreRole.ACCOUNTANT, permission)
                )


if __name__ == "__main__":
    unittest.main()