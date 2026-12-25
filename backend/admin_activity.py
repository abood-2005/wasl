from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field, StrictInt

from backend.auth import require_admin
from backend.database import open_database
from backend.login_limits import client_ip, record_failure, refuse_if_limited
from backend.observability import log_event
from backend.security import verify_password
from backend.security_watch import note_activity_deleted, send_alerts

router = APIRouter(
    prefix="/api/admin",
    tags=["admin"],
    dependencies=[Depends(require_admin)],
)


class DeleteActivityRequest(BaseModel):
    ids: list[StrictInt] = Field(min_length=1, max_length=500)
    current_password: str = Field(min_length=1)


def record_activity(cursor, store_id, actor_email, action, details, *, actor_type, actor_role=None):
    """Add an activity log entry, in the caller's transaction.

    actor_type is "admin" (a platform admin) or "store" (a store user, with
    their role in actor_role).
    """
    cursor.execute(
        """
        INSERT INTO wasl_admin_activity
            (store_id, store_name, actor_email, action, details, actor_type, actor_role)
        SELECT id, name, %s, %s, %s, %s, %s
        FROM wasl_stores
        WHERE id = %s
        RETURNING id
        """,
        (actor_email, action, details, actor_type, actor_role, store_id),
    )
    if cursor.fetchone() is None:
        raise RuntimeError("Cannot record activity for a missing store.")


def record_admin_activity(cursor, store_id, actor_email, action, details):
    record_activity(cursor, store_id, actor_email, action, details, actor_type="admin")


# Entries about all of Mooda rather than one store (point values, banners, categories, Mooda
# coupons, customers, admin sign-in settings...): no store_id (migration 0089). The admin
# site shows them as this "store" and can filter by it; sellers never see them.
MOODA = "mooda"
MOODA_NAME = "Mooda (all stores)"


def record_mooda_activity(cursor, actor_email, action, details):
    """Add an admin's Mooda-wide activity log entry, in the caller's transaction."""
    cursor.execute(
        """
        INSERT INTO wasl_admin_activity
            (store_id, store_name, actor_email, action, details, actor_type)
        VALUES (NULL, %s, %s, %s, %s, 'admin')
        """,
        (MOODA_NAME, actor_email, action, details[:2000]),
    )


@router.get("/activity")
def list_admin_activity(
    limit: int = Query(default=100, ge=1, le=500),
    # How many of the newest matches to skip: the admin site loads 40 at a time.
    offset: int = Query(default=0, ge=0),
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

    if store_id == MOODA:
        filters.append("store_id IS NULL")
    elif store_id:
        filters.append("store_id = %s")
        params.append(store_id)
    if from_at is not None:
        filters.append("at >= (%s::timestamp AT TIME ZONE 'Asia/Baghdad')")
        params.append(from_at)
    if to_at is not None:
        filters.append("at < (%s::timestamp AT TIME ZONE 'Asia/Baghdad')")
        params.append(to_at + timedelta(minutes=1))

    where_sql = "WHERE " + " AND ".join(filters) if filters else ""
    params.extend([limit, offset])

    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT id, store_id, store_name, actor_email, action, details, at,
                       actor_type, actor_role
                FROM wasl_admin_activity
                {where_sql}
                ORDER BY at DESC, id DESC
                LIMIT %s OFFSET %s
                """,
                params,
            )
            rows = cursor.fetchall()

    return [
        {
            "id": activity_id,
            "storeId": store_id or MOODA,
            "storeName": store_name,
            # Store users show with their role, e.g. "seller@shop.iq (Seller)".
            "actor": "Mooda (automatic)"
            if actor_type == "system"
            else f"Customer {actor_email}"
            if actor_type == "customer"
            else f"{actor_email} ({actor_role})"
            if actor_type == "store" and actor_role
            else actor_email,
            "actorType": actor_type,
            "action": action,
            "details": details,
            "at": at.isoformat(),
        }
        for activity_id, store_id, store_name, actor_email, action, details, at, actor_type, actor_role in rows
    ]


def check_admin_password(email: str, password: str, ip: str) -> None:
    """403 when it isn't the signed-in admin's password. Wrong ones count like wrong sign-ins,
    so a left-open session can't be used to guess."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            refuse_if_limited(cursor, "admin", email, ip)
            cursor.execute(
                "SELECT password_hash FROM wasl_platform_admins WHERE email = %s", (email,)
            )
            admin = cursor.fetchone()
            password_ok = admin is not None and verify_password(password, admin[0])
            if not password_ok:
                # Saved when the block ends normally; the 403 is raised after.
                record_failure(cursor, "admin", email, ip)
    if not password_ok:
        raise HTTPException(status_code=403, detail="Current admin password is incorrect.")


@router.post("/activity/delete")
def delete_admin_activity(
    request: DeleteActivityRequest,
    http_request: Request,
    actor_email: str = Depends(require_admin),
):
    if len(set(request.ids)) != len(request.ids) or any(log_id <= 0 for log_id in request.ids):
        raise HTTPException(status_code=422, detail="Choose unique, valid log IDs.")

    check_admin_password(actor_email, request.current_password, client_ip(http_request))

    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT id, store_name, action, at
                FROM wasl_admin_activity
                WHERE id = ANY(%s)
                FOR UPDATE
                """,
                (request.ids,),
            )
            selected = cursor.fetchall()
            if len(selected) != len(request.ids):
                raise HTTPException(status_code=404, detail="One or more logs no longer exist.")

            # Deleting leaves a record the admin site can't delete: a security alert (Security
            # page, and emailed) saying who deleted which entries, saved with this delete.
            alerts = note_activity_deleted(cursor, actor_email, selected)

            cursor.execute(
                """
                DELETE FROM wasl_admin_activity
                WHERE id = ANY(%s)
                RETURNING id
                """,
                (request.ids,),
            )
            deleted = cursor.fetchall()

    send_alerts(alerts)
    log_event(
        "activity_log_deleted",
        "Activity log entries deleted",
        actor="admin",
        count=len(deleted),
    )
    return {"deleted": len(deleted)}
