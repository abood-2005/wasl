"""The admin Events page: events such as Christmas, each a collection of products in the app
that a Home banner can open.

GET    /api/admin/events                       Every event, newest first, with how many
                                               products wait, are approved or refused.
POST   /api/admin/events                       {nameEn, nameAr, startsOn, endsOn}
PUT    /api/admin/events/{id}                  The same fields: changed.
DELETE /api/admin/events/{id}                  Deleted with its products' requests; banners
                                               that opened it are hidden.
GET    /api/admin/events/{id}/products?status=waiting|approved|refused
                                               100 at a time, oldest request first; "next"
                                               (or null) is sent back as afterAskedAt,
                                               afterStore and afterProduct for the next ones.
POST   /api/admin/events/{id}/products/{store_id}/{product_id}   {decision: approve | refuse}
GET    /api/admin/events/{id}/orders           The event's orders, newest first (EVENT_LINES).

Sellers ask to add their products on the seller site (backend/store_events.py) from the
moment an event is made until its last day. A product shows in the app only once approved
here, and only while the event runs (first to last day, Baghdad time).
"""

import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator

from backend.admin_activity import record_admin_activity, record_mooda_activity
from backend.auth import require_admin
from backend.database import open_database
from backend.events import TODAY
from backend.observability import log_event
from backend.short_cache import forget_all

router = APIRouter(prefix="/api/admin/events", tags=["admin"])

NOT_FOUND = "Event not found."
# An event's order lines: only the pieces added to the cart from the event's page (the app
# sends it; backend/events.py mark_event_lines saves "eventId" on the line). `ev` is the event.
EVENT_LINES = """
    FROM wasl_orders AS o
    CROSS JOIN LATERAL jsonb_array_elements(
        CASE WHEN jsonb_typeof(o.data -> 'lines') = 'array' THEN o.data -> 'lines'
             ELSE '[]'::jsonb END
    ) AS line
    WHERE o.deleted_at IS NULL AND o.data ->> 'source' = 'app'
      AND o.created_at >= ev.starts_on - interval '1 day'
      AND line ->> 'eventId' = ev.id
"""
# Order lines shown at most (the newest).
MAX_ORDER_LINES = 1000
# Products shown at a time on the review list; "Show more" adds the next ones.
PAGE_SIZE = 100

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=40)]


class EventRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nameEn: Name
    nameAr: Name
    startsOn: date
    endsOn: date

    @model_validator(mode="after")
    def check_days(self):
        if self.endsOn < self.startsOn:
            raise ValueError("The last day can't be before the first day.")
        return self


class DecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["approve", "refuse"]


def event_json(row) -> dict:
    event_id, name_en, name_ar, starts_on, ends_on, waiting, approved, refused, today = row
    state = "upcoming" if starts_on > today else "ended" if ends_on < today else "running"
    return {
        "id": event_id,
        "nameEn": name_en,
        "nameAr": name_ar,
        "startsOn": starts_on.isoformat(),
        "endsOn": ends_on.isoformat(),
        "state": state,
        "waiting": waiting,
        "approved": approved,
        "refused": refused,
    }


