"""Suspicious sign-in activity: kept for the admin Security page, and emailed as alerts.

Every sign-in to the admin and seller sites is noted in wasl_sign_ins (kept 90 days): the
email typed, the visitor's address and country, and how it ended. These raise an alert,
saved in wasl_security_alerts and emailed:

- a seller account blocked after 6 wrong passwords
- 3 wrong passwords or codes for an admin email within 15 minutes
- an admin signing in from an address that admin has not used before
- one address getting 5 or more different emails wrong within 15 minutes (someone
  trying a list of accounts)
- the app's hourly or daily limit of sign-in codes for new numbers reached
  (backend/customer_auth.py: someone may be asking for codes for many made-up numbers)
- an admin deleting entries from the activity log (backend/admin_activity.py): the alert,
  which the admin site can't delete, is the record of what was removed
- someone reporting a review or an assistant answer in the app (backend/content_reports.py)

The same alert is not raised again within an hour, so a long attack sends a few emails,
not hundreds, and at most SECURITY_ALERT_EMAILS_PER_HOUR (12) alert emails go out in an hour:
the rest are only saved. Text a visitor typed goes into an alert only as one short plain
line, and wrong passwords for an email that isn't an admin's raise one alert an hour that
doesn't show it.

Email needs three Railway variables, never in code or git:
  RESEND_API_KEY    a Resend API key with sending access (resend.com)
  ALERT_EMAIL_FROM  the sender, on a domain verified in Resend: Mooda <alerts@mooda.company>
  ALERT_EMAIL_TO    who receives the alerts: support@mooda.company
Without them the alerts are still saved and shown on the Security page; none is emailed.
"""

import json
import logging
import os
import threading
import urllib.error
import urllib.request

from backend.database import open_database

logger = logging.getLogger("wasl")

KEEP_DAYS = 90
WINDOW_MINUTES = 15
ADMIN_FAILURES_ALERT = 3
EMAILS_PER_ADDRESS_ALERT = 5
QUIET_MINUTES = 60
FAILED = ("wrong_password", "wrong_code", "blocked")
# At most this many alert emails an hour; past it the alerts are still saved and shown on the
# Security page, but not emailed, so a flood of sign-in attempts can't use up the email
# account that also sends store and courier emails.
EMAILS_PER_HOUR = int(os.getenv("SECURITY_ALERT_EMAILS_PER_HOUR", "12"))
_sending = threading.Lock()


def plain(text: str, most: int = 120) -> str:
    """Text a visitor typed, safe to put in an alert: one short line, no control characters."""
    cleaned = "".join(character if character.isprintable() else " " for character in text)
    return " ".join(cleaned.split())[:most]


def where(ip: str, country: str | None) -> str:
    return f"{plain(ip, 64)} ({plain(country, 8)})" if country else plain(ip, 64)


def _raise_alert(cursor, alerts: list, key: str, title: str, details: str) -> None:
    """Save the alert unless the same one was raised within QUIET_MINUTES."""
    cursor.execute(
        """
        INSERT INTO wasl_security_alerts (key, title, details)
        SELECT %(key)s, %(title)s, %(details)s
        WHERE NOT EXISTS (
            SELECT 1 FROM wasl_security_alerts
            WHERE key = %(key)s AND at > now() - make_interval(mins => %(quiet)s)
        )
        RETURNING id
        """,
        {"key": key, "title": title, "details": details, "quiet": QUIET_MINUTES},
    )
    row = cursor.fetchone()
    if row is not None:
        alerts.append({"id": row[0], "title": title, "details": details})


