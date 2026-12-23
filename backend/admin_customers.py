"""The admin Customers page: find an app customer, see their orders in every store, block or
unblock them, and delete their account when they ask.

GET  /api/admin/customers?q=&offset=  Every customer not blocked, newest first, 20 at a time;
                                      with q, only those matching the phone (any part, any form)
                                      or name. Blocked ones are in /all (the Database page).
GET  /api/admin/customers/watch       Customers to watch (not blocked): many cancelled orders,
                                      one phone with several accounts, or an invite code used on
                                      its owner's own phone. Each with why.
GET  /api/admin/customers/all         Every customer at once, blocked ones too, newest first (at
                                      most MAX_ALL), for the admin Database page.
GET  /api/admin/customers/{id}        Their account, their points and what they are worth, their
                                      exchange requests, their orders in every store, and each
                                      of those stores' Owner emails, to contact the store.
GET  /api/admin/customers/orders/timeline?storeId=&reference=
                                      One order's story from the activity log: placed, each
                                      status change (who and when), address changes, rating.
POST /api/admin/customers/{id}/block  Can't sign in or get a code; their phones are signed out.
POST /api/admin/customers/{id}/unblock
POST /api/admin/customers/{id}/delete The same as "Delete account" in the app.

Orders are the app orders of the account, and orders typed on a seller site with the same
phone number (however it was typed). Each order says the coupon it used, if any: its code,
whether it was a Mooda or a store coupon, and the discount it gave. Each action is written to the API log (without who or
why: the log never holds emails); a block keeps its reason and the admin's email on the customer.
"""

import re
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, StringConstraints

from backend.admin_activity import record_mooda_activity
from backend.auth import require_admin
from backend.customer_auth import ascii_digits, delete_customer
from backend.customer_tiers import delivered_orders, point_values, tier_for, value_of
from backend.database import open_database
from backend.observability import log_event
from backend.order_exchanges import choice_text
from backend.photo_store import forget
from backend.store_customers import PHONE

router = APIRouter(prefix="/api/admin/customers", tags=["admin"])

MAX_RESULTS = 20
# The most "Show more" can skip: past this, search by phone or name.
MAX_OFFSET = 10_000
MAX_ORDERS = 200
MAX_EXCHANGES = 100
# The most customers the Database page lists at once.
MAX_ALL = 5000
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
    q: Annotated[str, Query(max_length=60)] = "",
    offset: Annotated[int, Query(ge=0, le=MAX_OFFSET)] = 0,
    _admin: str = Depends(require_admin),
):
    """20 customers, newest first, from `offset`; `more` says whether others follow. Without
    q, every customer; 4 or more digits search the phone; else at least 2 letters the name."""
    q = q.strip()
    digits = phone_digits(q)
    if not q:
        condition = "TRUE"
    elif len(digits) >= 4:
        condition = "strpos(regexp_replace(c.phone, '[^0-9]', '', 'g'), %(digits)s) > 0"
    elif len(q) >= 2:
        condition = "c.name ILIKE %(name)s"
    else:
        raise HTTPException(422, "Type at least 2 letters or 4 digits.")
    name = "%" + re.sub(r"([\\%_])", r"\\\1", q) + "%"
    with open_database() as connection:
        with connection.cursor() as cursor:
            # `condition` is one of the fixed texts above. One more than a page is read, to
            # know whether "Show more" has more to show.
            cursor.execute(
                f"""
                SELECT c.id, c.name, c.phone, c.created_at, c.blocked_at,
                       (SELECT count(*) FROM wasl_orders AS o
                        WHERE o.customer_id = c.id AND o.deleted_at IS NULL),
                       (SELECT count(*) FROM wasl_orders AS o
                        WHERE o.customer_id = c.id AND o.deleted_at IS NULL
                          AND o.status = 'Delivered')
                FROM wasl_customers AS c
                WHERE c.deleted_at IS NULL AND c.blocked_at IS NULL AND {condition}
                ORDER BY c.created_at DESC, c.id DESC
                LIMIT %(limit)s OFFSET %(offset)s
                """,
                {"digits": digits, "name": name, "limit": MAX_RESULTS + 1, "offset": offset},
            )
            rows = cursor.fetchall()
    more = len(rows) > MAX_RESULTS
    rows = rows[:MAX_RESULTS]
    return {
        "more": more,
        "items": [
            {
                "id": customer_id,
                "name": name or "",
                "phone": phone,
                "joinedAt": when(joined),
                "blocked": blocked is not None,
                "orders": orders,
                # bronze, silver, gold, or None (backend/customer_tiers.py).
                "tier": tier_for(delivered),
            }
            for customer_id, name, phone, joined, blocked, orders, delivered in rows
        ],
    }