@router.get("")
def list_events(_admin: str = Depends(require_admin)):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT ev.id, ev.name_en, ev.name_ar, ev.starts_on, ev.ends_on,
                       count(*) FILTER (WHERE ep.status = 'waiting'),
                       count(*) FILTER (WHERE ep.status = 'approved'),
                       count(*) FILTER (WHERE ep.status = 'refused'),
                       {TODAY}
                FROM wasl_events AS ev
                LEFT JOIN wasl_event_products AS ep ON ep.event_id = ev.id
                GROUP BY ev.id
                ORDER BY ev.starts_on DESC, ev.id
                """
            )
            rows = cursor.fetchall()
            # Each event's orders, cancelled ones left out.
            cursor.execute(
                f"""
                SELECT ev.id, count(DISTINCT (o.store_id, o.reference))
                FROM wasl_events AS ev
                CROSS JOIN LATERAL (SELECT o.store_id, o.reference, o.status {EVENT_LINES}) AS o
                WHERE o.status IS DISTINCT FROM 'Cancelled'
                GROUP BY ev.id
                """
            )
            orders = dict(cursor.fetchall())
    return {"items": [{**event_json(row), "orders": orders.get(row[0], 0)} for row in rows]}


@router.get("/{event_id}/orders")
def list_event_orders(event_id: str, _admin: str = Depends(require_admin)):
    """Each order with the event's products in it: store, order number, when, status and
    those products (name, size, colour, pieces, price)."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1 FROM wasl_events WHERE id = %s", (event_id,))
            if cursor.fetchone() is None:
                raise HTTPException(status_code=404, detail=NOT_FOUND)
            cursor.execute(
                f"""
                SELECT o.store_id, s.name, o.reference, o.created_at, o.status,
                       line ->> 'name', line ->> 'size', line ->> 'color',
                       coalesce((line ->> 'quantity')::int, 0),
                       coalesce((line ->> 'priceIqd')::int, 0)
                FROM wasl_events AS ev
                CROSS JOIN LATERAL (
                    SELECT o.store_id, o.reference, o.created_at, o.status, line {EVENT_LINES}
                ) AS o
                JOIN wasl_stores AS s ON s.id = o.store_id
                WHERE ev.id = %s
                ORDER BY o.created_at DESC, o.store_id, o.reference
                LIMIT %s
                """,
                (event_id, MAX_ORDER_LINES + 1),
            )
            rows = cursor.fetchall()
    orders: dict = {}
    for row in rows[:MAX_ORDER_LINES]:
        store_id, store, reference, created_at, status, name, size, color, pieces, price = row
        order = orders.setdefault(
            (store_id, reference),
            {
                "storeId": store_id,
                "storeName": store,
                "reference": reference,
                "createdAt": created_at.isoformat() if created_at else None,
                "status": status,
                "products": [],
                "productsIqd": 0,
            },
        )
        order["products"].append(
            {
                "name": name or "Product",
                "size": size,
                "color": color,
                "pieces": pieces,
                "priceIqd": price,
            }
        )
        order["productsIqd"] += pieces * price
    items = list(orders.values())
    counted = [order for order in items if order["status"] != "Cancelled"]
    return {
        "items": items,
        "orders": len(counted),
        "productsIqd": sum(order["productsIqd"] for order in counted),
        "limited": len(rows) > MAX_ORDER_LINES,
    }


def event_text(request: EventRequest) -> str:
    return f"{request.nameEn} / {request.nameAr}, {request.startsOn} to {request.endsOn}"


@router.post("", status_code=201)
def add_event(request: EventRequest, admin: str = Depends(require_admin)):
    event_id = uuid.uuid4().hex
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO wasl_events (id, name_en, name_ar, starts_on, ends_on)
                VALUES (%s, %s, %s, %s, %s)
                """,
                (event_id, request.nameEn, request.nameAr, request.startsOn, request.endsOn),
            )
            record_mooda_activity(cursor, admin, "Event added", event_text(request))
    log_event("event_added", "Admin added an event", actor="admin", eventId=event_id)
    return {"id": event_id}


@router.put("/{event_id}")
def update_event(event_id: str, request: EventRequest, admin: str = Depends(require_admin)):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE wasl_events SET name_en = %s, name_ar = %s, starts_on = %s, ends_on = %s
                WHERE id = %s RETURNING id
                """,
                (request.nameEn, request.nameAr, request.startsOn, request.endsOn, event_id),
            )
            if cursor.fetchone() is None:
                raise HTTPException(status_code=404, detail=NOT_FOUND)
            record_mooda_activity(cursor, admin, "Event changed", event_text(request))
    forget_all()
    log_event("event_changed", "Admin changed an event", actor="admin", eventId=event_id)
    return {"id": event_id}


@router.delete("/{event_id}", status_code=204)
def delete_event(event_id: str, admin: str = Depends(require_admin)):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute("DELETE FROM wasl_events WHERE id = %s RETURNING name_en", (event_id,))
            row = cursor.fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail=NOT_FOUND)
            record_mooda_activity(cursor, admin, "Event deleted", row[0])
            # A banner about the event would open nothing now: hidden, to change or delete.
            cursor.execute(
                """
                UPDATE wasl_banners SET link_kind = 'none', link_target = NULL, shown = false
                WHERE link_kind = 'event' AND link_target = %s
                """,
                (event_id,),
            )
    forget_all()
    log_event("event_deleted", "Admin deleted an event", actor="admin", eventId=event_id)


