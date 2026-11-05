"""Push notifications to the Mooda app, sent through Expo's push service.

Phones register in backend/customer_push.py. This module sends:
  - an order's new status, to the phones of the customer who placed it in the app;
  - a new product from a store, to the phones that saved that store in Favorites, at
    most once a day per store.

The endpoints hand these to FastAPI's background tasks, so they run after the seller's
request has been answered: a slow or failing push service never slows or breaks it.
Phones that uninstalled the app or turned notifications off ("DeviceNotRegistered") are
removed.

Optional Railway variable: EXPO_ACCESS_TOKEN, needed only if "Enhanced push security" is
turned on in the Expo account. Nothing here logs a push token or a customer's details.
"""

import json
import os
import urllib.error
import urllib.request

from backend.database import open_database
from backend.observability import log_event, logger

EXPO_PUSH_URL = "https://exp.host/--/api/v2/push/send"
TIMEOUT_SECONDS = 10
# Expo accepts at most 100 messages in one request.
BATCH_SIZE = 100

# Title and text for each order status, in the app's two languages.
ORDER_TEXT = {
    "Confirmed": {
        "en": ("Order confirmed", "{store} confirmed your order {reference}."),
        "ar": ("تم تأكيد طلبك", "أكّد {store} طلبك {reference}."),
    },
    "With courier": {
        "en": ("Your order is on the way", "Order {reference} from {store} is with the courier."),
        "ar": ("طلبك في الطريق", "طلبك {reference} من {store} مع المندوب."),
    },
    "Delivered": {
        "en": (
            "Order delivered",
            "How was order {reference} from {store}? Tap to rate the store and the products.",
        ),
        "ar": (
            "تم توصيل طلبك",
            "كيف كان طلبك {reference} من {store}؟ اضغط لتقييم المتجر والمنتجات.",
        ),
    },
    "Cancelled": {
        "en": ("Order cancelled", "{store} cancelled your order {reference}."),
        "ar": ("تم إلغاء طلبك", "ألغى {store} طلبك {reference}."),
    },
    # A cancelled order the store opened again.
    "New": {
        "en": ("Order reopened", "{store} reopened your order {reference}."),
        "ar": ("أُعيد فتح طلبك", "أعاد {store} فتح طلبك {reference}."),
    },
}

NEW_PRODUCT_TEXT = {
    "en": ("New in a store you saved", "New from {store}: {product}"),
    "ar": ("جديد في متجر محفوظ لديك", "جديد من {store}: {product}"),
}


def message(token: str, language: str, text: dict, url: str, **values) -> dict:
    """One Expo push message; `url` is the app page a tap opens."""
    title, body = text.get(language, text["en"])
    return {
        "to": token,
        "title": title,
        "body": body.format(**values),
        "data": {"url": url},
        "sound": "default",
        # The Android notification channel the app creates.
        "channelId": "default",
    }


def forget_devices(tokens: list[str]) -> None:
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute("DELETE FROM wasl_push_devices WHERE token = ANY(%s)", (tokens,))


def send(messages: list[dict]) -> None:
    """Send the messages to Expo, 100 at a time."""
    headers = {"Accept": "application/json", "Content-Type": "application/json"}
    if os.getenv("EXPO_ACCESS_TOKEN"):
        headers["Authorization"] = f"Bearer {os.environ['EXPO_ACCESS_TOKEN']}"

    for start in range(0, len(messages), BATCH_SIZE):
        batch = messages[start : start + BATCH_SIZE]
        request = urllib.request.Request(
            EXPO_PUSH_URL,
            data=json.dumps(batch).encode("utf-8"),
            method="POST",
            headers=headers,
        )
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
                tickets = json.loads(response.read()).get("data") or []
        except (urllib.error.URLError, TimeoutError, ValueError) as error:
            logger.warning(
                "Push notifications could not be sent",
                extra={
                    "fields": {
                        "event": "push_failed",
                        "count": len(batch),
                        "error": type(error).__name__,
                    }
                },
            )
            continue

        gone, failed = [], 0
        for sent, ticket in zip(batch, tickets, strict=False):
            if not isinstance(ticket, dict) or ticket.get("status") != "error":
                continue
            if (ticket.get("details") or {}).get("error") == "DeviceNotRegistered":
                gone.append(sent["to"])
            else:
                failed += 1
        if gone:
            forget_devices(gone)
        log_event(
            "push_sent",
            "Push notifications sent",
            count=len(batch) - len(gone) - failed,
            removedPhones=len(gone),
            failed=failed,
        )


def notify_order_status(customer_id: str, store_id: str, reference: str, status: str) -> None:
    """Tell the customer's phones that their order's status changed."""
    text = ORDER_TEXT.get(status)
    if text is None:
        return
    try:
        with open_database() as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT name FROM wasl_stores WHERE id = %s", (store_id,))
                store = cursor.fetchone()
                cursor.execute(
                    "SELECT token, language FROM wasl_push_devices WHERE customer_id = %s",
                    (customer_id,),
                )
                devices = cursor.fetchall()
        if store is None or not devices:
            return
        # The app's order page: /order/<store id>-<reference>, as in orderKey().
        url = f"/order/{store_id}-{reference}"
        send(
            [
                message(token, language, text, url, store=store[0], reference=reference)
                for token, language in devices
            ]
        )
    except Exception:
        logger.exception("Order notification failed", extra={"fields": {"event": "push_failed"}})


def notify_new_product(store_id: str, product_id: str, product_name: str) -> None:
    """Tell the phones that saved the store about its new product, once a day at most."""
    try:
        with open_database() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT name FROM wasl_stores WHERE id = %s AND deleted_at IS NULL",
                    (store_id,),
                )
                store = cursor.fetchone()
                if store is None:
                    return
                # Claims today's notification for the store; nothing comes back when it
                # already sent one in the last 24 hours.
                cursor.execute(
                    """
                    INSERT INTO wasl_push_store_notices (store_id, last_sent_at)
                    VALUES (%s, now())
                    ON CONFLICT (store_id) DO UPDATE SET last_sent_at = now()
                    WHERE wasl_push_store_notices.last_sent_at <= now() - interval '1 day'
                    RETURNING store_id
                    """,
                    (store_id,),
                )
                if cursor.fetchone() is None:
                    return
                cursor.execute(
                    "SELECT token, language FROM wasl_push_devices WHERE store_ids @> ARRAY[%s]::text[]",
                    (store_id,),
                )
                devices = cursor.fetchall()
        if not devices:
            return
        url = f"/product/{product_id}"
        send(
            [
                message(
                    token, language, NEW_PRODUCT_TEXT, url, store=store[0], product=product_name
                )
                for token, language in devices
            ]
        )
    except Exception:
        logger.exception(
            "New product notification failed", extra={"fields": {"event": "push_failed"}}
        )