# Customers to watch: in the last WATCH_DAYS, at least CANCELLED_MANY cancelled app orders,
# or CANCELLED_SOME that are half or more of their orders; one phone with PHONE_ACCOUNTS or
# more accounts; an invite code used by another account on its owner's phone.
WATCH_DAYS = 90
CANCELLED_MANY = 3
CANCELLED_SOME = 2
PHONE_ACCOUNTS = 3
MAX_WATCH = 100


def watch_reasons(cancelled_rows, phone_rows, invite_rows) -> dict[str, list[dict]]:
    """Each customer to watch and why, from the three checks' rows. Names come later:
    `others` lists the other accounts involved."""
    reasons: dict[str, list[dict]] = {}
    for customer_id, cancelled, total in cancelled_rows:
        reasons.setdefault(customer_id, []).append(
            {"kind": "cancelled", "cancelled": cancelled, "orders": total}
        )
    for _token, customer_ids in phone_rows:
        for customer_id in customer_ids:
            reasons.setdefault(customer_id, []).append(
                {
                    "kind": "phone",
                    "others": [other for other in customer_ids if other != customer_id],
                }
            )
    for inviter, friend in invite_rows:
        reasons.setdefault(inviter, []).append({"kind": "inviteUsedOnOwnPhone", "others": [friend]})
        reasons.setdefault(friend, []).append(
            {"kind": "usedInviteOnSamePhone", "others": [inviter]}
        )
    return reasons


