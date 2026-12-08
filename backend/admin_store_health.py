"""The admin Store health page: one row per store, the stores with problems first.

GET /api/admin/store-health

Each store: orders placed this month (Baghdad time) and how many of them were delivered or
cancelled, average stars, products without a photo, out of stock or hidden by Mooda, when
anyone of the store last signed in to the seller site, and when the subscription is due.
`problems` says in words what needs a look; more problems, higher in the list.
"""

from fastapi import APIRouter, Depends

from backend.auth import require_admin
from backend.database import open_database
from backend.subscriptions import subscription_status

router = APIRouter(prefix="/api/admin", tags=["admin"])

# When a number counts as a problem.
DUE_SOON_DAYS = 7
QUIET_DAYS = 14  # nobody signed in for this long
CANCELLED_SHARE = 30  # % of this month's orders, from MIN_ORDERS orders
MIN_ORDERS = 5
LOW_STARS = 3.5  # from MIN_RATINGS ratings
MIN_RATINGS = 3


def percent(part: int, whole: int) -> int | None:
    return round(part * 100 / whole) if whole else None


def problems(store: dict) -> list[str]:
    """What needs a look, worst first."""
    found = []
    due = store["subscription"]
    if due["status"] == "Not paid":
        late = -(due["daysUntilDue"] or 0)
        found.append(
            f"Subscription not paid ({late} days late)" if late else "Subscription due today"
        )
    elif due["status"] == "Unknown":
        found.append("No subscription start date")
    elif due["daysUntilDue"] is not None and due["daysUntilDue"] <= DUE_SOON_DAYS:
        found.append(f"Subscription due in {due['daysUntilDue']} days")
    if store["daysSinceSignIn"] is None:
        found.append("No sign-in in 90 days")
    elif store["daysSinceSignIn"] >= QUIET_DAYS:
        found.append(f"No sign-in for {store['daysSinceSignIn']} days")
    orders = store["ordersThisMonth"]
    if orders >= MIN_ORDERS and (store["cancelledPercent"] or 0) >= CANCELLED_SHARE:
        found.append(f"{store['cancelledPercent']}% of this month's orders cancelled")
    if store["ratings"] >= MIN_RATINGS and (store["averageStars"] or 0) < LOW_STARS:
        found.append(f"Low stars: {store['averageStars']}")
    if store["products"] == 0:
        found.append("No products")
    if store["outOfStock"]:
        found.append(f"{store['outOfStock']} out of stock")
    if store["noPhoto"]:
        found.append(f"{store['noPhoto']} without a photo")
    if store["hidden"]:
        found.append(f"{store['hidden']} hidden by Mooda")
    return found


@router.get("/store-health")
def store_health(_admin: str = Depends(require_admin)):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT (now() AT TIME ZONE 'Asia/Baghdad')::date")
            today = cursor.fetchone()[0]
            cursor.execute(
                """
                WITH month AS (
                    SELECT date_trunc('month', now() AT TIME ZONE 'Asia/Baghdad')
                           AT TIME ZONE 'Asia/Baghdad' AS starts
                )
                SELECT s.id, s.name, s.subscription,
                       coalesce(o.placed, 0), coalesce(o.delivered, 0), coalesce(o.cancelled, 0),
                       r.stars_total, coalesce(r.ratings, 0),
                       coalesce(p.products, 0), coalesce(p.no_photo, 0),
                       coalesce(p.out_of_stock, 0), coalesce(p.hidden, 0),
                       i.last_at,
                       (now() AT TIME ZONE 'Asia/Baghdad')::date
                         - (i.last_at AT TIME ZONE 'Asia/Baghdad')::date
                FROM wasl_stores AS s
                LEFT JOIN (
                    SELECT store_id,
                           count(*) AS placed,
                           count(*) FILTER (WHERE status = 'Delivered') AS delivered,
                           count(*) FILTER (WHERE status = 'Cancelled') AS cancelled
                    FROM wasl_orders
                    WHERE deleted_at IS NULL AND created_at >= (SELECT starts FROM month)
                    GROUP BY store_id
                ) AS o ON o.store_id = s.id
                LEFT JOIN wasl_store_ratings AS r ON r.store_id = s.id
                LEFT JOIN (
                    SELECT store_id,
                           count(*) AS products,
                           count(*) FILTER (WHERE photo_version IS NULL) AS no_photo,
                           count(*) FILTER (WHERE coalesce(stock, 0) <= 0) AS out_of_stock,
                           count(*) FILTER (WHERE hidden_at IS NOT NULL) AS hidden
                    FROM wasl_products
                    WHERE deleted_at IS NULL
                    GROUP BY store_id
                ) AS p ON p.store_id = s.id
                LEFT JOIN (
                    SELECT store_id, max(at) AS last_at
                    FROM wasl_sign_ins
                    WHERE kind = 'store' AND outcome = 'ok'
                    GROUP BY store_id
                ) AS i ON i.store_id = s.id
                WHERE s.deleted_at IS NULL
                """
            )
            rows = cursor.fetchall()

    stores = []
    for (
        store_id,
        name,
        subscription,
        placed,
        delivered,
        cancelled,
        stars_total,
        ratings,
        products,
        no_photo,
        out_of_stock,
        hidden,
        last_sign_in,
        days_since,
    ) in rows:
        store = {
            "id": store_id,
            "name": name,
            "ordersThisMonth": placed,
            "deliveredPercent": percent(delivered, placed),
            "cancelledPercent": percent(cancelled, placed),
            "averageStars": round(stars_total / ratings, 1) if ratings else None,
            "ratings": ratings,
            "products": products,
            "noPhoto": no_photo,
            "outOfStock": out_of_stock,
            "hidden": hidden,
            "lastSignInAt": last_sign_in.isoformat() if last_sign_in else None,
            "daysSinceSignIn": days_since,
            "subscription": subscription_status(subscription or {}, today),
        }
        store["problems"] = problems(store)
        stores.append(store)
    stores.sort(key=lambda store: (-len(store["problems"]), (store["name"] or "").lower()))
    return {"stores": stores}
