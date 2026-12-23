"""Mooda points on the admin site (backend/loyalty_points.py): who pays each store's points
discount, how many points customers hold, and what a point is worth in each customer tier
(backend/customer_tiers.py).

GET /api/admin/points                     Every store and its share; the points customers
                                          hold now and what they are worth (each at their
                                          tier's value); the points customers owe (taken
                                          back from orders after they were spent,
                                          backend/loyalty_points.py); each tier's IQD per
                                          point; the limits against fake sales.
PUT /api/admin/points/values              {"pointsPer1000Iqd", "bronze", "silver", "gold"}:
                                          points earned per 1,000 IQD (1 to 100, on orders
                                          rated from now on), and IQD per point, 1 to 1,000,
                                          each tier at least the one below (from the next
                                          order on, on every point the customer has).
PUT /api/admin/points/limits              {"maxPriceIqd", "mostPointsPerOrder"}: the limits
                                          against fake sales (backend/sale_limits.py): the
                                          highest price of a product, for prices set from now
                                          on, and the most points one order can earn, for
                                          orders rated from now on.
PUT /api/admin/points/stores/{store_id}   {"storeSharePercent": 0 | 50 | 100}: the part of
                                          the points discount the store pays from now on
                                          (Mooda pays the rest). Orders already placed keep
                                          their split. The store's activity log notes it.
"""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from backend import customer_tiers
from backend.admin_activity import record_admin_activity, record_mooda_activity
from backend.auth import require_admin
from backend.database import open_database
from backend.loyalty_points import MOST_POINTS_PER_1000_IQD, earning_rate
from backend.observability import log_event
from backend.sale_limits import POINTS_LIMIT_RANGE, PRICE_LIMIT_RANGE, SaleLimits, sale_limits

router = APIRouter(prefix="/api/admin/points", tags=["admin"])

SHARE_TEXT = {0: "Mooda pays all", 50: "half each", 100: "the store pays all"}


class ShareRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    storeSharePercent: Literal[0, 50, 100]


PointValue = Annotated[int, Field(strict=True, ge=1, le=customer_tiers.MOST_IQD_PER_POINT)]


class ValuesRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pointsPer1000Iqd: Annotated[int, Field(strict=True, ge=1, le=MOST_POINTS_PER_1000_IQD)]
    bronze: PointValue
    silver: PointValue
    gold: PointValue


class LimitsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    maxPriceIqd: int = Field(strict=True, ge=PRICE_LIMIT_RANGE[0], le=PRICE_LIMIT_RANGE[1])
    mostPointsPerOrder: int = Field(strict=True, ge=POINTS_LIMIT_RANGE[0], le=POINTS_LIMIT_RANGE[1])


def limits_json(limits: SaleLimits) -> dict:
    return {
        "maxPriceIqd": limits.max_price_iqd,
        "mostPointsPerOrder": limits.most_points_per_order,
    }


@router.get("")
def get_points(_admin: str = Depends(require_admin)):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT id, name, points_store_share_percent FROM wasl_stores
                WHERE deleted_at IS NULL
                ORDER BY name, id
                """
            )
            stores = [
                {"id": store_id, "name": name, "storeSharePercent": share}
                for store_id, name, share in cursor.fetchall()
            ]
            # Each customer's points and delivered orders (their tier).
            cursor.execute(
                """
                SELECT sum(p.points),
                       (SELECT count(*) FROM wasl_orders AS o
                        WHERE o.customer_id = p.customer_id AND o.deleted_at IS NULL
                          AND o.status = 'Delivered')
                FROM wasl_loyalty_points AS p
                GROUP BY p.customer_id
                """
            )
            held = cursor.fetchall()
            values = customer_tiers.point_values(cursor)
            per_1000_iqd = earning_rate(cursor)
            limits = sale_limits(cursor)
    return {
        "stores": stores,
        "heldPoints": sum(max(0, int(points)) for points, _delivered in held),
        "heldIqd": sum(
            max(0, int(points))
            * customer_tiers.value_of(values, customer_tiers.tier_for(delivered))
            for points, delivered in held
        ),
        "customers": len(held),
        # Customers whose balance is below 0, and how many points they owe together.
        "owedPoints": sum(max(0, -int(points)) for points, _delivered in held),
        "customersOwing": sum(1 for points, _delivered in held if int(points) < 0),
        "values": values,
        "pointsPer1000Iqd": per_1000_iqd,
        "limits": limits_json(limits),
        "tierOrders": {tier: needed for tier, needed in customer_tiers.TIERS},
    }


def point_changes(before: dict, earning_before, values: dict, earning: int) -> str:
    """What a save of the point values changed, e.g. "Points per 1,000 IQD: 10 -> 12; Gold:
    6 -> 8 IQD a point"."""

    def shown(value) -> str:
        return "not set" if value is None else f"{value:,}"

    changes = []
    if earning_before != earning:
        changes.append(f"Points per 1,000 IQD: {shown(earning_before)} -> {earning:,}")
    for tier in customer_tiers.ORDER:
        if before.get(tier) != values[tier]:
            changes.append(
                f"{tier.capitalize()}: {shown(before.get(tier))} -> {values[tier]:,} IQD a point"
            )
    return "; ".join(changes) or "Saved with no change"