def note_sign_in(
    cursor,
    kind: str,
    email: str,
    ip: str,
    country: str | None,
    outcome: str,
    store_id: str | None = None,
) -> list:
    """Save one sign-in attempt and return the alerts it raised (send them with
    send_alerts after the transaction commits). kind: "admin" or "store"; outcome: "ok",
    "wrong_password", "wrong_code" or "blocked"."""
    alerts: list = []
    if kind == "admin" and outcome == "ok":
        # Before this one is saved: has this admin signed in before, and from here?
        cursor.execute(
            """
            SELECT count(*), count(*) FILTER (WHERE ip = %s)
            FROM wasl_sign_ins
            WHERE kind = 'admin' AND email = %s AND outcome = 'ok'
            """,
            (ip, email),
        )
        earlier, from_here = cursor.fetchone()
        if earlier > 0 and from_here == 0:
            _raise_alert(
                cursor,
                alerts,
                f"admin-new-address:{email}:{ip}",
                "Admin signed in from a new address",
                f"{email} signed in to the admin site from {where(ip, country)}, an address "
                "not used before. If this wasn't you, change the password and turn on "
                "two-step sign-in.",
            )

    cursor.execute(
        """
        INSERT INTO wasl_sign_ins (kind, email, store_id, ip, country, outcome)
        VALUES (%s, %s, %s, %s, %s, %s)
        """,
        (kind, email[:320], store_id, ip[:64], country, outcome),
    )
    cursor.execute(
        "DELETE FROM wasl_sign_ins WHERE at < now() - make_interval(days => %s)", (KEEP_DAYS,)
    )
    cursor.execute(
        "DELETE FROM wasl_security_alerts WHERE at < now() - make_interval(days => %s)",
        (KEEP_DAYS,),
    )
    if outcome not in FAILED:
        return alerts

    if kind == "admin":
        cursor.execute(
            """
            SELECT count(*) FROM wasl_sign_ins
            WHERE kind = 'admin' AND email = %s AND outcome <> 'ok'
              AND at > now() - make_interval(mins => %s)
            """,
            (email, WINDOW_MINUTES),
        )
        failures = cursor.fetchone()[0]
        if failures >= ADMIN_FAILURES_ALERT:
            cursor.execute(
                "SELECT EXISTS (SELECT 1 FROM wasl_platform_admins WHERE email = %s)", (email,)
            )
            if cursor.fetchone()[0]:
                _raise_alert(
                    cursor,
                    alerts,
                    f"admin-failures:{email}",
                    "Wrong admin passwords",
                    f"{failures} wrong passwords or codes for the admin email {plain(email)} in "
                    f"the last {WINDOW_MINUTES} minutes, the last from {where(ip, country)}.",
                )
            else:
                # Not an admin's email: one alert an hour for all of them, without the typed
                # text, so a visitor can't choose what alert emails say or how many go out.
                _raise_alert(
                    cursor,
                    alerts,
                    "admin-failures:unknown-email",
                    "Wrong admin passwords",
                    f"{failures} wrong passwords in the last {WINDOW_MINUTES} minutes for an "
                    f"email that isn't a Mooda admin's, the last from {where(ip, country)}. "
                    "The sign-ins on the Security page show the emails typed.",
                )

    cursor.execute(
        """
        SELECT count(DISTINCT email) FROM wasl_sign_ins
        WHERE ip = %s AND outcome <> 'ok' AND at > now() - make_interval(mins => %s)
        """,
        (ip, WINDOW_MINUTES),
    )
    emails = cursor.fetchone()[0]
    if emails >= EMAILS_PER_ADDRESS_ALERT:
        _raise_alert(
            cursor,
            alerts,
            f"many-emails:{ip}",
            "One address trying many accounts",
            f"{where(ip, country)} got {emails} different emails wrong in the last "
            f"{WINDOW_MINUTES} minutes. Someone may be trying a list of accounts.",
        )
    return alerts


def note_account_blocked(cursor, email: str, ip: str, country: str | None) -> list:
    """After a seller email was blocked for wrong passwords: the alert to send."""
    cursor.execute(
        """
        SELECT string_agg(s.name, ', ' ORDER BY lower(s.name))
        FROM wasl_store_accounts AS a
        JOIN wasl_stores AS s ON s.id = a.store_id
        WHERE lower(a.email) = %s AND a.blocked AND a.blocked_reason = 'failed_sign_ins'
          AND a.deleted_at IS NULL AND s.deleted_at IS NULL
        """,
        (email,),
    )
    stores = cursor.fetchone()[0] or "its store"
    alerts: list = []
    _raise_alert(
        cursor,
        alerts,
        f"blocked:{email}",
        "Seller account blocked",
        f"{plain(email)} ({plain(stores, 300)}) was blocked after 6 wrong passwords, the last from "
        f"{where(ip, country)}. Whoever is already signed in stays signed in, and addresses it "
        "signed in from before still work. An Owner or Admin of the store, or you on the "
        "Security page, can unblock it.",
    )
    return alerts


def note_codes_paused(cursor, limit: int, period: str = "hour") -> list:
    """The app's sign-in codes for new numbers reached their hourly or daily limit (period:
    "hour" or "day"): the alert to send (at most one an hour for each)."""
    hourly = period == "hour"
    alerts: list = []
    _raise_alert(
        cursor,
        alerts,
        "sign-in-codes-paused" if hourly else "sign-in-codes-paused-day",
        "Sign-in code limit reached" if hourly else "Daily sign-in code limit reached",
        f"{limit:,} sign-in codes were asked for in the last "
        f"{'hour' if hourly else '24 hours'}, so new customers can't get a code to sign up "
        "right now. Existing customers can still sign in. Someone may be asking for codes "
        "for many made-up numbers. It clears by itself "
        f"{'within the hour' if hourly else 'as the oldest codes pass 24 hours'}; to allow "
        f"more, raise {'CUSTOMER_CODES_PER_HOUR' if hourly else 'CUSTOMER_CODES_PER_DAY'} "
        "on Railway.",
    )
    return alerts


