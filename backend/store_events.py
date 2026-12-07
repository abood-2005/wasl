"""Mooda's events on the seller site: a store asks to show its products in an event's
collection in the app, such as Christmas (the admin site makes the events,
backend/admin_events.py).

GET    /api/store/events                              Events that haven't ended, with this
                                                      store's products in each and their status.
PUT    /api/store/events/{id}/products               {productIds: [...]}: ask to add many at
                                                      once (the seller site's Events page).
PUT    /api/store/events/{id}/products/{product_id}   Ask to add the product (waiting).
DELETE /api/store/events/{id}/products/{product_id}   Take it out (or take back the request).

A product shows in the app only once Mooda approved it, and only while the event runs.
A refused product stays refused: asking again doesn't change it (taking it out and asking
again sends a new request).
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from backend.auth import require_permission
from backend.database import open_database
from backend.events import TODAY
from backend.permissions import Permission
from backend.short_cache import forget_all
from backend.store_helpers import record_store_activity

router = APIRouter(prefix="/api/store/events", tags=["store"])

EVENT_GONE = "This event has ended or was removed."
# The most products one request sends: the Events page sends a store's choice in parts.
MAX_AT_ONCE = 200

ProductId = Annotated[str, StringConstraints(min_length=1, max_length=128)]


class SendRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    productIds: list[ProductId] = Field(min_length=1, max_length=MAX_AT_ONCE)


def open_event(cursor, event_id: str) -> str:
    """The event's English name, if products can still be added to it."""
    cursor.execute(
        f"SELECT name_en FROM wasl_events WHERE id = %s AND ends_on >= {TODAY}", (event_id,)
    )
    row = cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail=EVENT_GONE)
    return row[0]


def own_product(cursor, identity: dict, product_id: str) -> str:
    cursor.execute(
        "SELECT name FROM wasl_products WHERE store_id = %s AND id = %s AND deleted_at IS NULL",
        (identity["store_id"], product_id),
    )
    row = cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Product not found.")
    return row[0]


@router.get("")
def list_events(identity: dict = Depends(require_permission(Permission.VIEW_PRODUCTS))):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT ev.id, ev.name_en, ev.name_ar, ev.starts_on, ev.ends_on,
                       coalesce(
                           jsonb_object_agg(ep.product_id, ep.status)
                               FILTER (WHERE ep.product_id IS NOT NULL),
                           '{{}}'::jsonb
                       )
                FROM wasl_events AS ev
                LEFT JOIN wasl_event_products AS ep
                    ON ep.event_id = ev.id AND ep.store_id = %s
                WHERE ev.ends_on >= {TODAY}
                GROUP BY ev.id
                ORDER BY ev.starts_on, ev.id
                """,
                (identity["store_id"],),
            )
            rows = cursor.fetchall()
    return [
        {
            "id": event_id,
            "nameEn": name_en,
            "nameAr": name_ar,
            "startsOn": starts_on.isoformat(),
            "endsOn": ends_on.isoformat(),
            # Product id -> "waiting", "approved" or "refused".
            "products": products,
        }
        for event_id, name_en, name_ar, starts_on, ends_on, products in rows
    ]


@router.put("/{event_id}/products")
def ask_to_add_many(
    event_id: str,
    request: SendRequest,
    identity: dict = Depends(require_permission(Permission.MANAGE_PRODUCTS)),
):
    """Ask to add each of the store's products chosen (deleted ones and other stores' are
    skipped). Returns every chosen product's status: one already sent keeps its own."""
    product_ids = list(dict.fromkeys(request.productIds))
    with open_database() as connection:
        with connection.cursor() as cursor:
            event_name = open_event(cursor, event_id)
            cursor.execute(
                """
                INSERT INTO wasl_event_products (event_id, store_id, product_id)
                SELECT %s, p.store_id, p.id
                FROM wasl_products AS p
                WHERE p.store_id = %s AND p.id = ANY(%s) AND p.deleted_at IS NULL
                ON CONFLICT DO NOTHING
                RETURNING product_id
                """,
                (event_id, identity["store_id"], product_ids),
            )
            sent = len(cursor.fetchall())
            cursor.execute(
                """
                SELECT product_id, status FROM wasl_event_products
                WHERE event_id = %s AND store_id = %s AND product_id = ANY(%s)
                """,
                (event_id, identity["store_id"], product_ids),
            )
            statuses = dict(cursor.fetchall())
            if sent:
                record_store_activity(
                    cursor,
                    identity,
                    "Products sent to an event",
                    f"{sent} product{'' if sent == 1 else 's'} sent to the {event_name} event, "
                    "for Mooda to approve.",
                )
    return {"sent": sent, "products": statuses}


@router.put("/{event_id}/products/{product_id}")
def ask_to_add(
    event_id: str,
    product_id: str,
    identity: dict = Depends(require_permission(Permission.MANAGE_PRODUCTS)),
):
    with open_database() as connection:
        with connection.cursor() as cursor:
            event_name = open_event(cursor, event_id)
            product_name = own_product(cursor, identity, product_id)
            cursor.execute(
                """
                INSERT INTO wasl_event_products (event_id, store_id, product_id)
                VALUES (%s, %s, %s)
                ON CONFLICT DO NOTHING
                RETURNING status
                """,
                (event_id, identity["store_id"], product_id),
            )
            added = cursor.fetchone()
            if added:
                record_store_activity(
                    cursor,
                    identity,
                    "Product sent to an event",
                    f"{product_name} sent to the {event_name} event, for Mooda to approve.",
                )
                return {"status": added[0]}
            cursor.execute(
                """
                SELECT status FROM wasl_event_products
                WHERE event_id = %s AND store_id = %s AND product_id = %s
                """,
                (event_id, identity["store_id"], product_id),
            )
            return {"status": cursor.fetchone()[0]}


@router.delete("/{event_id}/products/{product_id}", status_code=204)
def take_out(
    event_id: str,
    product_id: str,
    identity: dict = Depends(require_permission(Permission.MANAGE_PRODUCTS)),
):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                DELETE FROM wasl_event_products AS ep
                USING wasl_events AS ev, wasl_products AS p
                WHERE ep.event_id = %s AND ep.store_id = %s AND ep.product_id = %s
                  AND ev.id = ep.event_id AND p.store_id = ep.store_id AND p.id = ep.product_id
                RETURNING ev.name_en, p.name
                """,
                (event_id, identity["store_id"], product_id),
            )
            row = cursor.fetchone()
            if row is None:
                return
            record_store_activity(
                cursor,
                identity,
                "Product taken out of an event",
                f"{row[1]} taken out of the {row[0]} event.",
            )
    forget_all()
