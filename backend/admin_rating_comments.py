"""The admin Comments page: the customers' rating comments and photos of every store, and
hiding an abusive one.

GET  /api/admin/rating-comments?show=visible|hidden|reported&q=&offset=
                                   50 at a time, newest first (hidden: last hidden first;
                                   reported: open reports from the app, last reported first).
                                   q: part of the comment or the store's name.
GET  /api/admin/rating-comments/{store_id}/{reference}/photo   The photo, hidden or not.
POST /api/admin/rating-comments/hide          {storeId, reference, reason}
POST /api/admin/rating-comments/unhide        {storeId, reference}
POST /api/admin/rating-comments/hide-photo    {storeId, reference, reason}
POST /api/admin/rating-comments/unhide-photo  {storeId, reference}
POST /api/admin/rating-comments/close-reports {storeId, reference}   Done with its reports.

Hiding moves the comment off the order into wasl_hidden_rating_comments (migration 0041):
the order keeps its stars, but its comment is empty, so neither the seller site (Ratings
page, order details) nor the app shows it. Showing it again moves it back. Both actions go
into the store's activity log (without the comment).

A hidden photo stays in wasl_rating_photos (migration 0048) but leaves the order's rating, so
the seller site and the app no longer show it (backend/rating_photos.py); this page still
does. Showing it again puts it back.
"""

import re
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, ConfigDict, StringConstraints

from backend.admin_activity import record_admin_activity, record_mooda_activity
from backend.auth import require_admin
from backend.database import open_database
from backend.observability import log_event
from backend.store_helpers import photo_response

router = APIRouter(prefix="/api/admin/rating-comments", tags=["admin"])

PAGE = 50
StoreId = Annotated[str, StringConstraints(min_length=1, max_length=128)]
Reference = Annotated[str, StringConstraints(min_length=1, max_length=60)]


def when(value) -> str | None:
    return value.isoformat() if value else None


def hidden_json(hidden_at, reason, hidden_by) -> dict | None:
    if not hidden_at:
        return None
    return {"at": when(hidden_at), "reason": reason or "", "by": hidden_by or ""}


# The ratings each list shows, as (store_id, reference).
CHOSEN = {
    # A comment or a photo shown now (its other part may be hidden).
    "visible": """
        SELECT o.store_id, o.reference FROM wasl_orders AS o
        WHERE o.deleted_at IS NULL
          AND (coalesce(o.data #>> '{rating,comment}', '') <> ''
               OR o.data #> '{rating,photoVersion}' IS NOT NULL)
    """,
    # A hidden comment or a hidden photo.
    "hidden": """
        SELECT store_id, order_reference FROM wasl_hidden_rating_comments
        UNION
        SELECT store_id, order_reference FROM wasl_rating_photos WHERE hidden_at IS NOT NULL
    """,
    # Reported in the app (backend/content_reports.py), and Mooda isn't done with it.
    "reported": """
        SELECT DISTINCT store_id, order_reference FROM wasl_review_reports
        WHERE closed_at IS NULL
    """,
}
ORDER = {
    "visible": "o.data #>> '{rating,ratedAt}' DESC NULLS LAST",
    "hidden": "greatest(h.hidden_at, ph.hidden_at) DESC",
    "reported": "rep.last_at DESC",
}


