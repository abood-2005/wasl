from enum import StrEnum


class StoreRole(StrEnum):
    OWNER = "Owner"
    ADMIN = "Admin"
    SELLER = "Seller"
    ACCOUNTANT = "Accountant"


class Permission(StrEnum):
    VIEW_ORDERS = "view_orders"
    CREATE_ORDERS = "create_orders"
    UPDATE_ORDER_STATUS = "update_order_status"
    VIEW_PRODUCTS = "view_products"
    MANAGE_PRODUCTS = "manage_products"
    DELETE_PRODUCTS = "delete_products"
    VIEW_SETTLEMENTS = "view_settlements"
    RECORD_RECEIPTS = "record_receipts"
    DELETE_RECEIPTS = "delete_receipts"
    RECORD_COURIER_STATEMENTS = "record_courier_statements"
    MANAGE_SETTINGS = "manage_settings"
    MANAGE_COUPONS = "manage_coupons"
    RESET_ACCOUNT_PASSWORDS = "reset_account_passwords"
    VIEW_ACTIVITY = "view_activity"


class StorePermissionPolicy:
    def __init__(self):
        self._rules = {
            StoreRole.OWNER: frozenset(Permission),
            StoreRole.ADMIN: frozenset(Permission),
            StoreRole.SELLER: frozenset(
                {
                    Permission.VIEW_ORDERS,
                    Permission.CREATE_ORDERS,
                    Permission.UPDATE_ORDER_STATUS,
                    Permission.VIEW_PRODUCTS,
                    Permission.MANAGE_PRODUCTS,
                }
            ),
            StoreRole.ACCOUNTANT: frozenset(
                {
                    Permission.VIEW_ORDERS,
                    Permission.VIEW_PRODUCTS,
                    Permission.VIEW_SETTLEMENTS,
                    Permission.RECORD_RECEIPTS,
                    Permission.DELETE_RECEIPTS,
                    Permission.RECORD_COURIER_STATEMENTS,
                }
            ),
        }

    def allows(self, role: str, permission: Permission) -> bool:
        try:
            store_role = StoreRole(role)
        except ValueError:
            return False  # unknown role gets nothing
        return permission in self._rules[store_role]


policy = StorePermissionPolicy()
