from fastapi import APIRouter, Depends, Query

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
def list_admin_activity(limit: int = Query(default=100, ge=1, le=500)):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT store_id, store_name, actor_email, action, details, at
                FROM wasl_admin_activity
                ORDER BY at DESC, id DESC
                LIMIT %s
                """,
                (limit,),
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