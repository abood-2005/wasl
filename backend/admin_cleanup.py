"""Permanent removal for the platform admin: a deleted store or account for good, or a
store's test data.

None of it can be undone, so the admin types the store's name to confirm a store or its
data. Stores and accounts are first deleted the usual way (they can be restored); only a
deleted one can be removed for good.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, StringConstraints

from backend.admin_activity import record_admin_activity, record_mooda_activity
from backend.auth import require_admin
from backend.database import open_database
from backend.observability import log_event
from backend.store_helpers import lock_active_store

router = APIRouter(prefix="/api/admin", tags=["admin"])

ConfirmName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class ConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # The store's name, typed again by the admin.
    confirmName: ConfirmName


class WipeTestDataRequest(ConfirmRequest):
    # Its orders and order numbers, so the next order is ORD-1001.
    orders: bool = False
    # All its products and their photos, deleted ones too.
    products: bool = False


def lock_store(cursor, store_id: str, confirm_name: str, *, deleted: bool) -> str:
    """Lock the store and return its name; 404 when it isn't (or is) deleted, 400 when the
    typed name doesn't match."""
    cursor.execute(
        f"""
        SELECT name FROM wasl_stores
        WHERE id = %s AND deleted_at IS {"NOT NULL" if deleted else "NULL"}
        FOR UPDATE
        """,
        (store_id,),
    )
    row = cursor.fetchone()
    if row is None:
        raise HTTPException(
            status_code=404,
            detail="Deleted store not found. Delete the store first."
            if deleted
            else "Store not found.",
        )
    if confirm_name.lower() != row[0].lower():
        raise HTTPException(status_code=400, detail="Type the store's name exactly to confirm.")
    return row[0]


def delete_orders(cursor, store_id: str) -> int:
    """Remove all the store's orders, their lines, and the ratings they gave; numbering
    starts again."""
    cursor.execute("DELETE FROM wasl_product_ratings WHERE store_id = %s", (store_id,))
    cursor.execute("DELETE FROM wasl_store_ratings WHERE store_id = %s", (store_id,))
    # Also removed with their orders (migration 0059: ON DELETE CASCADE).
    cursor.execute("DELETE FROM wasl_hidden_rating_comments WHERE store_id = %s", (store_id,))
    cursor.execute("DELETE FROM wasl_order_lines WHERE store_id = %s", (store_id,))
    cursor.execute("DELETE FROM wasl_orders WHERE store_id = %s", (store_id,))
    count = cursor.rowcount
    cursor.execute("DELETE FROM wasl_reference_counters WHERE store_id = %s", (store_id,))
    return count


@router.post("/stores/{store_id}/delete-forever")
def delete_store_forever(
    store_id: str,
    request: ConfirmRequest,
    actor_email: str = Depends(require_admin),
):
    """Remove a deleted store and everything it had: accounts, products and photos, orders,
    settlements and its activity log. Its customers' orders from it are removed too."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            name = lock_store(cursor, store_id, request.confirmName, deleted=True)
            orders = delete_orders(cursor, store_id)
            cursor.execute("DELETE FROM wasl_products WHERE store_id = %s", (store_id,))
            products = cursor.rowcount
            cursor.execute(
                "DELETE FROM wasl_sessions WHERE subject_type = 'store' AND store_id = %s",
                (store_id,),
            )
            cursor.execute("DELETE FROM wasl_store_accounts WHERE store_id = %s", (store_id,))
            cursor.execute("DELETE FROM wasl_admin_activity WHERE store_id = %s", (store_id,))
            cursor.execute("DELETE FROM wasl_stores WHERE id = %s", (store_id,))
            # The store's own activity log is gone with it: the record goes in Mooda's.
            record_mooda_activity(
                cursor,
                actor_email,
                "Store deleted forever",
                f"{name}: {orders:,} orders and {products:,} products removed",
            )

    # The server's log keeps a record too.
    log_event(
        "store_deleted_forever",
        f"Store deleted forever: {name}",
        storeId=store_id,
        orders=orders,
        products=products,
    )
    return {"deletedOrders": orders, "deletedProducts": products}


@router.post("/stores/{store_id}/accounts/{email}/delete-forever")
def delete_account_forever(
    store_id: str,
    email: str,
    actor_email: str = Depends(require_admin),
):
    """Remove a deleted store account for good, and end its sessions. The store's records
    of what it did (its activity log) keep its email."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            lock_active_store(cursor, store_id, lock="update")
            cursor.execute(
                """
                DELETE FROM wasl_store_accounts
                WHERE store_id = %s AND lower(email) = lower(%s) AND deleted_at IS NOT NULL
                RETURNING email
                """,
                (store_id, email),
            )
            row = cursor.fetchone()
            if row is None:
                raise HTTPException(
                    status_code=404,
                    detail="Only a deleted account can be deleted for good. Delete it first.",
                )
            cursor.execute(
                """
                DELETE FROM wasl_sessions
                WHERE subject_type = 'store' AND store_id = %s AND email = %s
                """,
                (store_id, row[0]),
            )
            record_admin_activity(cursor, store_id, actor_email, "Account deleted forever", row[0])
    log_event("account_deleted_forever", "Store account deleted forever", storeId=store_id)
    return {"email": row[0]}


@router.post("/stores/{store_id}/wipe-test-data")
def wipe_test_data(
    store_id: str,
    request: WipeTestDataRequest,
    actor_email: str = Depends(require_admin),
):
    """Before a store starts selling: remove its test orders and/or products for good. The
    store, its accounts and settings stay."""
    if not request.orders and not request.products:
        raise HTTPException(status_code=400, detail="Choose orders, products or both.")
    with open_database() as connection:
        with connection.cursor() as cursor:
            lock_store(cursor, store_id, request.confirmName, deleted=False)
            orders = delete_orders(cursor, store_id) if request.orders else 0
            products = 0
            if request.products:
                cursor.execute("DELETE FROM wasl_products WHERE store_id = %s", (store_id,))
                products = cursor.rowcount
            what = []
            if request.orders:
                what.append(
                    f"{orders} order{'s' if orders != 1 else ''} with their settlements"
                    " (numbers start at ORD-1001)"
                )
            if request.products:
                what.append(f"{products} product{'s' if products != 1 else ''}")
            record_admin_activity(
                cursor,
                store_id,
                actor_email,
                "Test data wiped",
                "Removed for good: " + "; ".join(what) + ".",
            )
    log_event(
        "test_data_wiped",
        "Test data wiped",
        storeId=store_id,
        orders=orders,
        products=products,
    )
    return {"deletedOrders": orders, "deletedProducts": products}
