from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, Query, HTTPException
from pydantic import BaseModel, Field, StrictInt
from backend.security import verify_password

from backend.auth import require_admin
from backend.database import open_database


router = APIRouter(
    prefix="/api/admin",
    tags=["admin"],
    dependencies=[Depends(require_admin)],
)

class DeleteActivityRequest(BaseModel):
    ids: list[StrictInt] = Field(min_length=1, max_length=500)
    current_password: str = Field(min_length=1)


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
        raise HTTPException(status_code=422, detail="From must be before To.")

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
                SELECT id, store_id, store_name, actor_email, action, details, at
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
            "id": activity_id,
            "storeId": store_id,
            "storeName": store_name,
            "actor": actor_email,
            "action": action,
            "details": details,
            "at": at.isoformat(),
        }
        for activity_id, store_id, store_name, actor_email, action, details, at in rows
    ]


@router.post("/activity/delete")
def delete_admin_activity(
    request: DeleteActivityRequest,
    actor_email: str = Depends(require_admin),
):
    if len(set(request.ids)) != len(request.ids) or any(log_id <= 0 for log_id in request.ids):
        raise HTTPException(status_code=422, detail="Choose unique, valid log IDs.")

    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT password_hash FROM wasl_platform_admins WHERE email = %s",
                (actor_email,),
            )
            admin = cursor.fetchone()
            if admin is None or not verify_password(request.current_password, admin[0]):
                raise HTTPException(status_code=403, detail="Current admin password is incorrect.")

            cursor.execute(
                """
                SELECT id, store_id, action
                FROM wasl_admin_activity
                WHERE id = ANY(%s)
                FOR UPDATE
                """,
                (request.ids,),
            )
            selected = cursor.fetchall()

            if len(selected) != len(request.ids):
                raise HTTPException(status_code=404, detail="One or more logs no longer exist.")
            if any(action == "Activity logs deleted" for _, _, action in selected):
                raise HTTPException(status_code=403, detail="Deletion records cannot be deleted.")

            cursor.execute(
                """
                DELETE FROM wasl_admin_activity
                WHERE id = ANY(%s)
                RETURNING id, store_id
                """,
                (request.ids,),
            )
            deleted = cursor.fetchall()

            ids_by_store = {}
            for log_id, store_id in deleted:
                ids_by_store.setdefault(store_id, []).append(log_id)

            for store_id, log_ids in ids_by_store.items():
                record_admin_activity(
                    cursor,
                    store_id,
                    actor_email,
                    "Activity logs deleted",
                    f"Deleted {len(log_ids)} log(s). IDs: {', '.join(str(log_id) for log_id in log_ids)}.",
                )

    return {"deleted": len(deleted)}