@router.put("/values")
def set_point_values(request: ValuesRequest, admin: str = Depends(require_admin)):
    if not request.bronze <= request.silver <= request.gold:
        raise HTTPException(
            status_code=422,
            detail="A higher tier's points must be worth at least the tier below.",
        )
    values = request.model_dump(exclude={"pointsPer1000Iqd"})
    with open_database() as connection:
        with connection.cursor() as cursor:
            # The values before, for the activity log; locked so two saves can't both read
            # the same "before".
            cursor.execute("SELECT tier, iqd_per_point FROM wasl_point_values FOR UPDATE")
            before = dict(cursor.fetchall())
            cursor.execute("SELECT points_per_1000_iqd FROM wasl_points_earning FOR UPDATE")
            row = cursor.fetchone()
            earning_before = row[0] if row else None
            cursor.executemany(
                """
                INSERT INTO wasl_point_values (tier, iqd_per_point, changed_at, changed_by)
                VALUES (%s, %s, now(), %s)
                ON CONFLICT (tier) DO UPDATE SET
                    iqd_per_point = EXCLUDED.iqd_per_point,
                    changed_at = now(),
                    changed_by = EXCLUDED.changed_by
                """,
                [(tier, values[tier], admin) for tier in customer_tiers.ORDER],
            )
            cursor.execute(
                """
                INSERT INTO wasl_points_earning (only_row, points_per_1000_iqd, changed_by)
                VALUES (true, %s, %s)
                ON CONFLICT (only_row) DO UPDATE SET
                    points_per_1000_iqd = EXCLUDED.points_per_1000_iqd,
                    changed_at = now(),
                    changed_by = EXCLUDED.changed_by
                """,
                (request.pointsPer1000Iqd, admin),
            )
            record_mooda_activity(
                cursor,
                admin,
                "Point values changed",
                point_changes(before, earning_before, values, request.pointsPer1000Iqd),
            )
    log_event(
        "point_values_changed",
        "Mooda point values changed",
        pointsPer1000Iqd=request.pointsPer1000Iqd,
        bronze=request.bronze,
        silver=request.silver,
        gold=request.gold,
    )
    return {"values": values, "pointsPer1000Iqd": request.pointsPer1000Iqd}


def limit_changes(before: SaleLimits, after: SaleLimits) -> str:
    """What a save of the limits changed, e.g. "Highest price: 10,000,000 -> 5,000,000 IQD"."""
    changes = []
    if before.max_price_iqd != after.max_price_iqd:
        changes.append(f"Highest price: {before.max_price_iqd:,} -> {after.max_price_iqd:,} IQD")
    if before.most_points_per_order != after.most_points_per_order:
        changes.append(
            f"Most points per order: {before.most_points_per_order:,}"
            f" -> {after.most_points_per_order:,}"
        )
    return "; ".join(changes) or "Saved with no change"


@router.put("/limits")
def set_limits(request: LimitsRequest, admin: str = Depends(require_admin)):
    limits = SaleLimits(request.maxPriceIqd, request.mostPointsPerOrder)
    with open_database() as connection:
        with connection.cursor() as cursor:
            # Locked, so two saves can't both note the same "before" in the activity log.
            cursor.execute("SELECT 1 FROM wasl_sale_limits FOR UPDATE")
            before = sale_limits(cursor)
            cursor.execute(
                """
                INSERT INTO wasl_sale_limits
                    (only_row, max_price_iqd, most_points_per_order, changed_by)
                VALUES (true, %s, %s, %s)
                ON CONFLICT (only_row) DO UPDATE SET
                    max_price_iqd = EXCLUDED.max_price_iqd,
                    most_points_per_order = EXCLUDED.most_points_per_order,
                    changed_at = now(),
                    changed_by = EXCLUDED.changed_by
                """,
                (limits.max_price_iqd, limits.most_points_per_order, admin),
            )
            record_mooda_activity(
                cursor, admin, "Limits against fake sales changed", limit_changes(before, limits)
            )
    log_event("sale_limits_changed", "Limits against fake sales changed", **limits_json(limits))
    return {"limits": limits_json(limits)}


@router.put("/stores/{store_id}")
def set_store_share(store_id: str, request: ShareRequest, admin: str = Depends(require_admin)):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE wasl_stores SET points_store_share_percent = %s
                WHERE id = %s AND deleted_at IS NULL
                RETURNING name
                """,
                (request.storeSharePercent, store_id),
            )
            if cursor.fetchone() is None:
                raise HTTPException(status_code=404, detail="Store not found.")
            record_admin_activity(
                cursor,
                store_id,
                admin,
                "Mooda points discount changed",
                f"The store pays {request.storeSharePercent}% of the Mooda points discount"
                f" ({SHARE_TEXT[request.storeSharePercent]}) on new orders.",
            )
    log_event(
        "points_share_changed",
        f"Store {store_id}: pays {request.storeSharePercent}% of the points discount",
        storeId=store_id,
        storeSharePercent=request.storeSharePercent,
    )
    return {"id": store_id, "storeSharePercent": request.storeSharePercent}