@router.get("")
def list_comments(
    show: Literal["visible", "hidden", "reported"] = "visible",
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
            cursor.execute(
                f"""
                WITH chosen (store_id, reference) AS ({CHOSEN[show]})
                SELECT c.store_id, s.name, c.reference, o.data ->> 'customer',
                       o.data #> '{{rating,store}}',
                       coalesce(h.comment, o.data #>> '{{rating,comment}}', ''),
                       o.data #>> '{{rating,ratedAt}}', h.hidden_at, h.reason, h.hidden_by,
                       ph.photo_version, ph.hidden_at, ph.hidden_reason, ph.hidden_by,
                       (SELECT line ->> 'name' FROM jsonb_array_elements(o.data -> 'lines') AS line
                        WHERE line ->> 'productId' = o.data #>> '{{rating,photoProduct}}'
                        LIMIT 1),
                       rep.reasons
                FROM chosen AS c
                JOIN wasl_stores AS s ON s.id = c.store_id
                LEFT JOIN wasl_orders AS o
                  ON o.store_id = c.store_id AND o.reference = c.reference
                LEFT JOIN wasl_hidden_rating_comments AS h
                  ON h.store_id = c.store_id AND h.order_reference = c.reference
                LEFT JOIN wasl_rating_photos AS ph
                  ON ph.store_id = c.store_id AND ph.order_reference = c.reference
                LEFT JOIN LATERAL (
                    SELECT jsonb_object_agg(g.reason, g.n) AS reasons, max(g.last_at) AS last_at
                    FROM (SELECT reason, count(*) AS n, max(at) AS last_at
                          FROM wasl_review_reports
                          WHERE store_id = c.store_id AND order_reference = c.reference
                            AND closed_at IS NULL
                          GROUP BY reason) AS g
                ) AS rep ON true
                WHERE (%(q)s = ''
                       OR coalesce(h.comment, o.data #>> '{{rating,comment}}', '') ILIKE %(text)s
                       OR s.name ILIKE %(text)s)
                ORDER BY {ORDER[show]}, c.store_id, c.reference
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
            # The comment's hiding, if Mooda hid it.
            "hidden": hidden_json(hidden_at, reason, hidden_by),
            "photo": (
                {
                    "version": photo_version,
                    "hidden": hidden_json(photo_hidden_at, photo_reason, photo_hidden_by),
                    # The name of the product the photo is of, when the customer said.
                    "product": photo_product,
                }
                if photo_version
                else None
            ),
            # Open reports from the app, by reason: {"spam": 2}.
            "reports": reports or {},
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
            photo_version,
            photo_hidden_at,
            photo_reason,
            photo_hidden_by,
            photo_product,
            reports,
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


@router.get("/{store_id}/{reference}/photo")
def get_rating_photo(
    store_id: str,
    reference: str,
    v: str | None = Query(default=None, max_length=64),
    if_none_match: str | None = Header(default=None),
    _admin: str = Depends(require_admin),
):
    """The rating's photo, hidden or not."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT photo_key, photo_content_type, photo_version FROM wasl_rating_photos
                WHERE store_id = %s AND order_reference = %s
                """,
                (store_id, reference),
            )
            photo = cursor.fetchone()
    return photo_response(
        photo, requested_version=v, if_none_match=if_none_match, not_found="No photo."
    )


@router.post("/hide-photo")
def hide_photo(request: HideRequest, admin: str = Depends(require_admin)):
    with open_database() as connection:
        with connection.cursor() as cursor:
            lock_order(cursor, request.storeId, request.reference)
            cursor.execute(
                """
                UPDATE wasl_rating_photos
                SET hidden_at = now(), hidden_reason = %s, hidden_by = %s
                WHERE store_id = %s AND order_reference = %s AND hidden_at IS NULL
                RETURNING 1
                """,
                (request.reason, admin, request.storeId, request.reference),
            )
            if cursor.fetchone() is None:
                raise HTTPException(status_code=409, detail="This order has no photo to hide.")
            cursor.execute(
                """
                UPDATE wasl_orders SET data = data #- '{rating,photoVersion}'
                WHERE store_id = %s AND reference = %s
                """,
                (request.storeId, request.reference),
            )
            record_admin_activity(
                cursor,
                request.storeId,
                admin,
                "Rating photo hidden by Mooda",
                f"{request.reference}: {request.reason}",
            )
    log_event(
        "rating_photo_hidden",
        "Admin hid a rating photo",
        actor="admin",
        storeId=request.storeId,
        reference=request.reference,
    )
    return {"hidden": True}


@router.post("/unhide-photo")
def unhide_photo(request: UnhideRequest, admin: str = Depends(require_admin)):
    with open_database() as connection:
        with connection.cursor() as cursor:
            lock_order(cursor, request.storeId, request.reference)
            cursor.execute(
                """
                UPDATE wasl_rating_photos
                SET hidden_at = NULL, hidden_reason = NULL, hidden_by = NULL
                WHERE store_id = %s AND order_reference = %s AND hidden_at IS NOT NULL
                RETURNING photo_version
                """,
                (request.storeId, request.reference),
            )
            row = cursor.fetchone()
            if row is None:
                raise HTTPException(status_code=409, detail="This photo isn't hidden.")
            cursor.execute(
                """
                UPDATE wasl_orders
                SET data = jsonb_set(data, '{rating,photoVersion}', to_jsonb(%s::text))
                WHERE store_id = %s AND reference = %s AND data ? 'rating'
                """,
                (row[0], request.storeId, request.reference),
            )
            record_admin_activity(
                cursor,
                request.storeId,
                admin,
                "Rating photo shown again by Mooda",
                f"{request.reference}.",
            )
    log_event(
        "rating_photo_unhidden",
        "Admin showed a hidden rating photo again",
        actor="admin",
        storeId=request.storeId,
        reference=request.reference,
    )
    return {"hidden": False}


@router.post("/close-reports")
def close_reports(request: UnhideRequest, admin: str = Depends(require_admin)):
    """The admin looked at a reported review (and hid it, or left it)."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE wasl_review_reports SET closed_at = now(), closed_by = %s
                WHERE store_id = %s AND order_reference = %s AND closed_at IS NULL
                RETURNING id
                """,
                (admin, request.storeId, request.reference),
            )
            closed = len(cursor.fetchall())
            if not closed:
                raise HTTPException(status_code=409, detail="It has no open reports.")
            # Mooda's own log: the store isn't told that its review was reported.
            record_mooda_activity(
                cursor, admin, "Review reports closed", f"{request.reference}: {closed}"
            )
    return {"closed": closed}
