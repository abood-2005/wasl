"""The admin Customers page: find an app customer, see their orders in every store, block or
unblock them, and delete their account when they ask.

GET  /api/admin/customers?q=          Search by phone (any part, any form) or name.
GET  /api/admin/customers/{id}        Their account and their orders in every store.
POST /api/admin/customers/{id}/block  Can't sign in or get a code; their phones are signed out.
POST /api/admin/customers/{id}/unblock
POST /api/admin/customers/{id}/delete The same as "Delete account" in the app.

Orders are the app orders of the account, and orders typed on a seller site with the same
phone number (however it was typed). Each action is written to the API log (without who or
why: the log never holds emails); a block keeps its reason and the admin's email on the customer.
"""

import re
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, StringConstraints

from backend.auth import require_admin
from backend.customer_auth import ascii_digits, delete_customer
from backend.database import open_database
from backend.observability import log_event
from backend.store_customers import PHONE

router = APIRouter(prefix="/api/admin/customers", tags=["admin"])

MAX_RESULTS = 20
MAX_ORDERS = 200
NOT_FOUND = "Customer not found."


def phone_digits(text: str) -> str:
    """A phone in the form PHONE (store_customers.py) gives: '0770 123 4567' -> '7701234567'."""
    digits = re.sub(r"[^0-9]", "", ascii_digits(text))
    digits = re.sub(r"^(00)?964", "", digits)
    return re.sub(r"^0", "", digits)


def when(value) -> str | None:
    return value.isoformat() if value else None


@router.get("")
def search_customers(
    q: Annotated[str, Query(min_length=2, max_length=60)],
    _admin: str = Depends(require_admin),
):
    """Up to 20 customers, newest first. 4 or more digits search the phone; else the name."""
    digits = phone_digits(q)
    if len(digits) >= 4:
        condition = "strpos(regexp_replace(c.phone, '[^0-9]', '', 'g'), %(digits)s) > 0"
    else:
        condition = "c.name ILIKE %(name)s"
    name = "%" + re.sub(r"([\\%_])", r"\\\1", q.strip()) + "%"
    with open_database() as connection:
        with connection.cursor() as cursor:
            # `condition` is one of the two fixed texts above.
            cursor.execute(
                f"""
                SELECT c.id, c.name, c.phone, c.created_at, c.blocked_at,
                       (SELECT count(*) FROM wasl_orders AS o
                        WHERE o.customer_id = c.id AND o.deleted_at IS NULL)
                FROM wasl_customers AS c
                WHERE c.deleted_at IS NULL AND {condition}
                ORDER BY c.created_at DESC
                LIMIT %(limit)s
                """,
                {"digits": digits, "name": name, "limit": MAX_RESULTS},
            )
            rows = cursor.fetchall()
    return {
        "items": [
            {
                "id": customer_id,
                "name": name or "",
                "phone": phone,
                "joinedAt": when(joined),
                "blocked": blocked is not None,
                "orders": orders,
            }
            for customer_id, name, phone, joined, blocked, orders in rows
        ]
    }


def find_customer(cursor, customer_id: str, *, lock: bool = False):
    cursor.execute(
        f"""
        SELECT id, name, phone, created_at, blocked_at, blocked_reason, blocked_by
        FROM wasl_customers
        WHERE id = %s AND deleted_at IS NULL
        {"FOR UPDATE" if lock else ""}
        """,
        (customer_id,),
    )
    row = cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return row


def order_json(row) -> dict:
    reference, store_id, store_name, data, from_app, delivered_at, lines = row
    data = data if isinstance(data, dict) else {}
    return {
        "reference": reference,
        "storeId": store_id,
        "storeName": store_name,
        "source": "app" if from_app else "seller site",
        "status": data.get("status"),
        "placedAt": data.get("createdAt"),
        "deliveredAt": when(delivered_at),
        "cancelledAt": data.get("cancelledAt"),
        "customer": data.get("customer") or "",
        "phone": data.get("phone") or "",
        "address": data.get("address") or "",
        "area": data.get("area") or "",
        "products": lines or "",
        "productValueIqd": data.get("productValueIqd"),
        "deliveryFeeIqd": data.get("deliveryFeeIqd"),
    }


