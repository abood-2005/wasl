"""Exchange requests on the admin site (backend/order_exchanges.py): for each store, whether
it takes them and for how many days after delivery.

GET /api/admin/exchanges                  Every store, its rule and its requests waiting.
PUT /api/admin/exchanges/stores/{store_id}
        {"allowed": true | false, "days": 1..30}: the store's rule from now on. It counts
        for orders already delivered too (the app shows the new last day). Turning it off
        stops new requests; the store still answers the ones waiting. The store's activity
        log notes it.
"""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from backend.admin_activity import record_admin_activity
from backend.auth import require_admin
from backend.database import open_database
from backend.observability import log_event

router = APIRouter(prefix="/api/admin/exchanges", tags=["admin"])


class ExchangeRuleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    allowed: bool
    days: int = Field(strict=True, ge=1, le=30)


def rule_text(allowed: bool, days: int) -> str:
    if not allowed:
        return "takes no exchanges"
    return (
        f"takes exchange requests within {'1 day' if days == 1 else f'{days} days'} after delivery"
    )


@router.get("")
def get_exchange_rules(_admin: str = Depends(require_admin)):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT s.id, s.name, s.exchanges_allowed, s.exchange_days,
                       (SELECT count(*) FROM wasl_exchanges AS e
                        WHERE e.store_id = s.id AND e.status = 'requested')
                FROM wasl_stores AS s
                WHERE s.deleted_at IS NULL
                ORDER BY s.name, s.id
                """
            )
            rows = cursor.fetchall()
    return {
        "stores": [
            {"id": store_id, "name": name, "allowed": allowed, "days": days, "waiting": waiting}
            for store_id, name, allowed, days, waiting in rows
        ]
    }


@router.put("/stores/{store_id}")
def set_exchange_rule(
    store_id: str, request: ExchangeRuleRequest, admin: str = Depends(require_admin)
):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT exchanges_allowed, exchange_days FROM wasl_stores
                WHERE id = %s AND deleted_at IS NULL
                FOR UPDATE
                """,
                (store_id,),
            )
            row = cursor.fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="Store not found.")
            if row != (request.allowed, request.days):
                cursor.execute(
                    """
                    UPDATE wasl_stores SET exchanges_allowed = %s, exchange_days = %s
                    WHERE id = %s
                    """,
                    (request.allowed, request.days, store_id),
                )
                record_admin_activity(
                    cursor,
                    store_id,
                    admin,
                    "Exchange rule changed",
                    f"The store {rule_text(request.allowed, request.days)}.",
                )
    if row != (request.allowed, request.days):
        log_event(
            "exchange_rule_changed",
            f"Store {store_id}: {rule_text(request.allowed, request.days)}",
            storeId=store_id,
            allowed=request.allowed,
            days=request.days,
        )
    return {"id": store_id, "allowed": request.allowed, "days": request.days}
