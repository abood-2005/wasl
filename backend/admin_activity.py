from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, Query, HTTPException

from backend.auth import require_admin
from backend.database import open_database


router = APIRouter(
    prefix="/api/admin",
    tags=["admin"],
    dependencies=[Depends(require_admin)],
)


def record_admin_activity(cursor, store_id, actor_email, action, details):
    cursor.execute(
        """
        INSERT INTO wasl_admin_activity
            (store_id, store_name, actor_email, action, details)
        SELECT id, name, %s, %s, %s
        FROM wasl_stores
        WHERE id = %s
        RETURNING id
        """,
        (actor_email, action, details, store_id),
    )
    if cursor.fetchone() is None:
        raise RuntimeError("Cannot record activity for a missing store.")


@router.get("/activity")
def list_admin_activity(
    limit: int = Query(default=100, ge=1, le=500),
    store_id: str | None = Query(default=None),
    from_at: datetime | None = Query(default=None),
    to_at: datetime | None = Query(default=None),
):
    if any(value is not None and value.tzinfo is not None for value in (from_at, to_at)):
        raise HTTPException(status_code=422, detail="Use Baghdad local time without an offset.")

    if from_at is not None and to_at is not None and from_at > to_at:
        raise HTTPException(status_code=422, detail="From must be before Through.")

    filters = []
    params = []

    if store_id:
        filters.append("store_id = %s")
        params.append(store_id)
    if from_at is not None:
        filters.append("at >= (%s::timestamp AT TIME ZONE 'Asia/Baghdad')")
        params.append(from_at)
    if to_at is not None:
        filters.append("at < (%s::timestamp AT TIME ZONE 'Asia/Baghdad')")
        params.append(to_at + timedelta(minutes=1))

    where_sql = "WHERE " + " AND ".join(filters) if filters else ""
    params.append(limit)

    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT store_id, store_name, actor_email, action, details, at
                FROM wasl_admin_activity
                {where_sql}
                ORDER BY at DESC, id DESC
                LIMIT %s
                """,
                params,
            )
            rows = cursor.fetchall()

    return [
        {
            "storeId": store_id,
            "storeName": store_name,
            "actor": actor_email,
            "action": action,
            "details": details,
            "at": at.isoformat(),
        }
        for store_id, store_name, actor_email, action, details, at in rows
    ]