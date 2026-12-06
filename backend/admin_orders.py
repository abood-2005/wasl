"""The admin Orders page: find an order by its reference in every store.

GET /api/admin/orders?reference=ORD-1038   (also "ord-1038" or just "1038")

Each store numbers its own orders, so the same reference can be in several stores: every
one is listed, with its store, its Owners' emails, where it goes, its products and its
status. An order the store deleted is listed too, marked. Its timeline comes from
/api/admin/customers/orders/timeline, as on the Customers page.
"""

import re
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from backend.admin_customers import when
from backend.auth import require_admin
from backend.database import open_database

router = APIRouter(prefix="/api/admin/orders", tags=["admin"])

MAX_ORDERS = 50


def normal_reference(text: str) -> str:
    """'ord-1038 ' -> 'ORD-1038'; '1038' -> 'ORD-1038'."""
    reference = re.sub(r"\s+", "", text).upper()
    return f"ORD-{reference}" if reference.isdigit() else reference


@router.get("")
def find_orders(
    reference: Annotated[str, Query(min_length=1, max_length=60)],
    _admin: str = Depends(require_admin),
):
    wanted = normal_reference(reference)
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT o.reference, o.store_id, s.name, o.data, o.customer_id, o.delivered_at,
                       o.deleted_at,
                       (SELECT string_agg(
                                   l.name
                                   || CASE WHEN l.color IS NULL AND l.size IS NULL THEN ''
                                           ELSE ' (' || concat_ws(', ', l.color, l.size) || ')'
                                      END
                                   || CASE WHEN l.quantity > 1 THEN ' × ' || l.quantity
                                           ELSE '' END,
                                   ', ' ORDER BY l.line)
                        FROM wasl_order_lines AS l
                        WHERE l.store_id = o.store_id AND l.order_reference = o.reference)
                FROM wasl_orders AS o
                JOIN wasl_stores AS s ON s.id = o.store_id
                WHERE upper(o.reference) = %s
                ORDER BY o.created_at DESC NULLS LAST, s.name
                LIMIT %s
                """,
                (wanted, MAX_ORDERS),
            )
            rows = cursor.fetchall()
            cursor.execute(
                """
                SELECT store_id, email FROM wasl_store_accounts
                WHERE store_id = ANY(%s) AND role = 'Owner' AND deleted_at IS NULL
                ORDER BY store_id, email
                """,
                (sorted({row[1] for row in rows}),),
            )
            owners: dict[str, list[str]] = {}
            for store_id, email in cursor.fetchall():
                owners.setdefault(store_id, []).append(email)

    orders = []
    for (
        order_reference,
        store_id,
        store_name,
        data,
        customer_id,
        delivered_at,
        deleted_at,
        lines,
    ) in rows:
        data = data if isinstance(data, dict) else {}
        orders.append(
            {
                "reference": order_reference,
                "storeId": store_id,
                "storeName": store_name,
                "source": "app" if customer_id else "seller site",
                "status": data.get("status"),
                "placedAt": data.get("createdAt"),
                "deliveredAt": when(delivered_at),
                "cancelledAt": data.get("cancelledAt"),
                "deletedAt": when(deleted_at),
                "customer": data.get("customer") or "",
                "phone": data.get("phone") or "",
                "address": data.get("address") or "",
                "area": data.get("area") or "",
                "products": lines or "",
                "productValueIqd": data.get("productValueIqd"),
                "deliveryFeeIqd": data.get("deliveryFeeIqd"),
            }
        )
    return {"reference": wanted, "orders": orders, "storeOwners": owners}
