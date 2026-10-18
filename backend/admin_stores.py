from fastapi import APIRouter, Depends

from backend.auth import require_admin
from backend.database import open_database


router = APIRouter(
    prefix="/api/admin",
    tags=["admin"],
    dependencies=[Depends(require_admin)],
)


@router.get("/stores")
def list_stores():
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT id, name, owner_name, created_at, subscription, deleted_at
                FROM wasl_stores
                ORDER BY created_at DESC, id
                """
            )
            store_rows = cursor.fetchall()

            cursor.execute(
                """
                SELECT store_id, email, name, role, blocked,
                       created_at, deleted_at, password_reset_required
                FROM wasl_store_accounts
                ORDER BY store_id, email
                """
            )
            account_rows = cursor.fetchall()

    stores = {}
    for store_id, name, owner, created_at, subscription, deleted_at in store_rows:
        stores[store_id] = {
            "id": store_id,
            "name": name,
            "owner": owner,
            "createdAt": created_at,
            "subscription": subscription,
            "deletedAt": deleted_at.isoformat() if deleted_at else None,
            "accounts": [],
        }

    for store_id, email, name, role, blocked, created_at, deleted_at, reset_required in account_rows:
        stores[store_id]["accounts"].append({
            "email": email,
            "name": name,
            "role": role,
            "blocked": blocked,
            "createdAt": created_at,
            "deletedAt": deleted_at.isoformat() if deleted_at else None,
            "passwordResetRequired": reset_required,
        })

    return list(stores.values())