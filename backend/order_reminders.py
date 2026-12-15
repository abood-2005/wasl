"""Email a store when an order is still New REMIND_AFTER_HOURS after it was placed.

Once per order: wasl_orders.new_reminder_at (migration 0038) is set when the reminder goes
out. One email per store, listing its waiting orders, to every active Owner, Admin and Seller
account (not Accountants). Sent at any time of day. Orders placed more than SKIP_AFTER_HOURS
ago are left alone, so starting this doesn't email about old orders.

A New order past SKIP_AFTER_HOURS without a reminder (too old when this started, deleted,
its store deleted, or its email failed) is marked too, without an email (retire_old_orders),
so it leaves the reminder index (migration 0038: New orders not yet marked) instead of
staying in it for good. That runs even without the email settings.

Uses the Resend settings of the security alerts (backend/security_watch.py): RESEND_API_KEY
and ALERT_EMAIL_FROM. Without them nothing is sent or marked. SELLER_SITE_URL is the
seller site in the email (https://seller.mooda.company unless set).

A failed email is logged with Resend's reason (email_failure, no address in it) and the
store's id. One Resend refuses (refused: a 4xx other than 429, such as an address it won't
send to) isn't tried again, since it would only be refused again; any other failure is.
"""

import json
import logging
import os
import re
import threading
import urllib.error
import urllib.request
from datetime import timedelta, timezone

from backend.database import open_database
from backend.email_rules import undeliverable

logger = logging.getLogger("wasl")

REMIND_AFTER_HOURS = 5
SKIP_AFTER_HOURS = 48
RUN_SECONDS = 300
ROLES = ["Owner", "Admin", "Seller"]
BAGHDAD = timezone(timedelta(hours=3))
# Anything shaped like an email address, kept out of the logs.
ADDRESS = re.compile(r"\S+@\S+")


def configured() -> bool:
    return bool(os.getenv("RESEND_API_KEY") and os.getenv("ALERT_EMAIL_FROM"))


def seller_site() -> str:
    return os.getenv("SELLER_SITE_URL", "").strip() or "https://seller.mooda.company"


def claim_waiting_orders(cursor) -> list[tuple]:
    """Mark the orders that need a reminder now and return (store_id, reference, created_at).
    Marking first means two copies of the API can't both email about the same order."""
    cursor.execute(
        """
        UPDATE wasl_orders AS o
        SET new_reminder_at = now()
        FROM wasl_stores AS s
        WHERE s.id = o.store_id
          AND s.deleted_at IS NULL
          AND o.deleted_at IS NULL
          AND o.status = 'New'
          AND o.new_reminder_at IS NULL
          AND o.created_at <= now() - make_interval(hours => %s)
          AND o.created_at > now() - make_interval(hours => %s)
        RETURNING o.store_id, o.reference, o.created_at
        """,
        (REMIND_AFTER_HOURS, SKIP_AFTER_HOURS),
    )
    return cursor.fetchall()


def retire_old_orders() -> int:
    """Mark the New orders too old for a reminder (no email), so the reminder index keeps
    only the ones that may still get one. Answers how many were marked."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE wasl_orders
                SET new_reminder_at = now()
                WHERE status = 'New'
                  AND new_reminder_at IS NULL
                  AND created_at <= now() - make_interval(hours => %s)
                """,
                (SKIP_AFTER_HOURS,),
            )
            return cursor.rowcount


def email_text(store_name: str, orders: list[tuple]) -> tuple[str, str]:
    """The subject and text of a store's reminder; orders are (reference, created_at)."""
    count = len(orders)
    subject = (
        f"Mooda: order {orders[0][0]} is still waiting for confirmation"
        if count == 1
        else f"Mooda: {count} orders are still waiting for confirmation"
    )
    lines = [
        f"{reference}, placed {created_at.astimezone(BAGHDAD):%d/%m/%Y %H:%M} (Baghdad time)"
        for reference, created_at in sorted(orders, key=lambda order: order[1])
    ]
    text = (
        f"Hello {store_name},\n\n"
        f"{'This order has' if count == 1 else 'These orders have'} been New for more than "
        f"{REMIND_AFTER_HOURS} hours:\n\n"
        + "\n".join(f"- {line}" for line in lines)
        + "\n\nThe customer is waiting. Please confirm or cancel "
        f"{'it' if count == 1 else 'them'} on the seller site: {seller_site()}\n\n"
        "Mooda"
    )
    return subject, text