@router.get("/watch")
def customers_to_watch(_admin: str = Depends(require_admin)):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT customer_id,
                       count(*) FILTER (WHERE status = 'Cancelled') AS cancelled,
                       count(*)
                FROM wasl_orders
                WHERE customer_id IS NOT NULL AND deleted_at IS NULL
                  AND created_at >= now() - make_interval(days => %(days)s)
                GROUP BY customer_id
                HAVING count(*) FILTER (WHERE status = 'Cancelled') >= %(many)s
                    OR (count(*) FILTER (WHERE status = 'Cancelled') >= %(some)s
                        AND count(*) FILTER (WHERE status = 'Cancelled') * 2 >= count(*))
                """,
                {"days": WATCH_DAYS, "many": CANCELLED_MANY, "some": CANCELLED_SOME},
            )
            cancelled_rows = cursor.fetchall()
            cursor.execute(
                """
                SELECT token, array_agg(customer_id ORDER BY first_seen)
                FROM wasl_device_accounts
                GROUP BY token
                HAVING count(*) >= %s
                """,
                (PHONE_ACCOUNTS,),
            )
            phone_rows = cursor.fetchall()
            # An invite code (its owner: invite_of) on the order of another account that signed
            # in on one of the owner's phones.
            cursor.execute(
                """
                SELECT DISTINCT c.invite_of, o.customer_id
                FROM wasl_orders AS o
                JOIN wasl_coupons AS c ON c.id = o.coupon_id
                WHERE c.invite_of IS NOT NULL AND o.customer_id IS NOT NULL
                  AND o.customer_id <> c.invite_of AND o.deleted_at IS NULL
                  AND EXISTS (
                      SELECT 1
                      FROM wasl_device_accounts AS owner
                      JOIN wasl_device_accounts AS friend ON friend.token = owner.token
                      WHERE owner.customer_id = c.invite_of AND friend.customer_id = o.customer_id
                  )
                """
            )
            invite_rows = cursor.fetchall()
            reasons = watch_reasons(cancelled_rows, phone_rows, invite_rows)
            involved = set(reasons)
            for found in reasons.values():
                for reason in found:
                    involved.update(reason.get("others", []))
            cursor.execute(
                """
                SELECT id, name, phone, created_at, blocked_at
                FROM wasl_customers
                WHERE id = ANY(%s) AND deleted_at IS NULL
                """,
                (sorted(involved),),
            )
            people = {row[0]: row for row in cursor.fetchall()}

    def who(customer_id: str) -> dict:
        row = people.get(customer_id)
        name, phone = (row[1] or "", row[2]) if row else ("", "")
        return {"id": customer_id, "name": name, "phone": phone}

    items = []
    for customer_id, found in reasons.items():
        row = people.get(customer_id)
        # Blocked customers are on the Database page already.
        if row is None or row[4] is not None:
            continue
        items.append(
            {
                "id": customer_id,
                "name": row[1] or "",
                "phone": row[2],
                "joinedAt": when(row[3]),
                "reasons": [
                    {**reason, "others": [who(other) for other in reason["others"]]}
                    if "others" in reason
                    else reason
                    for reason in found
                ],
            }
        )
    items.sort(key=lambda item: (-len(item["reasons"]), item["joinedAt"] or ""), reverse=False)
    return {"items": items[:MAX_WATCH], "days": WATCH_DAYS}


@router.get("/all")
def all_customers(_admin: str = Depends(require_admin)):
    """Every customer, blocked ones too, newest first: the admin Database page."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT c.id, c.name, c.phone, c.created_at, c.blocked_at, c.blocked_reason,
                       (SELECT count(*) FROM wasl_orders AS o
                        WHERE o.customer_id = c.id AND o.deleted_at IS NULL),
                       (SELECT max(s.last_used_at) FROM wasl_customer_sessions AS s
                        WHERE s.customer_id = c.id)
                FROM wasl_customers AS c
                WHERE c.deleted_at IS NULL
                ORDER BY c.created_at DESC, c.id DESC
                LIMIT %s
                """,
                (MAX_ALL + 1,),
            )
            rows = cursor.fetchall()
    return {
        "limited": len(rows) > MAX_ALL,
        "items": [
            {
                "id": customer_id,
                "name": name or "",
                "phone": phone,
                "joinedAt": when(joined),
                "blocked": (
                    {"at": when(blocked_at), "reason": reason or ""} if blocked_at else None
                ),
                "orders": orders,
                "lastSeenAt": when(last_seen),
            }
            for customer_id, name, phone, joined, blocked_at, reason, orders, last_seen in rows[
                :MAX_ALL
            ]
        ],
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


def coupon_used(data: dict) -> dict | None:
    """The coupon an order used, as the order kept it when placed; None without one."""
    coupon = data.get("coupon")
    if not isinstance(coupon, dict) or not coupon.get("code"):
        return None
    return {
        "code": coupon["code"],
        "fromMooda": bool(coupon.get("fromMooda")),
        "discountIqd": data.get("discountIqd") or 0,
    }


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
        "coupon": coupon_used(data),
    }


def points_json(cursor, customer_id: str, tier: str | None) -> dict:
    """Their points, as the app shows them (backend/customer_points.py): never below 0, with
    what they owe apart, and what the balance is worth at their tier."""
    cursor.execute(
        "SELECT coalesce(sum(points), 0) FROM wasl_loyalty_points WHERE customer_id = %s",
        (customer_id,),
    )
    total = int(cursor.fetchone()[0])
    balance = max(0, total)
    iqd_per_point = value_of(point_values(cursor), tier)
    return {
        "balance": balance,
        "owed": max(0, -total),
        "iqdPerPoint": iqd_per_point,
        "valueIqd": balance * iqd_per_point,
    }


def customer_exchanges(cursor, customer_id: str) -> list[dict]:
    """Their exchange requests in every store: those waiting for an answer first, then the
    newest. status: requested, accepted, declined or cancelled (the customer withdrew it)."""
    cursor.execute(
        """
        SELECT e.store_id, s.name, e.order_reference, e.status, e.items, e.note,
               e.decline_reason, e.requested_at, e.answered_at
        FROM wasl_orders AS o
        JOIN wasl_exchanges AS e
          ON e.store_id = o.store_id AND e.order_reference = o.reference
        JOIN wasl_stores AS s ON s.id = o.store_id
        WHERE o.customer_id = %s AND o.deleted_at IS NULL
        ORDER BY e.status = 'requested' DESC, e.requested_at DESC, e.id DESC
        LIMIT %s
        """,
        (customer_id, MAX_EXCHANGES),
    )
    return [
        {
            "storeId": store_id,
            "storeName": store_name,
            "reference": reference,
            "status": exchange_status,
            "items": [
                {
                    "quantity": item["quantity"],
                    "name": item["name"],
                    "from": choice_text(item["fromSize"], item["fromColor"]),
                    "to": choice_text(item["toSize"], item["toColor"]),
                }
                for item in items
            ],
            "note": note or "",
            "declineReason": decline_reason or "",
            "requestedAt": when(requested_at),
            "answeredAt": when(answered_at),
        }
        for (
            store_id,
            store_name,
            reference,
            exchange_status,
            items,
            note,
            decline_reason,
            requested_at,
            answered_at,
        ) in cursor.fetchall()
    ]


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
            delivered = delivered_orders(cursor, customer_id)
            points = points_json(cursor, customer_id, tier_for(delivered))
            exchanges = customer_exchanges(cursor, customer_id)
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
            # Who to contact at each store: its Owners' emails.
            cursor.execute(
                """
                SELECT store_id, email FROM wasl_store_accounts
                WHERE store_id = ANY(%s) AND role = 'Owner' AND deleted_at IS NULL
                ORDER BY store_id, email
                """,
                (sorted({order["storeId"] for order in orders}),),
            )
            owners: dict[str, list[str]] = {}
            for store_id, email in cursor.fetchall():
                owners.setdefault(store_id, []).append(email)

    return {
        "id": customer_id,
        "name": name or "",
        "phone": phone,
        "joinedAt": when(joined),
        "lastSeenAt": when(last_seen),
        "signedInPhones": sessions,
        "tier": tier_for(delivered),
        "deliveredOrders": delivered,
        "points": points,
        "exchanges": exchanges,
        "blocked": (
            {"at": when(blocked_at), "reason": reason or "", "by": blocked_by or ""}
            if blocked_at
            else None
        ),
        "orders": orders,
        "storeOwners": owners,
    }


def actor_text(actor_type: str, role: str | None, email: str) -> str:
    """Who did it, for the timeline. A customer's entry holds their phone: shown as Customer."""
    if actor_type == "store":
        return f"{email} ({role})" if role else email
    return {"admin": "Mooda admin", "customer": "Customer", "system": "Mooda"}.get(
        actor_type, actor_type
    )


