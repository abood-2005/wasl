"""Once a day, email each store the list of its orders that are With courier.

From SEND_HOUR (Baghdad time), every store with at least one order With courier gets one
email: each order's number and when it was placed, and how many there are in all. It goes to
the store's active Owner, Admin and Seller accounts (backend/order_reminders.py), not to
Mooda. wasl_stores.courier_email_on (migration 0039) holds the day it was sent, so a store
gets it once a day however often this runs or the API restarts. Nothing on the orders
changes.

Uses the same Resend settings as the other emails (RESEND_API_KEY and ALERT_EMAIL_FROM);
without them nothing is sent. A failed email is tried again next time, or, when Resend refused
it (such as an address it won't send to), the next day; its log line says why
(order_reminders.email_failure) and for which store.
"""

import logging
import threading
import urllib.error

from backend.database import open_database
from backend.order_reminders import (
    BAGHDAD,
    configured,
    email_failure,
    refused,
    seller_site,
    send_email,
    store_recipients,
)

logger = logging.getLogger("wasl")

SEND_HOUR = 10
RUN_SECONDS = 300


def claim_stores(cursor) -> list[str]:
    """Mark today's email as sent for the stores that need it now, and return their ids.
    Marking first means two copies of the API can't both send it."""
    cursor.execute(
        """
        UPDATE wasl_stores AS s
        SET courier_email_on = (now() AT TIME ZONE 'Asia/Baghdad')::date
        WHERE s.deleted_at IS NULL
          AND extract(hour FROM now() AT TIME ZONE 'Asia/Baghdad') >= %s
          AND (s.courier_email_on IS NULL
               OR s.courier_email_on < (now() AT TIME ZONE 'Asia/Baghdad')::date)
          AND EXISTS (
              SELECT 1 FROM wasl_orders AS o
              WHERE o.store_id = s.id AND o.deleted_at IS NULL AND o.status = 'With courier'
          )
        RETURNING s.id
        """,
        (SEND_HOUR,),
    )
    return [row[0] for row in cursor.fetchall()]


def email_text(store_name: str, orders: list[tuple]) -> tuple[str, str]:
    """The subject and text of a store's email; orders are (reference, created_at)."""
    count = len(orders)
    subject = (
        "Mooda: 1 order is with the courier"
        if count == 1
        else f"Mooda: {count} orders are with the courier"
    )
    lines = [
        f"- {reference} (placed {created_at.astimezone(BAGHDAD):%d/%m/%Y})"
        for reference, created_at in sorted(orders, key=lambda order: order[1])
    ]
    text = (
        f"Hello {store_name},\n\n"
        f"{'This order is' if count == 1 else 'These orders are'} with the courier now:\n\n"
        + "\n".join(lines)
        + f"\n\nTotal with the courier: {count}\n\n"
        "When an order is delivered, mark it Delivered on the seller site: "
        f"{seller_site()}\n\n"
        "Mooda"
    )
    return subject, text


def send_courier_emails() -> int:
    """Send today's email to every store that needs it; answers how many were emailed.
    A store whose email fails is unmarked, to try again next time, unless Resend refused it
    (then it stays marked: tried again tomorrow)."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            store_ids = claim_stores(cursor)
            if not store_ids:
                return 0
            cursor.execute(
                """
                SELECT store_id, reference, created_at FROM wasl_orders
                WHERE store_id = ANY(%s) AND deleted_at IS NULL AND status = 'With courier'
                """,
                (store_ids,),
            )
            orders = cursor.fetchall()
            stores = store_recipients(cursor, store_ids)

    emailed = 0
    failed = []
    for store_id in store_ids:
        if store_id not in stores:
            continue  # nobody to email today
        name, emails = stores[store_id]
        subject, text = email_text(name, [(ref, at) for sid, ref, at in orders if sid == store_id])
        try:
            send_email(emails, subject, text)
            emailed += 1
        except (urllib.error.URLError, OSError, ValueError) as error:
            fields = email_failure(error)
            logger.warning(
                "Courier email not sent (status %s)",
                fields["status"],
                extra={"fields": {"event": "courier_email_failed", "storeId": store_id, **fields}},
            )
            if not refused(error):
                failed.append(store_id)

    if failed:
        with open_database() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    "UPDATE wasl_stores SET courier_email_on = NULL WHERE id = ANY(%s)", (failed,)
                )
    if emailed:
        logger.info(
            "Courier emails sent to %s stores", emailed, extra={"fields": {"stores": emailed}}
        )
    return emailed


def start_courier_emails() -> threading.Event:
    """Check every RUN_SECONDS, until the returned event is set. Does nothing while the email
    settings are missing."""
    stop = threading.Event()

    def run() -> None:
        while not stop.wait(RUN_SECONDS):
            if not configured():
                continue
            try:
                send_courier_emails()
            except Exception:
                logger.exception("Courier emails failed")

    threading.Thread(target=run, name="courier-emails", daemon=True).start()
    return stop