def send_email(recipients: list[str], subject: str, text: str) -> None:
    body = json.dumps(
        {
            "from": os.environ["ALERT_EMAIL_FROM"],
            "to": recipients,
            "subject": subject,
            "text": text,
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


def refused(error: Exception) -> bool:
    """Resend refused the email itself (a 4xx other than 429, too many at once): sending it
    again would be refused again."""
    code = getattr(error, "code", None)
    return isinstance(code, int) and 400 <= code < 500 and code != 429


def email_failure(error: Exception) -> dict:
    """What to log about a failed email: the status and, from Resend's answer, its reason
    (such as validation_error) and message, with any email address in it replaced."""
    fields = {"status": getattr(error, "code", None), "error": type(error).__name__}
    if isinstance(error, urllib.error.HTTPError):
        try:
            answer = json.loads(error.read() or b"{}")
        except (ValueError, OSError):
            answer = {}
        finally:
            error.close()
        if isinstance(answer, dict):
            if isinstance(answer.get("name"), str):
                fields["reason"] = answer["name"][:60]
            if isinstance(answer.get("message"), str):
                fields["detail"] = ADDRESS.sub("<address>", answer["message"])[:200]
    return fields


def store_recipients(cursor, store_ids: list[str]) -> dict[str, tuple[str, list[str]]]:
    """Each store's name and the emails of its active Owner, Admin and Seller accounts,
    without addresses no mail can reach (backend/email_rules.py): Resend would refuse the
    whole email for one of them. A store with none left is left out.

    An account Mooda blocked gets none: that person no longer works with the store. One
    blocked only by wrong passwords (blocked_reason 'failed_sign_ins', a lock against someone
    guessing) still gets them: it is still the store's own person, who can be unblocked."""
    cursor.execute(
        """
        SELECT s.id, s.name, array_agg(a.email ORDER BY a.email)
        FROM wasl_stores AS s
        JOIN wasl_store_accounts AS a ON a.store_id = s.id
        WHERE s.id = ANY(%s) AND a.deleted_at IS NULL AND a.role = ANY(%s)
          AND NOT (a.blocked AND a.blocked_reason IS DISTINCT FROM 'failed_sign_ins')
        GROUP BY s.id, s.name
        """,
        (store_ids, ROLES),
    )
    stores = {}
    for store_id, name, emails in cursor.fetchall():
        reachable = [email for email in emails if not undeliverable(email)]
        if reachable:
            stores[store_id] = (name, reachable)
    return stores


def send_reminders() -> int:
    """Email every store with orders waiting too long; answers how many stores were emailed.
    A store whose email fails has its orders unmarked, to try again next time, unless Resend
    refused it (refused)."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            claimed = claim_waiting_orders(cursor)
            if not claimed:
                return 0
            store_ids = sorted({store_id for store_id, _, _ in claimed})
            stores = store_recipients(cursor, store_ids)

    emailed = 0
    failed = []
    for store_id in store_ids:
        orders = [(ref, at) for sid, ref, at in claimed if sid == store_id]
        if store_id not in stores:
            continue  # nobody to email; the orders stay marked
        name, emails = stores[store_id]
        subject, text = email_text(name, orders)
        try:
            send_email(emails, subject, text)
            emailed += 1
        except (urllib.error.URLError, OSError, ValueError) as error:
            fields = email_failure(error)
            logger.warning(
                "Order reminder email not sent (status %s)",
                fields["status"],
                extra={"fields": {"event": "reminder_email_failed", "storeId": store_id, **fields}},
            )
            if not refused(error):
                failed += [(store_id, reference) for reference, _ in orders]

    if failed:
        with open_database() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    UPDATE wasl_orders AS o SET new_reminder_at = NULL
                    FROM unnest(%s::text[], %s::text[]) AS f (store_id, reference)
                    WHERE o.store_id = f.store_id AND o.reference = f.reference
                    """,
                    ([s for s, _ in failed], [r for _, r in failed]),
                )
    if emailed:
        logger.info(
            "Order reminders emailed to %s stores", emailed, extra={"fields": {"stores": emailed}}
        )
    return emailed


def start_order_reminders() -> threading.Event:
    """Check for orders waiting too long every RUN_SECONDS, until the returned event is set.
    Emails nothing while the email settings are missing (old orders are still marked)."""
    stop = threading.Event()

    def run() -> None:
        while not stop.wait(RUN_SECONDS):
            try:
                retire_old_orders()
            except Exception:
                logger.exception("Old orders not taken off the reminder list")
            if not configured():
                continue
            try:
                send_reminders()
            except Exception:
                logger.exception("Order reminders failed")

    threading.Thread(target=run, name="order-reminders", daemon=True).start()
    return stop
