"""The admin Security page: counts for its charts, alerts, wrong sign-ins, blocked accounts
and recent sign-ins.

Filled by backend/security_watch.py (wasl_sign_ins, wasl_security_alerts) and
backend/login_limits.py (wasl_login_failures). Unblocking uses the existing
PATCH /api/admin/stores/{store_id}/accounts/{email}, which also notes it in the activity log.
"""

from fastapi import APIRouter, Depends

from backend.auth import require_admin
from backend.database import open_database
from backend.login_limits import IP_LIMIT, WINDOW_MINUTES, address_key, end_expired_blocks
from backend.security_watch import email_configured

router = APIRouter(
    prefix="/api/admin",
    tags=["admin"],
    dependencies=[Depends(require_admin)],
)

ROWS = 50
# Addresses that reached the wrong-password limit and must wait now, on the admin or the
# seller site (backend/login_limits.py counts them apart). Fixed SQL, never user input.
WAITING_SQL = """
    SELECT ip, CASE WHEN kind = 'admin' THEN 'admin' ELSE 'store' END AS site
    FROM wasl_login_failures
    WHERE at > now() - make_interval(mins => %(window)s)
    GROUP BY 1, 2
    HAVING count(*) >= %(limit)s
"""


def _iso(value):
    return value.isoformat() if value is not None else None


def _site(kind):
    return "Admin" if kind == "admin" else "Seller"


@router.get("/security")
def read_security():
    limits = {"window": WINDOW_MINUTES, "limit": IP_LIMIT}
    with open_database() as connection:
        with connection.cursor() as cursor:
            # The charts: every sign-in of the last 24 hours by site and result, and the
            # alerts of the last 30 days by kind.
            cursor.execute(
                """
                SELECT kind, outcome, count(*)
                FROM wasl_sign_ins
                WHERE at > now() - interval '24 hours'
                GROUP BY kind, outcome
                """
            )
            outcomes = [
                {"site": _site(kind), "outcome": outcome, "count": count}
                for kind, outcome, count in cursor.fetchall()
            ]

            cursor.execute(
                """
                SELECT title, count(*)
                FROM wasl_security_alerts
                WHERE at > now() - interval '30 days'
                GROUP BY title
                ORDER BY count(*) DESC, title
                """
            )
            alert_counts = [{"title": title, "count": count} for title, count in cursor.fetchall()]

            cursor.execute(
                """
                SELECT id, at, title, details, emailed
                FROM wasl_security_alerts
                WHERE at > now() - interval '30 days'
                ORDER BY at DESC, id DESC
                LIMIT %s
                """,
                (ROWS,),
            )
            alerts = [
                {"id": id, "at": _iso(at), "title": title, "details": details, "emailed": emailed}
                for id, at, title, details, emailed in cursor.fetchall()
            ]

            cursor.execute(WAITING_SQL, limits)
            waiting = set(cursor.fetchall())
            waiting_addresses = len({ip for ip, _ in waiting})

            # Wrong sign-ins of the last 24 hours: one row per site, email typed and address.
            cursor.execute(
                """
                SELECT g.kind, g.email, g.ip, g.failures, g.last_at
                FROM (
                    SELECT kind, email, ip, count(*) AS failures, max(at) AS last_at
                    FROM wasl_sign_ins
                    WHERE outcome <> 'ok' AND at > now() - interval '24 hours'
                    GROUP BY kind, email, ip
                ) AS g
                ORDER BY g.failures DESC, g.last_at DESC
                LIMIT %(rows)s
                """,
                {"rows": ROWS},
            )
            failed_sign_ins = [
                {
                    "site": _site(kind),
                    "email": email,
                    "ip": ip,
                    "failures": failures,
                    "lastAt": _iso(last_at),
                    # The limits count an IPv6 address as its whole /64.
                    "waiting": (address_key(ip), kind) in waiting,
                }
                for kind, email, ip, failures, last_at in cursor.fetchall()
            ]

            end_expired_blocks(cursor)
            cursor.execute(
                """
                SELECT a.store_id, s.name, a.email, a.name, a.role
                FROM wasl_store_accounts AS a
                JOIN wasl_stores AS s ON s.id = a.store_id
                WHERE a.blocked AND a.blocked_reason = 'failed_sign_ins'
                  AND a.deleted_at IS NULL AND s.deleted_at IS NULL
                ORDER BY lower(s.name), lower(a.email)
                """
            )
            blocked_accounts = [
                {
                    "storeId": store_id,
                    "storeName": store_name,
                    "email": email,
                    "name": name,
                    "role": role,
                }
                for store_id, store_name, email, name, role in cursor.fetchall()
            ]

            cursor.execute(
                """
                SELECT i.at, i.kind, i.email, s.name, i.ip
                FROM wasl_sign_ins AS i
                LEFT JOIN wasl_stores AS s ON s.id = i.store_id
                WHERE i.outcome = 'ok'
                ORDER BY i.at DESC, i.id DESC
                LIMIT %s
                """,
                (ROWS,),
            )
            sign_ins = [
                {
                    "at": _iso(at),
                    "site": _site(kind),
                    "email": email,
                    "storeName": store_name,
                    "ip": ip,
                }
                for at, kind, email, store_name, ip in cursor.fetchall()
            ]

    return {
        "emailAlerts": email_configured(),
        "outcomes": outcomes,
        "alertCounts": alert_counts,
        "alerts": alerts,
        "waitingAddresses": waiting_addresses,
        "failedSignIns": failed_sign_ins,
        "blockedAccounts": blocked_accounts,
        "signIns": sign_ins,
    }