@router.get("/{customer_id}")
def get_customer(customer_id: str, _admin: str = Depends(require_admin)):
    with open_database() as connection:
        with connection.cursor() as cursor:
            customer_id, name, phone, joined, blocked_at, reason, blocked_by = find_customer(
                cursor, customer_id
            )
            cursor.execute(
                """
                SELECT count(*), max(last_used_at)
                FROM wasl_customer_sessions WHERE customer_id = %s
                """,
                (customer_id,),
            )
            sessions, last_seen = cursor.fetchone()
            # The account's app orders and the seller-site orders with its phone number.
            cursor.execute(
                f"""
                SELECT o.reference, o.store_id, s.name, o.data, o.customer_id IS NOT NULL,
                       o.delivered_at,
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
                FROM (
                    SELECT * FROM wasl_orders
                    WHERE deleted_at IS NULL
                      AND (customer_id = %(id)s
                           OR (customer_id IS NULL AND {PHONE} = %(digits)s))
                ) AS o
                JOIN wasl_stores AS s ON s.id = o.store_id
                ORDER BY o.created_at DESC NULLS LAST, o.reference DESC
                LIMIT %(limit)s
                """,
                {"id": customer_id, "digits": phone_digits(phone), "limit": MAX_ORDERS},
            )
            orders = [order_json(row) for row in cursor.fetchall()]

    return {
        "id": customer_id,
        "name": name or "",
        "phone": phone,
        "joinedAt": when(joined),
        "lastSeenAt": when(last_seen),
        "signedInPhones": sessions,
        "blocked": (
            {"at": when(blocked_at), "reason": reason or "", "by": blocked_by or ""}
            if blocked_at
            else None
        ),
        "orders": orders,
    }


class BlockRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=300)]


@router.post("/{customer_id}/block")
def block_customer(customer_id: str, request: BlockRequest, admin: str = Depends(require_admin)):
    with open_database() as connection:
        with connection.cursor() as cursor:
            row = find_customer(cursor, customer_id, lock=True)
            if row[4] is not None:
                raise HTTPException(status_code=409, detail="This customer is already blocked.")
            cursor.execute(
                """
                UPDATE wasl_customers
                SET blocked_at = now(), blocked_reason = %s, blocked_by = %s
                WHERE id = %s
                """,
                (request.reason, admin, customer_id),
            )
            # Signed out on every phone at once; a new code can't be asked for.
            cursor.execute(
                "DELETE FROM wasl_customer_sessions WHERE customer_id = %s", (customer_id,)
            )
            cursor.execute("DELETE FROM wasl_customer_codes WHERE phone = %s", (row[2],))
    log_event(
        "customer_blocked",
        "Admin blocked an app customer",
        actor="admin",
        customerId=customer_id,
    )
    return {"blocked": True}


@router.post("/{customer_id}/unblock")
def unblock_customer(customer_id: str, admin: str = Depends(require_admin)):
    with open_database() as connection:
        with connection.cursor() as cursor:
            find_customer(cursor, customer_id, lock=True)
            cursor.execute(
                """
                UPDATE wasl_customers
                SET blocked_at = NULL, blocked_reason = NULL, blocked_by = NULL
                WHERE id = %s
                """,
                (customer_id,),
            )
    log_event(
        "customer_unblocked",
        "Admin unblocked an app customer",
        actor="admin",
        customerId=customer_id,
    )
    return {"blocked": False}


@router.post("/{customer_id}/delete", status_code=204)
def delete_customer_account(customer_id: str, admin: str = Depends(require_admin)):
    """For a customer who asks Mooda to delete their account. A blocked customer is unblocked
    first on purpose: deleting would otherwise let the number sign up again unnoticed."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            row = find_customer(cursor, customer_id, lock=True)
            if row[4] is not None:
                raise HTTPException(
                    status_code=409,
                    detail="Unblock this customer first: deleting lets the number sign up again.",
                )
            delete_customer(cursor, customer_id, row[2])
    log_event(
        "customer_account_deleted",
        "Admin deleted an app customer's account",
        actor="admin",
        customerId=customer_id,
    )
