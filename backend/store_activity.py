"""The store's own activity log, for its Owners and Admins."""

from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Response

from backend.auth import require_permission
from backend.database import open_database
from backend.permissions import Permission

router = APIRouter(prefix="/api/store", tags=["store"])


def who(actor_type: str, actor_email: str) -> str:
    # Mooda's own staff are shown as "Mooda", not by their email.
    if actor_type == "system":
        return "Mooda (automatic)"
    if actor_type == "admin":
        return "Mooda"
    # A Mooda app customer, by their phone number.
    if actor_type == "customer":
        return f"Customer {actor_email}"
    return actor_email


@router.get("/activity")
def list_store_activity(
    response: Response,
    offset: int = Query(default=0, ge=0),
    search: str = Query(default="", max_length=128),
    # Baghdad time without an offset, as the date picker gives it; `to_at` includes
    # its whole minute. The same as the admin site's activity filter.
    from_at: datetime | None = Query(default=None),
    to_at: datetime | None = Query(default=None),
    identity: dict = Depends(require_permission(Permission.VIEW_ACTIVITY)),
):
    response.headers["Cache-Control"] = "private, no-store"
    if any(value is not None and value.tzinfo is not None for value in (from_at, to_at)):
        raise HTTPException(status_code=422, detail="Use Baghdad local time without an offset.")
    if from_at is not None and to_at is not None and from_at > to_at:
        raise HTTPException(status_code=422, detail="From must be before To.")

    conditions = ["store_id = %s"]
    params: list = [identity["store_id"]]
    if search.strip():
        # Wasl staff emails are not searchable either, only store users' emails.
        conditions.append(
            "strpos(lower(action || ' ' || coalesce(details, '') || ' '"
            " || CASE WHEN actor_type = 'store' THEN actor_email ELSE '' END), lower(%s)) > 0"
        )
        params.append(search.strip())
    if from_at is not None:
        conditions.append("at >= (%s::timestamp AT TIME ZONE 'Asia/Baghdad')")
        params.append(from_at)
    if to_at is not None:
        conditions.append("at < (%s::timestamp AT TIME ZONE 'Asia/Baghdad')")
        params.append(to_at + timedelta(minutes=1))

    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT id, actor_type, actor_email, actor_role, action, details, at
                FROM wasl_admin_activity
                WHERE {" AND ".join(conditions)}
                ORDER BY at DESC, id DESC
                LIMIT 41 OFFSET %s
                """,
                (*params, offset),
            )
            rows = cursor.fetchall()

    return {
        "items": [
            {
                "id": entry_id,
                "who": who(actor_type, actor_email),
                "role": actor_role if actor_type == "store" else None,
                "action": action,
                "details": details,
                "at": at.isoformat(),
            }
            for entry_id, actor_type, actor_email, actor_role, action, details, at in rows[:40]
        ],
        "nextOffset": offset + 40 if len(rows) > 40 else None,
    }
