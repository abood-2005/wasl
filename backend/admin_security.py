"""The admin Security page: alerts, wrong sign-ins, blocked accounts and recent sign-ins.

Filled by backend/security_watch.py (wasl_sign_ins, wasl_security_alerts) and
backend/login_limits.py (wasl_login_failures). Unblocking uses the existing
PATCH /api/admin/stores/{store_id}/accounts/{email}, which also notes it in the activity log.
"""

from fastapi import APIRouter, Depends

from backend.auth import require_admin
from backend.database import open_database
from backend.login_limits import IP_LIMIT, WINDOW_MINUTES
from backend.security_watch import email_configured

router = APIRouter(
    prefix="/api/admin",
    tags=["admin"],
    dependencies=[Depends(require_admin)],
)

ROWS = 50


def _iso(value):
    return value.isoformat() if value is not None else None


@router.get("/security")
def read_security():
    with open_database() as connection:
        with connection.cursor() as cursor:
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

            cursor.execute(
                """
                SELECT kind, email, count(*), count(DISTINCT ip), max(at)
                FROM wasl_sign_ins
                WHERE outcome <> 'ok' AND at > now() - interval '24 hours'
                GROUP BY kind, email
                ORDER BY count(*) DESC, max(at) DESC
                LIMIT %s
                """,
                (ROWS,),
            )
            failed_by_email = [
                {
                    "site": "Admin" if kind == "admin" else "Seller",
                    "email": email,
                    "failures": failures,
                    "addresses": addresses,
                    "lastAt": _iso(last_at),
                }
                for kind, email, failures, addresses, last_at in cursor.fetchall()
            ]

            # "waiting": this address has reached the wrong-password limit and must wait
            # (backend/login_limits.py counts admin and seller sign-ins apart).
            cursor.execute(
                """
                SELECT g.ip, g.country, g.failures, g.emails, g.last_at,
                       EXISTS (
                           SELECT 1 FROM wasl_login_failures AS f
                           WHERE f.ip = g.ip AND f.at > now() - make_interval(mins => %s)
                           GROUP BY f.kind
                           HAVING count(*) >= %s
                       )
                FROM (
                    SELECT ip, max(country) AS country, count(*) AS failures,
                           count(DISTINCT email) AS emails, max(at) AS last_at
                    FROM wasl_sign_ins
                    WHERE outcome <> 'ok' AND at > now() - interval '24 hours'
                    GROUP BY ip
                ) AS g
                ORDER BY g.failures DESC, g.last_at DESC
                LIMIT %s
                """,
                (WINDOW_MINUTES, IP_LIMIT, ROWS),
            )
            failed_by_address = [
                {
                    "ip": ip,
                    "country": country,
                    "failures": failures,
                    "emails": emails,
                    "lastAt": _iso(last_at),
                    "waiting": waiting,
                }
                for ip, country, failures, emails, last_at, waiting in cursor.fetchall()
            ]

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
                SELECT i.at, i.kind, i.email, s.name, i.ip, i.country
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
                    "site": "Admin" if kind == "admin" else "Seller",
                    "email": email,
                    "storeName": store_name,
                    "ip": ip,
                    "country": country,
                }
                for at, kind, email, store_name, ip, country in cursor.fetchall()
            ]

    return {
        "emailAlerts": email_configured(),
        "alerts": alerts,
        "failedByEmail": failed_by_email,
        "failedByAddress": failed_by_address,
        "blockedAccounts": blocked_accounts,
        "signIns": sign_ins,
    }