@router.get("/orders/timeline")
def order_timeline(
    store_id: Annotated[str, Query(alias="storeId", min_length=1, max_length=128)],
    reference: Annotated[str, Query(min_length=1, max_length=60)],
    _admin: str = Depends(require_admin),
):
    """The order's entries in its store's activity log, oldest first. Every entry about an
    order starts with its reference and ":" or " " ("ORD-12: New → Confirmed.")."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT created_at FROM wasl_orders WHERE store_id = %s AND reference = %s",
                (store_id, reference),
            )
            order = cursor.fetchone()
            if order is None:
                raise HTTPException(status_code=404, detail="Order not found.")
            cursor.execute(
                """
                SELECT at, action, details, actor_type, actor_role, actor_email
                FROM wasl_admin_activity
                WHERE store_id = %(store)s
                  AND at >= coalesce(%(placed)s, '-infinity'::timestamptz) - interval '1 minute'
                  AND left(details, length(%(ref)s) + 1) IN (%(ref)s || ':', %(ref)s || ' ')
                ORDER BY at, id
                LIMIT 100
                """,
                {"store": store_id, "placed": order[0], "ref": reference},
            )
            rows = cursor.fetchall()
    return {
        "items": [
            {
                "at": when(at),
                "action": action,
                "details": details,
                "by": actor_text(actor_type, role, email),
            }
            for at, action, details, actor_type, role, email in rows
        ]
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
            # By id only: the log is kept, and a phone number or name shouldn't outlive the
            # customer's account.
            record_mooda_activity(
                cursor, admin, "Customer blocked", f"Customer {customer_id}: {request.reason}"
            )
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
            record_mooda_activity(cursor, admin, "Customer unblocked", f"Customer {customer_id}")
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
            photo_keys = delete_customer(cursor, customer_id, row[2])
            record_mooda_activity(
                cursor, admin, "Customer account deleted", f"Customer {customer_id}"
            )
    forget(photo_keys)
    log_event(
        "customer_account_deleted",
        "Admin deleted an app customer's account",
        actor="admin",
        customerId=customer_id,
    )
