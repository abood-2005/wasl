import unittest

from backend.permissions import Permission, StorePermissionPolicy, StoreRole


class StorePermissionPolicyTests(unittest.TestCase):
    def setUp(self):
        self.policy = StorePermissionPolicy()

    def test_roles_match_the_database_check_constraint(self):
        self.assertEqual(
            {role.value for role in StoreRole},
            {"Owner", "Admin", "Seller", "Accountant"},
        )

    def test_owner_and_admin_have_every_permission(self):
        for role in (StoreRole.OWNER, StoreRole.ADMIN):
            for permission in Permission:
                with self.subTest(role=role, permission=permission):
                    self.assertTrue(self.policy.allows(role, permission))

    def test_seller_can_work_with_orders_and_products(self):
        for permission in (
            Permission.VIEW_ORDERS,
            Permission.CREATE_ORDERS,
            Permission.UPDATE_ORDER_STATUS,
            Permission.VIEW_PRODUCTS,
            Permission.MANAGE_PRODUCTS,
        ):
            with self.subTest(permission=permission):
                self.assertTrue(self.policy.allows(StoreRole.SELLER, permission))

    def test_seller_cannot_delete_products_or_touch_money_or_settings(self):
        for permission in (
            Permission.DELETE_PRODUCTS,
            Permission.RESET_ACCOUNT_PASSWORDS,
            Permission.VIEW_SETTLEMENTS,
            Permission.RECORD_RECEIPTS,
            Permission.DELETE_RECEIPTS,
            Permission.DELETE_RECEIPTS,
            Permission.RECORD_COURIER_STATEMENTS,
            Permission.MANAGE_SETTINGS,
            Permission.MANAGE_COUPONS,
        ):
            with self.subTest(permission=permission):
                self.assertFalse(self.policy.allows(StoreRole.SELLER, permission))

    def test_accountant_can_view_but_not_change_products_or_orders(self):
        self.assertTrue(self.policy.allows(StoreRole.ACCOUNTANT, Permission.VIEW_PRODUCTS))
        for permission in (
            Permission.MANAGE_PRODUCTS,
            Permission.DELETE_PRODUCTS,
            Permission.CREATE_ORDERS,
            Permission.UPDATE_ORDER_STATUS,
            Permission.MANAGE_SETTINGS,
            Permission.MANAGE_COUPONS,
            Permission.RESET_ACCOUNT_PASSWORDS,
        ):
            with self.subTest(permission=permission):
                self.assertFalse(self.policy.allows(StoreRole.ACCOUNTANT, permission))

    def test_accountant_can_manage_settlements(self):
        for permission in (
            Permission.VIEW_SETTLEMENTS,
            Permission.RECORD_RECEIPTS,
            Permission.DELETE_RECEIPTS,
            Permission.RECORD_COURIER_STATEMENTS,
        ):
            with self.subTest(permission=permission):
                self.assertTrue(self.policy.allows(StoreRole.ACCOUNTANT, permission))

    def test_unknown_role_is_denied_instead_of_crashing(self):
        for permission in Permission:
            with self.subTest(permission=permission):
                self.assertFalse(self.policy.allows("Janitor", permission))
                self.assertFalse(self.policy.allows("", permission))


if __name__ == "__main__":
    unittest.main()