def note_activity_deleted(cursor, admin_email: str, rows: list) -> list:
    """An admin deleted activity log entries: the alert to send, keeping what was removed.
    rows: (id, store name, action, at) for each deleted entry. Every deletion gets its own
    alert (the key names its entries), so none is held back by QUIET_MINUTES."""
    rows = sorted(rows, key=lambda row: (row[3], row[0]))
    stores = sorted({row[1] for row in rows})
    actions: dict = {}
    for row in rows:
        actions[row[2]] = actions.get(row[2], 0) + 1
    listed = ", ".join(f"{action} ({count})" for action, count in sorted(actions.items()))
    oldest, newest = rows[0][3], rows[-1][3]
    details = (
        f"{admin_email} deleted {len(rows)} activity log "
        f"{'entry' if len(rows) == 1 else 'entries'} for {', '.join(stores)}, dated "
        f"{oldest:%Y-%m-%d %H:%M} to {newest:%Y-%m-%d %H:%M} (UTC). Actions: {listed}. "
        "If this wasn't you, change the admin password and turn on two-step sign-in."
    )
    alerts: list = []
    _raise_alert(
        cursor,
        alerts,
        f"activity-deleted:{rows[0][0]}:{rows[-1][0]}:{len(rows)}",
        "Activity log entries deleted",
        details[:4000],
    )
    return alerts


def note_report(cursor, what: str) -> list:
    """Someone reported a review ("review") or an assistant answer ("answer") in the app: the
    alert to send, at most one an hour for each, without what they or anyone else wrote."""
    review = what == "review"
    alerts: list = []
    _raise_alert(
        cursor,
        alerts,
        f"reported-{what}",
        "Review reported" if review else "Assistant answer reported",
        f"Someone reported {'a review' if review else 'an answer of the shopping assistant'} in "
        "the app. Look at it on the admin site: Comments, "
        f"{'Reported by customers' if review else 'Reported assistant answers'}. There may be "
        "more than one: this alert is sent at most once an hour.",
    )
    return alerts


def email_configured() -> bool:
    return bool(
        os.getenv("RESEND_API_KEY")
        and os.getenv("ALERT_EMAIL_FROM")
        and os.getenv("ALERT_EMAIL_TO")
    )


def _email(alert: dict) -> None:
    body = json.dumps(
        {
            "from": os.environ["ALERT_EMAIL_FROM"],
            "to": [address.strip() for address in os.environ["ALERT_EMAIL_TO"].split(",")],
            "subject": f"Mooda security: {alert['title']}",
            "text": f"{alert['details']}\n\nAll alerts: the Security page on the admin site.",
        }
    ).encode("utf-8")
    request = urllib.request.Request(
        "https://api.resend.com/emails",
        data=body,
        method="POST",
        headers={
            "Authorization": f"Bearer {os.environ['RESEND_API_KEY']}",
            "Content-Type": "application/json",
            # Resend refuses Python's default User-Agent.
            "User-Agent": "mooda-api",
        },
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        response.read()


def _emails_left() -> int:
    """How many more alert emails may go out this hour (EMAILS_PER_HOUR)."""
    try:
        with open_database() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT count(*) FROM wasl_security_alerts"
                    " WHERE emailed AND at > now() - interval '1 hour'"
                )
                emailed = cursor.fetchone()[0]
    except Exception:
        logger.exception("Could not count this hour's security alert emails")
        return EMAILS_PER_HOUR
    return max(0, EMAILS_PER_HOUR - emailed)


def _send(alerts: list) -> None:
    # One sender at a time, so this hour's count is right.
    with _sending:
        left = _emails_left()
        if len(alerts) > left:
            logger.warning(
                "%s security alerts not emailed: the hourly email limit is reached",
                len(alerts) - left,
            )
        _send_now(alerts[:left])


def _send_now(alerts: list) -> None:
    sent = []
    for alert in alerts:
        try:
            _email(alert)
            sent.append(alert["id"])
        except (urllib.error.URLError, OSError, ValueError) as error:
            status = getattr(error, "code", None)
            logger.warning("Security alert email not sent (status %s)", status)
    if sent:
        try:
            with open_database() as connection:
                with connection.cursor() as cursor:
                    cursor.execute(
                        "UPDATE wasl_security_alerts SET emailed = true WHERE id = ANY(%s)",
                        (sent,),
                    )
        except Exception:
            logger.exception("Could not mark security alerts as emailed")


def send_alerts(alerts: list) -> None:
    """Email the alerts in the background, so the sign-in answer doesn't wait for it."""
    if alerts and email_configured():
        threading.Thread(target=_send, args=(alerts,), daemon=True).start()
