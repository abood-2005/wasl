"""Shared steps of the store and admin endpoints."""

from typing import Literal

from fastapi import HTTPException

from backend.admin_activity import record_activity

_LOCKS = {"share": "FOR SHARE", "update": "FOR UPDATE"}


def lock_active_store(cursor, store_id: str, *, lock: Literal["share", "update"], columns: str = "id"):
    """Lock the store's row until the transaction ends and return `columns`.

    "share": the store cannot be deleted while this request writes (orders,
    receipts); other requests of the same store still run side by side.
    "update": requests that also take "update" on this store wait for each
    other, e.g. product saves, so two cannot pass the same SKU check at once.

    Raises 404 when the store does not exist or was deleted.
    `columns` must be fixed text from the code, never user input.
    """
    cursor.execute(
        f"SELECT {columns} FROM wasl_stores WHERE id = %s AND deleted_at IS NULL {_LOCKS[lock]}",
        (store_id,),
    )
    row = cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Store not found.")
    return row


def record_store_activity(cursor, identity: dict, action: str, details: str) -> None:
    """Add an entry to the activity log for something a store user did.

    Written in the caller's transaction, so it is saved only if the change is.
    """
    record_activity(
        cursor,
        identity["store_id"],
        identity["email"],
        action,
        details,
        actor_type="store",
        actor_role=identity["role"],
    )


def iqd(amount: int) -> str:
    return f"{amount:,} IQD"