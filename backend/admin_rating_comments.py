"""The admin Comments page: the customers' rating comments of every store, and hiding an
abusive one.

GET  /api/admin/rating-comments?show=visible|hidden&q=&offset=
                                   50 at a time, newest first. q: part of the comment or
                                   the store's name.
POST /api/admin/rating-comments/hide    {storeId, reference, reason}
POST /api/admin/rating-comments/unhide  {storeId, reference}

Hiding moves the comment off the order into wasl_hidden_rating_comments (migration 0041):
the order keeps its stars, but its comment is empty, so neither the seller site (Ratings
page, order details) nor the app shows it. Showing it again moves it back. Both actions go
into the store's activity log (without the comment).
"""

import re
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, StringConstraints

from backend.admin_activity import record_admin_activity
from backend.auth import require_admin
from backend.database import open_database
from backend.observability import log_event

router = APIRouter(prefix="/api/admin/rating-comments", tags=["admin"])

PAGE = 50
StoreId = Annotated[str, StringConstraints(min_length=1, max_length=128)]
Reference = Annotated[str, StringConstraints(min_length=1, max_length=60)]


def when(value) -> str | None:
    return value.isoformat() if value else None


@router.get("")
def list_comments(
    show: Literal["visible", "hidden"] = "visible",
    q: Annotated[str, Query(max_length=60)] = "",
    offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
    _admin: str = Depends(require_admin),
):
    values = {
        "q": q.strip(),
        "text": "%" + re.sub(r"([\\%_])", r"\\\1", q.strip()) + "%",
        "limit": PAGE + 1,
        "offset": offset,
    }
    with open_database() as connection:
        with connection.cursor() as cursor:
            if show == "visible":
                cursor.execute(
                    """
                    SELECT o.store_id, s.name, o.reference, o.data ->> 'customer',
                           o.data #> '{rating,store}', o.data #>> '{rating,comment}',
                           o.data #>> '{rating,ratedAt}', NULL, NULL, NULL
                    FROM wasl_orders AS o
                    JOIN wasl_stores AS s ON s.id = o.store_id
                    WHERE o.deleted_at IS NULL
                      AND coalesce(o.data #>> '{rating,comment}', '') <> ''
                      AND (%(q)s = '' OR o.data #>> '{rating,comment}' ILIKE %(text)s
                           OR s.name ILIKE %(text)s)
                    ORDER BY o.data #>> '{rating,ratedAt}' DESC, o.store_id, o.reference
                    LIMIT %(limit)s OFFSET %(offset)s
                    """,
                    values,
                )
            else:
                cursor.execute(
                    """
                    SELECT h.store_id, s.name, h.order_reference, o.data ->> 'customer',
                           o.data #> '{rating,store}', h.comment,
                           o.data #>> '{rating,ratedAt}', h.hidden_at, h.reason, h.hidden_by
                    FROM wasl_hidden_rating_comments AS h
                    JOIN wasl_stores AS s ON s.id = h.store_id
                    LEFT JOIN wasl_orders AS o
                      ON o.store_id = h.store_id AND o.reference = h.order_reference
                    WHERE (%(q)s = '' OR h.comment ILIKE %(text)s OR s.name ILIKE %(text)s)
                    ORDER BY h.hidden_at DESC, h.store_id, h.order_reference
                    LIMIT %(limit)s OFFSET %(offset)s
                    """,
                    values,
                )
            rows = cursor.fetchall()
    items = [
        {
            "storeId": store_id,
            "storeName": store_name,
            "reference": reference,
            "customer": customer or "",
            "stars": stars,
            "comment": comment or "",
            "ratedAt": rated_at,
            "hidden": (
                {"at": when(hidden_at), "reason": reason or "", "by": hidden_by or ""}
                if hidden_at
                else None
            ),
        }
        for (
            store_id,
            store_name,
            reference,
            customer,
            stars,
            comment,
            rated_at,
            hidden_at,
            reason,
            hidden_by,
        ) in rows[:PAGE]
    ]
    return {"items": items, "nextOffset": offset + PAGE if len(rows) > PAGE else None}


class HideRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    storeId: StoreId
    reference: Reference
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=300)]


class UnhideRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    storeId: StoreId
    reference: Reference


def lock_order(cursor, store_id: str, reference: str) -> str:
    """The order's comment ('' when none), the order locked."""
    cursor.execute(
        """
        SELECT coalesce(data #>> '{rating,comment}', '') FROM wasl_orders
        WHERE store_id = %s AND reference = %s AND deleted_at IS NULL
        FOR UPDATE
        """,
        (store_id, reference),
    )
    row = cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Order not found.")
    return row[0]


@router.post("/hide")
def hide_comment(request: HideRequest, admin: str = Depends(require_admin)):
    with open_database() as connection:
        with connection.cursor() as cursor:
            comment = lock_order(cursor, request.storeId, request.reference)
            if not comment:
                raise HTTPException(status_code=409, detail="This order has no comment to hide.")
            cursor.execute(
                """
                INSERT INTO wasl_hidden_rating_comments
                    (store_id, order_reference, comment, reason, hidden_by)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (store_id, order_reference) DO UPDATE
                SET comment = EXCLUDED.comment, reason = EXCLUDED.reason,
                    hidden_by = EXCLUDED.hidden_by, hidden_at = now()
                """,
                (request.storeId, request.reference, comment, request.reason, admin),
            )
            cursor.execute(
                """
                UPDATE wasl_orders SET data = jsonb_set(data, '{rating,comment}', '""')
                WHERE store_id = %s AND reference = %s
                """,
                (request.storeId, request.reference),
            )
            record_admin_activity(
                cursor,
                request.storeId,
                admin,
                "Rating comment hidden by Mooda",
                f"{request.reference}: {request.reason}",
            )
    log_event(
        "rating_comment_hidden",
        "Admin hid a rating comment",
        actor="admin",
        storeId=request.storeId,
        reference=request.reference,
    )
    return {"hidden": True}


@router.post("/unhide")
def unhide_comment(request: UnhideRequest, admin: str = Depends(require_admin)):
    with open_database() as connection:
        with connection.cursor() as cursor:
            lock_order(cursor, request.storeId, request.reference)
            cursor.execute(
                """
                DELETE FROM wasl_hidden_rating_comments
                WHERE store_id = %s AND order_reference = %s
                RETURNING comment
                """,
                (request.storeId, request.reference),
            )
            row = cursor.fetchone()
            if row is None:
                raise HTTPException(status_code=409, detail="This comment isn't hidden.")
            cursor.execute(
                """
                UPDATE wasl_orders SET data = jsonb_set(data, '{rating,comment}', to_jsonb(%s::text))
                WHERE store_id = %s AND reference = %s AND data ? 'rating'
                """,
                (row[0], request.storeId, request.reference),
            )
            record_admin_activity(
                cursor,
                request.storeId,
                admin,
                "Rating comment shown again by Mooda",
                f"{request.reference}.",
            )
    log_event(
        "rating_comment_unhidden",
        "Admin showed a hidden rating comment again",
        actor="admin",
        storeId=request.storeId,
        reference=request.reference,
    )
    return {"hidden": False}
