"""Where customers come from, on the admin site's Analytics page: the sign-ups (new customer
accounts) of the last days, each counted once, the first that applies:
- invite: the customer has an order with a friend's invite code (backend/invites.py);
- store link: the app was opened from a store's link (backend/store_links.py), or, on
  Android, installed from its Google Play button, before signing up;
- announcement: signed up in the app visit an announcement's tap opened;
- not tracked: anything else, and every customer from before 2026-12 (migration 0081).

GET /api/admin/signup-sources?days=30   The totals, and the store links and announcements
                                        that brought the most; and the first-order reminders
                                        (backend/first_order_nudge.py) sent in those days, and
                                        how many of their codes were used on an order.
"""

from fastapi import APIRouter, Depends, Query

from backend.auth import require_admin
from backend.database import open_database

router = APIRouter(prefix="/api/admin", tags=["admin"])

TOP = 20
SOURCES = ("invite", "store_link", "announcement", "none")

# Each sign-up of the last %(days)s days with its source; deleted accounts too, since they
# were sign-ups.
SIGNUPS = """
    SELECT c.id,
           CASE
               WHEN EXISTS (
                   SELECT 1 FROM wasl_orders AS o
                   JOIN wasl_coupons AS k ON k.id = o.coupon_id
                   WHERE o.customer_id = c.id AND o.deleted_at IS NULL
                     AND k.invite_of IS NOT NULL
               ) THEN 'invite'
               ELSE coalesce(c.signup_source, 'none')
           END AS source,
           c.signup_store_id, c.signup_announcement_id
    FROM wasl_customers AS c
    WHERE c.created_at >= now() - make_interval(days => %(days)s)
"""


@router.get("/signup-sources")
def signup_sources(
    days: int = Query(default=30, ge=1, le=3650), _admin: str = Depends(require_admin)
):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f"WITH s AS ({SIGNUPS}) SELECT source, count(*) FROM s GROUP BY source",
                {"days": days},
            )
            counts = dict(cursor.fetchall())
            cursor.execute(
                f"""
                WITH s AS ({SIGNUPS})
                SELECT s.signup_store_id, max(st.name), count(*)
                FROM s LEFT JOIN wasl_stores AS st ON st.id = s.signup_store_id
                WHERE s.source = 'store_link'
                GROUP BY s.signup_store_id
                ORDER BY count(*) DESC, max(st.name)
                LIMIT %(top)s
                """,
                {"days": days, "top": TOP},
            )
            stores = cursor.fetchall()
            cursor.execute(
                f"""
                WITH s AS ({SIGNUPS})
                SELECT s.signup_announcement_id, max(a.title_en), max(a.sent_at), count(*)
                FROM s LEFT JOIN wasl_announcements AS a ON a.id = s.signup_announcement_id
                WHERE s.source = 'announcement'
                GROUP BY s.signup_announcement_id
                ORDER BY count(*) DESC, max(a.sent_at) DESC
                LIMIT %(top)s
                """,
                {"days": days, "top": TOP},
            )
            announcements = cursor.fetchall()
            cursor.execute(
                """
                SELECT count(*),
                       count(*) FILTER (WHERE EXISTS (
                           SELECT 1 FROM wasl_orders AS o
                           WHERE o.coupon_id = k.id AND o.deleted_at IS NULL
                             AND o.status IS DISTINCT FROM 'Cancelled'
                       ))
                FROM wasl_coupons AS k
                WHERE k.first_order_only
                  AND k.created_at >= now() - make_interval(days => %(days)s)
                """,
                {"days": days},
            )
            nudged, nudge_orders = cursor.fetchone()

    return {
        "signUps": sum(counts.values()),
        "sources": {source: counts.get(source, 0) for source in SOURCES},
        "stores": [
            {"storeId": store_id, "storeName": name or "", "signUps": count}
            for store_id, name, count in stores
        ],
        "announcements": [
            {
                "id": announcement_id,
                "title": title or "",
                "sentAt": sent_at.isoformat() if sent_at else None,
                "signUps": count,
            }
            for announcement_id, title, sent_at, count in announcements
        ],
        "firstOrderReminders": {"sent": nudged, "ordered": nudge_orders},
    }
