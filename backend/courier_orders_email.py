"""Once a day, email each store the list of its orders still With courier after 2 days.

From SEND_HOUR (Baghdad time), every store with at least one order that has been With courier
for COURIER_DAYS days or more (wasl_orders.with_courier_at, migration 0063) gets one email:
each such order's number and since when it is with the courier, and how many there are in
all. An order handed to the courier less than COURIER_DAYS days ago isn't in it. It goes to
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
COURIER_DAYS = 2
# The orders the email is about (alias o): With courier for COURIER_DAYS days or more.
LONG_WITH_COURIER = (
    "o.deleted_at IS NULL AND o.status = 'With courier'"
    " AND o.with_courier_at <= now() - make_interval(days => %(days)s)"
)


def claim_stores(cursor) -> list[str]:
    """Mark today's email as sent for the stores that need it now, and return their ids.
    Marking first means two copies of the API can't both send it."""
    cursor.execute(
        """
        UPDATE wasl_stores AS s
        SET courier_email_on = (now() AT TIME ZONE 'Asia/Baghdad')::date
        WHERE s.deleted_at IS NULL
          AND extract(hour FROM now() AT TIME ZONE 'Asia/Baghdad') >= %(hour)s
          AND (s.courier_email_on IS NULL
               OR s.courier_email_on < (now() AT TIME ZONE 'Asia/Baghdad')::date)
          AND EXISTS (
              SELECT 1 FROM wasl_orders AS o WHERE o.store_id = s.id AND """
        + LONG_WITH_COURIER
        + """
          )
        RETURNING s.id
        """,
        {"hour": SEND_HOUR, "days": COURIER_DAYS},
    )
    return [row[0] for row in cursor.fetchall()]


def email_text(store_name: str, orders: list[tuple]) -> tuple[str, str]:
    """The subject and text of a store's email; orders are (reference, with_courier_at)."""
    count = len(orders)
    subject = (
        "Mooda: 1 order is still with the courier"
        if count == 1
        else f"Mooda: {count} orders are still with the courier"
    )
    lines = [
        f"- {reference} (with the courier since {since.astimezone(BAGHDAD):%d/%m/%Y})"
        for reference, since in sorted(orders, key=lambda order: order[1])
    ]
    text = (
        f"Hello {store_name},\n\n"
        f"{'This order has' if count == 1 else 'These orders have'} been with the courier"
        f" for {COURIER_DAYS} days or more:\n\n" + "\n".join(lines) + f"\n\nTotal: {count}\n\n"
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
                "SELECT o.store_id, o.reference, o.with_courier_at FROM wasl_orders AS o"
                " WHERE o.store_id = ANY(%(stores)s) AND " + LONG_WITH_COURIER,
                {"stores": store_ids, "days": COURIER_DAYS},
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
