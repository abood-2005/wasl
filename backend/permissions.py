from enum import StrEnum


class StoreRole(StrEnum):
    OWNER = "Owner"
    SELLER = "Seller"
    ACCOUNTANT = "Accountant"


class Permission(StrEnum):
    VIEW_ORDERS = "view_orders"
    UPDATE_ORDER_STATUS = "update_order_status"
    VIEW_PRODUCTS = "view_products"
    MANAGE_PRODUCTS = "manage_products"
    VIEW_SETTLEMENTS = "view_settlements"
    RECORD_RECEIPTS = "record_receipts"
    RECORD_COURIER_STATEMENTS = "record_courier_statements"
    MANAGE_SETTINGS = "manage_settings"


class StorePermissionPolicy:
    def __init__(self):
        self._rules = {
            StoreRole.OWNER: frozenset(Permission),
            StoreRole.SELLER: frozenset({
                Permission.VIEW_ORDERS,
                Permission.UPDATE_ORDER_STATUS,
                Permission.VIEW_PRODUCTS,
                Permission.MANAGE_PRODUCTS,
            }),
            StoreRole.ACCOUNTANT: frozenset({
                Permission.VIEW_ORDERS,
                Permission.VIEW_PRODUCTS,
                Permission.VIEW_SETTLEMENTS,
                Permission.RECORD_RECEIPTS,
                Permission.RECORD_COURIER_STATEMENTS,
            }),
        }

    def allows(self, role: StoreRole, permission: Permission) -> bool:
        return permission in self._rules[role]