@router.get("/{event_id}/products")
def list_event_products(
    event_id: str,
    status: Literal["waiting", "approved", "refused"] = "waiting",
    afterAskedAt: datetime | None = None,
    afterStore: str | None = None,
    afterProduct: str | None = None,
    _admin: str = Depends(require_admin),
):
    # The last product shown: the next page starts after it, so a decision taken meanwhile
    # (which takes a product off this list) can't make one be skipped.
    after = (afterAskedAt, afterStore, afterProduct)
    if any(value is None for value in after) and any(value is not None for value in after):
        raise HTTPException(
            status_code=422,
            detail="Send all three of afterAskedAt, afterStore and afterProduct, or none.",
        )
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1 FROM wasl_events WHERE id = %s", (event_id,))
            if cursor.fetchone() is None:
                raise HTTPException(status_code=404, detail=NOT_FOUND)
            cursor.execute(
                """
                SELECT ep.store_id, ep.product_id, s.name, p.name, p.price_iqd, p.stock,
                       p.photo_version IS NOT NULL,
                       p.deleted_at IS NOT NULL OR p.hidden_at IS NOT NULL,
                       ep.asked_at
                FROM wasl_event_products AS ep
                JOIN wasl_products AS p ON p.store_id = ep.store_id AND p.id = ep.product_id
                JOIN wasl_stores AS s ON s.id = ep.store_id
                WHERE ep.event_id = %s AND ep.status = %s
                  AND (%s::timestamptz IS NULL
                       OR (ep.asked_at, ep.store_id, ep.product_id) > (%s::timestamptz, %s, %s))
                ORDER BY ep.asked_at, ep.store_id, ep.product_id
                LIMIT %s
                """,
                (event_id, status, afterAskedAt, *after, PAGE_SIZE + 1),
            )
            rows = cursor.fetchall()
    more = len(rows) > PAGE_SIZE
    rows = rows[:PAGE_SIZE]
    last = rows[-1] if more else None
    return {
        "next": (
            {"askedAt": last[8].isoformat(), "storeId": last[0], "productId": last[1]}
            if last
            else None
        ),
        "items": [
            {
                "storeId": store_id,
                "productId": product_id,
                "storeName": store_name,
                "name": name,
                "priceIqd": price,
                "stock": stock,
                "hasPhoto": has_photo,
                # Deleted or hidden by the seller or the admin: not shown in the app anyway.
                "notShown": not_shown,
                "askedAt": asked_at.isoformat(),
            }
            for (
                store_id,
                product_id,
                store_name,
                name,
                price,
                stock,
                has_photo,
                not_shown,
                asked_at,
            ) in rows
        ],
    }


@router.post("/{event_id}/products/{store_id}/{product_id}")
def decide(
    event_id: str,
    store_id: str,
    product_id: str,
    request: DecisionRequest,
    admin: str = Depends(require_admin),
):
    status = "approved" if request.decision == "approve" else "refused"
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE wasl_event_products SET status = %s, decided_at = now()
                WHERE event_id = %s AND store_id = %s AND product_id = %s
                RETURNING status
                """,
                (status, event_id, store_id, product_id),
            )
            if cursor.fetchone() is None:
                raise HTTPException(status_code=404, detail="This request was taken back.")
            # In the store's own log: the seller asked for it.
            cursor.execute(
                """
                SELECT p.name, e.name_en
                FROM wasl_products AS p, wasl_events AS e
                WHERE p.store_id = %s AND p.id = %s AND e.id = %s
                """,
                (store_id, product_id, event_id),
            )
            names = cursor.fetchone()
            if names is not None:
                record_admin_activity(
                    cursor,
                    store_id,
                    admin,
                    "Event product approved" if status == "approved" else "Event product refused",
                    f"{names[0]} in {names[1]}",
                )
    forget_all()
    log_event(
        "event_product_decided",
        "Admin decided on a product for an event",
        actor="admin",
        eventId=event_id,
        storeId=store_id,
        productId=product_id,
        status=status,
    )
    return {"status": status}
