"""Push notifications to the Mooda app, sent through Expo's push service.

Phones register in backend/customer_push.py. This module sends:
  - an order's new status, to the phones of the customer who placed it in the app;
  - "new products" from a store, to the phones that saved that store in Favorites, at
    most once a day per store;
  - "stock is low" for a product, to the phones that saved that product in Favorites,
    when its stock goes below 7 (queued by a database trigger, migration 0023);
  - "back in stock" for a product, colour or size, to the phones that asked with "Notify me"
    (backend/stock_alerts.py), once it has stock again;
  - "price drop" for a product, to the phones that saved it in Favorites, when the seller
    lowers its price (at most once a day per product, see migration 0045);
  - "still in your cart", once per product, a few hours after it went into the cart, with
    its price drop or how few are left (backend/cart_reminders.py);
  - a store's new discount (a flash sale starting, a bundle deal or a coupon the store
    chose to announce, on its first day), to the phones that saved that store, at most one a
    day of each kind per store (notify_store_offer; coupons and deals from the once-a-minute
    round).

The endpoints hand the first two and price drops to FastAPI's background tasks, so they run after the
seller's request has been answered: a slow or failing push service never slows or breaks
it. Low-stock, back-in-stock and cart reminders go out from a background thread about once a
minute (start_low_stock_alerts, started with the app).

Phones that uninstalled the app or turned notifications off ("DeviceNotRegistered") are
removed, when Expo says so at once or in its delivery report about 15 minutes later
(backend/push_receipts.py, read in the same once-a-minute round).

Optional Railway variable: EXPO_ACCESS_TOKEN, needed only if "Enhanced push security" is
turned on in the Expo account. Nothing here logs a push token or a customer's details.
"""

import json
import os
import threading
import urllib.error
import urllib.request
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from psycopg.types.json import Jsonb

from backend import cart_reminders, first_order_nudge, weekly_news
from backend.database import open_database
from backend.flash_sales import run_flash_sales
from backend.observability import log_event, logger
from backend.push_receipts import check_receipts, remember_tickets
from backend.stock_alerts import piece_stock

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

NEW_PRODUCTS_TEXT = {
    "en": ("New in a store you saved", "{store} added new products. Come and check them out!"),
    "ar": ("جديد في متجر محفوظ لديك", "أضاف {store} منتجات جديدة، تعال واطّلع عليها!"),
}

# When each kind of discount notification was last sent by a store (migration 0074): one a
# day of each kind.
OFFER_COLUMNS = {"flash": "flash_sent_at", "bundle": "bundle_sent_at", "coupon": "coupon_sent_at"}

# A store's new discount, to the phones that saved the store.
OFFER_TEXT = {
    "flash": {
        "en": ("Flash sale at {store}", '"{product}" is {discount} off for a short time. Hurry!'),
        "ar": ("عروض مؤقتة في {store}", "«{product}» بخصم {discount} لفترة قصيرة. أسرع!"),
    },
    "bundle": {
        "en": ("Bundle deal at {store}", "Buy {pieces} or more and get {discount} off."),
        "ar": ("عرض كمية في {store}", "اشترِ {pieces} قطع أو أكثر واحصل على خصم {discount}."),
    },
    "coupon": {
        "en": ("New coupon from {store}", "Use code {code} at checkout for {discount} off."),
        "ar": ("كوبون جديد من {store}", "استخدم الكود {code} عند الطلب لخصم {discount}."),
    },
}

LOW_STOCK_TEXT = {
    "en": (
        "Hurry up!",
        'Watch out: your favorite product "{product}" is low in stock now. Hurry up!',
    ),
    "ar": ("أسرع!", "انتبه: منتجك المفضل «{product}» كميته قليلة الآن. أسرع!"),
}

BACK_IN_STOCK_TEXT = {
    "en": (
        "Back in stock!",
        '"{product}"{piece} is back in stock. Get it before it sells out again!',
    ),
    "ar": ("عاد إلى المخزون!", "«{product}»{piece} متوفر من جديد. اطلبه قبل أن ينفد مرة أخرى!"),
}
# The piece's colour and size in the alert, in Arabic for Arabic phones.
ARABIC_NAMES = {
    "Black": "أسود",
    "White": "أبيض",
    "Grey": "رمادي",
    "Beige": "بيج",
    "Brown": "بني",
    "Red": "أحمر",
    "Pink": "وردي",
    "Orange": "برتقالي",
    "Yellow": "أصفر",
    "Green": "أخضر",
    "Olive": "زيتوني",
    "Blue": "أزرق",
    "Navy": "كحلي",
    "Purple": "بنفسجي",
    "Gold": "ذهبي",
    "Silver": "فضي",
    "Multicolour": "متعدد الألوان",
    "Small": "صغير",
    "Medium": "وسط",
    "Large": "كبير",
    "XLarge": "كبير جداً",
}


def piece_words(language: str, color: str, size: str) -> str:
    """' (Black, Medium)' after the product's name; '' for the whole product."""
    names = [name for name in (color, size) if name]
    if not names:
        return ""
    if language == "ar":
        return f" ({'، '.join(ARABIC_NAMES.get(name, name) for name in names)})"
    return f" ({', '.join(names)})"


PRICE_DROP_TEXT = {
    "en": ("Price drop!", '"{product}" from your favorites is now {price} (was {was}).'),
    "ar": ("انخفض السعر!", "«{product}» من مفضلتك صار بـ {price} بدلاً من {was}."),
}


def money(language: str, amount: int) -> str:
    """30000 -> '30,000 IQD', or '30,000 د.ع' for Arabic phones."""
    return f"{amount:,} {'د.ع' if language == 'ar' else 'IQD'}"


# How often the queued low-stock alerts are sent.
LOW_STOCK_SECONDS = 60


def message(token: str, language: str, text: dict, url: str, **values) -> dict:
    """One Expo push message; `url` is the app page a tap opens."""
    title, body = text.get(language, text["en"])
    return {
        "to": token,
        "title": title.format(**values),
        "body": body.format(**values),
        "data": {"url": url},
        "sound": "default",
        # The Android notification channel the app creates.
        "channelId": "default",
        # Time-sensitive (orders, low stock): Android delivers and shows these at once.
        "priority": "high",
    }


def forget_devices(tokens: list[str]) -> None:
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute("DELETE FROM wasl_push_devices WHERE token = ANY(%s)", (tokens,))


def expo_headers() -> dict:
    headers = {"Accept": "application/json", "Content-Type": "application/json"}
    if os.getenv("EXPO_ACCESS_TOKEN"):
        headers["Authorization"] = f"Bearer {os.environ['EXPO_ACCESS_TOKEN']}"
    return headers


def send(messages: list[dict], retry: list[dict] | None = None) -> int:
    """Send the messages to Expo, 100 at a time. Returns how many Expo took (0: none got
    through, such as when Expo couldn't be reached).

    `retry`, when given, gets the messages lost for a passing reason (Expo couldn't be
    reached, was down or busy), which are worth sending again later; not those Expo refused
    or whose phone is gone."""
    headers = expo_headers()
    retry = [] if retry is None else retry
    return sum(
        _send_batch(messages[start : start + BATCH_SIZE], headers, retry)
        for start in range(0, len(messages), BATCH_SIZE)
    )


# Halving a refused request at most this many times reaches single messages (100 -> 1).
MOST_SPLITS = 7


def _send_batch(batch: list[dict], headers: dict, retry: list[dict], splits: int = 0) -> int:
    """One request to Expo. When Expo refuses the whole request because of some of its
    messages, the rest are sent apart, so one bad or stranger's token can't stop the others.
    Returns how many of the messages Expo took."""
    request = urllib.request.Request(
        EXPO_PUSH_URL,
        data=json.dumps(batch).encode("utf-8"),
        method="POST",
        headers=headers,
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            tickets = json.loads(response.read()).get("data") or []
    except urllib.error.HTTPError as error:
        groups = _project_groups(batch, _error_body(error))
        if groups and splits == 0:
            # Tokens of more than one Expo project in one request (a phone registered from
            # another app): Expo refuses it all. Each project's phones go in a request of
            # their own.
            log_event("push_split_by_project", "Push sent apart by project", projects=len(groups))
            return sum(_send_batch(group, headers, retry, MOST_SPLITS) for group in groups)
        refused = 400 <= error.code < 500 and error.code not in (401, 403, 408, 429)
        if refused and len(batch) > 1 and splits < MOST_SPLITS:
            # Something in the request was refused: each half goes on its own, so only the
            # part with the bad message is lost.
            middle = len(batch) // 2
            return _send_batch(batch[:middle], headers, retry, splits + 1) + _send_batch(
                batch[middle:], headers, retry, splits + 1
            )
        _log_failed(batch, f"HTTP {error.code}")
        if not refused:
            retry.extend(batch)  # Expo down, busy or not letting us in: worth another go
        return 0
    except (urllib.error.URLError, TimeoutError, ValueError) as error:
        _log_failed(batch, type(error).__name__)
        retry.extend(batch)
        return 0

    gone, failed = [], 0
    for sent, ticket in zip(batch, tickets, strict=False):
        if not isinstance(ticket, dict) or ticket.get("status") != "error":
            continue
        reason = (ticket.get("details") or {}).get("error")
        if reason == "DeviceNotRegistered":
            gone.append(sent["to"])
        else:
            failed += 1
            if reason == "MessageRateExceeded":
                retry.append(sent)  # too many to this phone just now
    if gone:
        forget_devices(gone)
    remember_tickets(batch, tickets)
    log_event(
        "push_sent",
        "Push notifications sent",
        count=len(batch) - len(gone) - failed,
        removedPhones=len(gone),
        failed=failed,
    )
    return len(batch) - len(gone) - failed


def _error_body(error: urllib.error.HTTPError) -> dict:
    """Expo's answer to a refused request, or {} (never logged: it can list push tokens)."""
    try:
        answer = json.loads(error.read(256 * 1024))
    except (OSError, ValueError):
        answer = None
    finally:
        error.close()
    return answer if isinstance(answer, dict) else {}


def _project_groups(batch: list[dict], answer: dict) -> list[list[dict]] | None:
    """The messages grouped by Expo project, when Expo refused them for mixing projects
    (error PUSH_TOO_MANY_EXPERIENCE_IDS, whose details list each project's tokens)."""
    for problem in answer.get("errors") or []:
        if not isinstance(problem, dict) or problem.get("code") != "PUSH_TOO_MANY_EXPERIENCE_IDS":
            continue
        details = problem.get("details")
        if not isinstance(details, dict):
            return None
        project_of = {}
        for project, tokens in details.items():
            for token in tokens if isinstance(tokens, list) else []:
                project_of[token] = project
        groups: dict[str | None, list[dict]] = {}
        for message in batch:
            groups.setdefault(project_of.get(message["to"]), []).append(message)
        return list(groups.values()) if len(groups) > 1 else None
    return None


def _log_failed(batch: list[dict], error: str) -> None:
    logger.warning(
        "Push notifications could not be sent",
        extra={"fields": {"event": "push_failed", "count": len(batch), "error": error}},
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


EXCHANGE_TEXT = {
    "accepted": {
        "en": (
            "Exchange accepted",
            "{store} accepted your exchange for order {reference}. The courier will bring it.",
        ),
        "ar": ("تم قبول الاستبدال", "قبل {store} استبدال طلبك {reference}. سيجلبه المندوب."),
    },
    "declined": {
        "en": ("Exchange declined", "{store} declined your exchange for order {reference}."),
        "ar": ("تم رفض الاستبدال", "رفض {store} استبدال طلبك {reference}."),
    },
}


def notify_exchange(customer_id: str, store_id: str, reference: str, answer: str) -> None:
    """Tell the customer's phones the store's answer to their exchange request."""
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
        url = f"/order/{store_id}-{reference}"
        send(
            [
                message(
                    token, language, EXCHANGE_TEXT[answer], url, store=store[0], reference=reference
                )
                for token, language in devices
            ]
        )
    except Exception:
        logger.exception("Exchange notification failed", extra={"fields": {"event": "push_failed"}})


def notify_new_products(store_id: str) -> None:
    """Tell the phones that saved the store that it added products, once a day at most."""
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
        url = f"/store/{store_id}"
        send(
            [
                message(token, language, NEW_PRODUCTS_TEXT, url, store=store[0])
                for token, language in devices
            ]
        )
    except Exception:
        logger.exception(
            "New product notification failed", extra={"fields": {"event": "push_failed"}}
        )


def notify_store_offer(
    store_id: str,
    kind: str,
    url: str,
    *,
    percent: int | None = None,
    amount: int | None = None,
    **values,
) -> None:
    """Tell the phones that saved the store about its new discount (OFFER_TEXT[kind]): `percent`
    or `amount` IQD off. At most one a day of each kind per store; none while the store is
    closed to orders."""
    from backend.store_pause import pause_of

    try:
        with open_database() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT name, seller_profile FROM wasl_stores WHERE id = %s AND deleted_at IS NULL",
                    (store_id,),
                )
                store = cursor.fetchone()
                if store is None or pause_of(store[1] if isinstance(store[1], dict) else None):
                    return
                cursor.execute(
                    "SELECT token, language FROM wasl_push_devices WHERE store_ids @> ARRAY[%s]::text[]",
                    (store_id,),
                )
                devices = cursor.fetchall()
                if not devices:
                    return
                # Claims today's notification of this kind; nothing comes back when the store
                # sent one of this kind in the last 24 hours. A new row gets no "new products"
                # time (-infinity). The column is one of OFFER_COLUMNS, never outside text.
                column = OFFER_COLUMNS[kind]
                cursor.execute(
                    f"""
                    INSERT INTO wasl_push_store_notices (store_id, last_sent_at, {column})
                    VALUES (%s, '-infinity', now())
                    ON CONFLICT (store_id) DO UPDATE SET {column} = now()
                    WHERE wasl_push_store_notices.{column} IS NULL
                       OR wasl_push_store_notices.{column} <= now() - interval '1 day'
                    RETURNING store_id
                    """,
                    (store_id,),
                )
                if cursor.fetchone() is None:
                    return

        def discount(language: str) -> str:
            return money(language, amount) if amount is not None else f"{percent}%"

        sent = send(
            [
                message(
                    token,
                    language,
                    OFFER_TEXT[kind],
                    url,
                    store=store[0],
                    discount=discount(language),
                    **values,
                )
                for token, language in devices
            ]
        )
        log_event(
            "store_offer_notified",
            f"Store {kind} notification sent",
            storeId=store_id,
            kind=kind,
            phones=sent,
        )
    except Exception:
        logger.exception(
            "Store offer notification failed", extra={"fields": {"event": "push_failed"}}
        )


def notify_flash_sale(sale_id: str) -> None:
    """A flash sale that has just started, to the phones that saved its store."""
    try:
        with open_database() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT f.store_id, f.product_id, f.percent, f.amount_iqd, p.name
                    FROM wasl_flash_sales AS f
                    JOIN wasl_products AS p ON p.store_id = f.store_id AND p.id = f.product_id
                    WHERE f.id = %s AND f.state = 'running'
                      AND p.deleted_at IS NULL AND p.hidden_at IS NULL
                    """,
                    (sale_id,),
                )
                sale = cursor.fetchone()
    except Exception:
        logger.exception("Flash sale notification failed", extra={"fields": {"saleId": sale_id}})
        return
    if sale is None:
        return
    store_id, product_id, percent, amount, name = sale
    notify_store_offer(
        store_id, "flash", f"/product/{product_id}", percent=percent, amount=amount, product=name
    )


def announce_coupons() -> None:
    """Coupons the store chose to announce (wasl_coupons.notify_saved), once they work: not
    paused, their first day come, not ended or deleted. Each is claimed (announced_at) before
    sending, so it goes out once; the store's once-a-day limit still applies."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT id, store_id, code, kind, value FROM wasl_coupons
                WHERE notify_saved AND announced_at IS NULL AND deleted_at IS NULL
                  AND store_id IS NOT NULL AND NOT paused
                  AND (starts_at IS NULL OR starts_at <= now())
                  AND (ends_at IS NULL OR ends_at > now())
                ORDER BY created_at
                LIMIT 50
                FOR UPDATE SKIP LOCKED
                """
            )
            coupons = cursor.fetchall()
            if not coupons:
                return
            cursor.execute(
                "UPDATE wasl_coupons SET announced_at = now() WHERE id = ANY(%s)",
                ([coupon[0] for coupon in coupons],),
            )
    for _coupon_id, store_id, code, kind, value in coupons:
        notify_store_offer(
            store_id,
            "coupon",
            f"/store/{store_id}",
            percent=value if kind == "percent" else None,
            amount=value if kind == "amount" else None,
            code=code,
        )


def announce_bundle_deals(today=None) -> None:
    """Bundle deals on their first running day (on, within their days) that weren't announced
    yet: each gets "announcedOn", and the phones that saved the store hear about its biggest
    new one."""
    from backend.bundle_deals import running
    from backend.free_delivery import baghdad_today

    today = today or baghdad_today()

    def waiting(deals) -> bool:
        return isinstance(deals, list) and any(
            running(deal, today) and not deal.get("announcedOn") for deal in deals
        )

    fresh_by_store = []
    with open_database() as connection:
        with connection.cursor() as cursor:
            # Read without locking (deals that start on a later day stay here until then);
            # only a store with a deal to announce now is locked, briefly.
            cursor.execute(
                """
                SELECT id, bundle_deals FROM wasl_stores
                WHERE deleted_at IS NULL
                  AND jsonb_path_exists(
                      bundle_deals, '$[*] ? (@.on == true && !exists(@.announcedOn))'
                  )
                """
            )
            due = [store_id for store_id, deals in cursor.fetchall() if waiting(deals)]
            for store_id in due:
                cursor.execute(
                    """
                    SELECT bundle_deals FROM wasl_stores
                    WHERE id = %s FOR NO KEY UPDATE SKIP LOCKED
                    """,
                    (store_id,),
                )
                row = cursor.fetchone()
                deals = row[0] if row else None
                if not waiting(deals):
                    continue
                fresh = [
                    deal for deal in deals if running(deal, today) and not deal.get("announcedOn")
                ]
                if not fresh:
                    continue
                for deal in fresh:
                    deal["announcedOn"] = today.isoformat()
                cursor.execute(
                    "UPDATE wasl_stores SET bundle_deals = %s WHERE id = %s",
                    (Jsonb(deals), store_id),
                )
                fresh_by_store.append((store_id, max(fresh, key=lambda deal: deal["percent"])))
    for store_id, deal in fresh_by_store:
        notify_bundle(store_id, deal["minPieces"], deal["percent"])


def notify_bundle(store_id: str, pieces: int, percent: int) -> None:
    """A bundle deal that is on now, to the phones that saved the store."""
    notify_store_offer(store_id, "bundle", f"/store/{store_id}", percent=percent, pieces=pieces)


def notify_price_drop(store_id: str, product_id: str, old_price: int) -> None:
    """Tell the phones that saved the product that it's cheaper than `old_price` now.

    Only for a product customers can see and buy. Sent when no drop was announced for it
    yet, when the new price is lower than the last one announced (and that was a day or more
    ago), or a week after the last one.

    The announcement is claimed before sending, so two quick price changes can't both send
    it. When no notification gets through (Expo down or refusing), the claim is given back,
    so the next price drop is announced."""
    claimed = None
    try:
        with open_database() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT p.name, p.price_iqd FROM wasl_products AS p
                    JOIN wasl_stores AS s ON s.id = p.store_id
                    WHERE p.store_id = %s AND p.id = %s
                      AND p.deleted_at IS NULL AND s.deleted_at IS NULL
                      AND p.hidden_at IS NULL AND p.stock > 0
                    """,
                    (store_id, product_id),
                )
                product = cursor.fetchone()
                if product is None or product[1] >= old_price:
                    return
                name, price = product
                # The last announcement, kept to give it back if nothing gets through.
                cursor.execute(
                    """
                    SELECT price_iqd, sent_at FROM wasl_price_drop_notices
                    WHERE store_id = %s AND product_id = %s
                    FOR UPDATE
                    """,
                    (store_id, product_id),
                )
                before = cursor.fetchone()
                # Claims the announcement; nothing comes back when it was announced already.
                cursor.execute(
                    """
                    INSERT INTO wasl_price_drop_notices AS n (store_id, product_id, price_iqd)
                    VALUES (%s, %s, %s)
                    ON CONFLICT (store_id, product_id) DO UPDATE
                    SET price_iqd = EXCLUDED.price_iqd, sent_at = now()
                    WHERE (n.price_iqd > EXCLUDED.price_iqd
                           AND n.sent_at <= now() - interval '1 day')
                       OR n.sent_at <= now() - interval '7 days'
                    RETURNING n.sent_at
                    """,
                    (store_id, product_id, price),
                )
                claim = cursor.fetchone()
                if claim is None:
                    return
                claimed = (before, claim[0])
                cursor.execute(
                    "SELECT token, language FROM wasl_push_devices WHERE product_ids @> ARRAY[%s]::text[]",
                    (product_id,),
                )
                devices = cursor.fetchall()
        if not devices:
            return
        sent = send(
            [
                message(
                    token,
                    language,
                    PRICE_DROP_TEXT,
                    f"/product/{product_id}",
                    product=name,
                    price=money(language, price),
                    was=money(language, old_price),
                )
                for token, language in devices
            ]
        )
        if sent == 0:
            give_back_price_drop(store_id, product_id, *claimed)
            log_event("price_drop_not_sent", "Price drop not sent, it can be announced again")
            return
        claimed = None  # Sent: kept, whatever happens next.
        log_event("price_drop_sent", "Price drop alerts sent", count=sent)
    except Exception:
        logger.exception(
            "Price drop notification failed", extra={"fields": {"event": "push_failed"}}
        )
        if claimed is not None:
            try:
                give_back_price_drop(store_id, product_id, *claimed)
            except Exception:
                logger.exception(
                    "Price drop claim not given back", extra={"fields": {"event": "push_failed"}}
                )


def give_back_price_drop(store_id: str, product_id: str, before, claimed_at) -> None:
    """Undo a price drop's claim that nothing was sent for: back to the last announcement, or
    no row when there was none. Only while the claim is still this one (sent_at), so a later
    announcement is never undone."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            if before is None:
                cursor.execute(
                    """
                    DELETE FROM wasl_price_drop_notices
                    WHERE store_id = %s AND product_id = %s AND sent_at = %s
                    """,
                    (store_id, product_id, claimed_at),
                )
            else:
                cursor.execute(
                    """
                    UPDATE wasl_price_drop_notices SET price_iqd = %s, sent_at = %s
                    WHERE store_id = %s AND product_id = %s AND sent_at = %s
                    """,
                    (*before, store_id, product_id, claimed_at),
                )


def send_low_stock_alerts() -> None:
    """Announce the products waiting in wasl_push_low_stock (up to 100 at a time) to the
    phones that saved them, and remove them from the queue. A product that was restocked,
    sold out or deleted in the meantime is just removed."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute("""
                DELETE FROM wasl_push_low_stock AS q
                WHERE (q.store_id, q.product_id) IN (
                    SELECT store_id, product_id FROM wasl_push_low_stock
                    ORDER BY queued_at
                    LIMIT 100
                    FOR UPDATE SKIP LOCKED
                )
                RETURNING q.store_id, q.product_id
            """)
            queued = cursor.fetchall()
            if not queued:
                return
            cursor.execute(
                """
                SELECT p.id, p.name, d.token, d.language
                FROM unnest(%s::text[], %s::text[]) AS q (store_id, product_id)
                JOIN wasl_products AS p ON p.store_id = q.store_id AND p.id = q.product_id
                JOIN wasl_stores AS s ON s.id = p.store_id
                JOIN wasl_push_devices AS d ON d.product_ids @> ARRAY[p.id]
                WHERE p.deleted_at IS NULL AND s.deleted_at IS NULL AND p.hidden_at IS NULL
                  AND p.stock BETWEEN 1 AND 6
                """,
                ([store_id for store_id, _ in queued], [product_id for _, product_id in queued]),
            )
            rows = cursor.fetchall()
    if rows:
        send(
            [
                message(token, language, LOW_STOCK_TEXT, f"/product/{product_id}", product=name)
                for product_id, name, token, language in rows
            ]
        )


# An alert nobody needed in this long is dropped.
ALERT_DAYS = 90
# Alerts sent in one round (about a minute); the rest go in the next rounds. However many
# alerts pile up, a round reads only the products and pieces waited for, never every alert.
MOST_ALERTS_PER_ROUND = 2000


def send_back_in_stock_alerts() -> None:
    """Tell the phones waiting for a product, colour or size (wasl_stock_alerts,
    backend/stock_alerts.py) that it has stock again, once, and remove their alerts.

    The alerts are claimed (removed) before sending, so each is sent once. Those whose
    notification didn't get through for a passing reason (Expo down or busy) are put back,
    so the next round (about a minute later) tries again.

    A round reads the products with stock that phones wait for, then the pieces waited for
    on them (a few per product, however many phones wait), and claims at most
    MOST_ALERTS_PER_ROUND alerts of the pieces back in stock."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "DELETE FROM wasl_stock_alerts WHERE created_at < now() - make_interval(days => %s)",
                (ALERT_DAYS,),
            )
            # Only products with some stock can have a waited piece back.
            cursor.execute("""
                SELECT p.store_id, p.id, p.name, p.data, p.stock
                FROM wasl_products AS p
                JOIN wasl_stores AS s ON s.id = p.store_id
                WHERE p.stock > 0
                  AND p.deleted_at IS NULL AND s.deleted_at IS NULL AND p.hidden_at IS NULL
                  AND EXISTS (
                      SELECT 1 FROM wasl_stock_alerts AS a
                      WHERE a.store_id = p.store_id AND a.product_id = p.id
                  )
            """)
            products = {
                (store_id, product_id): (name, data, stock)
                for store_id, product_id, name, data, stock in cursor.fetchall()
            }
            if not products:
                return
            # The pieces waited for on them: a few per product, however many phones wait.
            cursor.execute(
                """
                SELECT DISTINCT a.store_id, a.product_id, a.color, a.size
                FROM wasl_stock_alerts AS a
                JOIN unnest(%s::text[], %s::text[]) AS w (store_id, product_id)
                  ON a.store_id = w.store_id AND a.product_id = w.product_id
                """,
                ([store_id for store_id, _ in products], [product for _, product in products]),
            )
            back = []
            for store_id, product_id, color, size in cursor.fetchall():
                _name, data, stock = products[(store_id, product_id)]
                if piece_stock(data, stock, color, size) > 0:
                    back.append((store_id, product_id, color, size))
            if not back:
                return
            # Claimed by removing them, so each alert is sent once; at most
            # MOST_ALERTS_PER_ROUND, the rest wait for the next round.
            cursor.execute(
                """
                WITH picked AS (
                    SELECT a.token, a.product_id, a.color, a.size
                    FROM wasl_stock_alerts AS a
                    JOIN unnest(%s::text[], %s::text[], %s::text[], %s::text[])
                        AS b (store_id, product_id, color, size)
                      ON a.store_id = b.store_id AND a.product_id = b.product_id
                     AND a.color = b.color AND a.size = b.size
                    LIMIT %s
                    FOR UPDATE OF a SKIP LOCKED
                )
                DELETE FROM wasl_stock_alerts AS a
                USING picked, wasl_push_devices AS d
                WHERE a.token = picked.token AND a.product_id = picked.product_id
                  AND a.color = picked.color AND a.size = picked.size AND d.token = a.token
                RETURNING a.token, a.product_id, a.color, a.size, a.store_id, a.created_at,
                          d.language
                """,
                (
                    *([piece[index] for piece in back] for index in range(4)),
                    MOST_ALERTS_PER_ROUND,
                ),
            )
            claimed = cursor.fetchall()
    alerts = []
    for token, product_id, color, size, store_id, made, language in claimed:
        name = products[(store_id, product_id)][0]
        alerts.append(
            (
                # The whole alert, to put it back if needed.
                (token, product_id, color, size, store_id, made),
                message(
                    token,
                    language,
                    BACK_IN_STOCK_TEXT,
                    f"/product/{product_id}",
                    product=name,
                    piece=piece_words(language, color, size),
                ),
            )
        )
    if not alerts:
        return
    retry: list[dict] = []
    try:
        sent = send([note for _alert, note in alerts], retry)
    except Exception:
        put_back_stock_alerts([alert for alert, _note in alerts])
        raise
    again = {id(note) for note in retry}
    put_back_stock_alerts([alert for alert, note in alerts if id(note) in again])
    log_event(
        "back_in_stock_sent",
        "Back-in-stock alerts sent",
        count=sent,
        triedAgainLater=len(again),
    )


def put_back_stock_alerts(alerts: list[tuple]) -> None:
    """Put claimed back-in-stock alerts back, as they were (same day made, so they still end
    after ALERT_DAYS), for the next round to try again. Not for a phone or product that is
    gone meanwhile, nor over an alert asked for again meanwhile."""
    if not alerts:
        return
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO wasl_stock_alerts
                    (token, product_id, color, size, store_id, created_at)
                SELECT b.token, b.product_id, b.color, b.size, b.store_id, b.created_at
                FROM unnest(%s::text[], %s::text[], %s::text[], %s::text[], %s::text[],
                            %s::timestamptz[])
                    AS b (token, product_id, color, size, store_id, created_at)
                WHERE EXISTS (SELECT 1 FROM wasl_push_devices AS d WHERE d.token = b.token)
                  AND EXISTS (
                      SELECT 1 FROM wasl_products AS p
                      WHERE p.store_id = b.store_id AND p.id = b.product_id
                  )
                ON CONFLICT DO NOTHING
                """,
                tuple([alert[index] for alert in alerts] for index in range(6)),
            )
    log_event("back_in_stock_put_back", "Back-in-stock alerts kept for later", count=len(alerts))


BAGHDAD = ZoneInfo("Asia/Baghdad")


def reminder_time(now: datetime | None = None) -> bool:
    """Daytime in Baghdad, when cart reminders may go out."""
    hour = (now or datetime.now(timezone.utc)).astimezone(BAGHDAD).hour
    return cart_reminders.REMINDER_START <= hour < cart_reminders.REMINDER_END


def claim_cart_reminders() -> tuple[list[tuple], datetime | None]:
    """Mark the phones whose cart reminder is due as reminded, and return their cart pieces
    (token, product, size, colour, price then) and the time they were marked."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                DELETE FROM wasl_cart_reminders
                WHERE coalesce(reminded_at, added_at) < now() - make_interval(days => %s)
                """,
                (cart_reminders.KEEP_DAYS,),
            )
            # A phone is due when a piece of a product never reminded has waited long
            # enough; all its waiting pieces are then reminded together.
            cursor.execute(
                """
                WITH due AS (
                    SELECT DISTINCT r.token FROM wasl_cart_reminders AS r
                    WHERE r.in_cart AND r.reminded_at IS NULL
                      AND r.added_at <= now() - make_interval(hours => %s)
                      AND NOT EXISTS (
                          SELECT 1 FROM wasl_cart_reminders AS o
                          WHERE o.token = r.token AND o.product_id = r.product_id
                            AND o.reminded_at IS NOT NULL
                      )
                    LIMIT 500
                )
                UPDATE wasl_cart_reminders AS r SET reminded_at = now()
                FROM due
                WHERE r.token = due.token AND r.in_cart AND r.reminded_at IS NULL
                RETURNING r.token, r.product_id, r.size, r.color, r.price_iqd, r.added_at,
                          r.reminded_at
                """,
                (cart_reminders.REMINDER_HOURS,),
            )
            rows = cursor.fetchall()
    rows.sort(key=lambda row: (row[0], row[5]))
    return [row[:5] for row in rows], (rows[0][6] if rows else None)


def cart_details(rows: list[tuple]) -> tuple[dict, dict]:
    """The shown products of these pieces ({id: (name, data, stock, price)}) and the
    phones' languages ({token: language})."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT p.id, p.name, p.data, p.stock, p.price_iqd
                FROM wasl_products AS p JOIN wasl_stores AS s ON s.id = p.store_id
                WHERE p.id = ANY(%s)
                  AND p.deleted_at IS NULL AND s.deleted_at IS NULL AND p.hidden_at IS NULL
                """,
                (list({row[1] for row in rows}),),
            )
            products = {row[0]: row[1:] for row in cursor.fetchall()}
            cursor.execute(
                "SELECT token, language FROM wasl_push_devices WHERE token = ANY(%s)",
                (list({row[0] for row in rows}),),
            )
            languages = dict(cursor.fetchall())
    return products, languages


def cart_messages(rows: list[tuple], products: dict, languages: dict) -> list[dict]:
    """One reminder per phone, from its cart pieces as they are now."""
    carts: dict[str, list[dict]] = {}
    for token, product_id, size, color, price_then in rows:
        product = products.get(product_id)
        if product is None or token not in languages:
            continue
        name, data, stock, price = product
        carts.setdefault(token, []).append(
            {
                "name": name,
                "size": size,
                "color": color,
                "left": piece_stock(data, stock, color, size),
                "price": price,
                "was": price_then,
            }
        )
    messages = []
    for token, pieces in carts.items():
        chosen = cart_reminders.pick_reminder(pieces)
        if chosen is None:
            continue
        kind, piece, others = chosen
        language = languages[token]
        more = cart_reminders.MORE_TEXT[language].format(count=others) if others else ""
        messages.append(
            message(
                token,
                language,
                cart_reminders.CART_TEXT[kind],
                "/cart",
                product=piece["name"],
                piece=piece_words(language, piece["color"], piece["size"]),
                price=money(language, piece["price"] or 0),
                was=money(language, piece["was"] or 0),
                left=piece["left"],
                more=more,
            )
        )
    return messages


def send_cart_reminders(now: datetime | None = None) -> None:
    """Send the cart reminders that are due (backend/cart_reminders.py), in Baghdad's
    daytime. Those that didn't get through for a passing reason are tried again next round."""
    if not reminder_time(now):
        return
    rows, claimed_at = claim_cart_reminders()
    if not rows:
        return
    products, languages = cart_details(rows)
    messages = cart_messages(rows, products, languages)
    if not messages:
        return
    retry: list[dict] = []
    try:
        sent = send(messages, retry)
    except Exception:
        put_back_cart_reminders([note["to"] for note in messages], claimed_at)
        raise
    put_back_cart_reminders([note["to"] for note in retry], claimed_at)
    log_event("cart_reminders_sent", "Cart reminders sent", count=sent, triedAgainLater=len(retry))


def send_first_order_nudges(now: datetime | None = None) -> None:
    """Send the due first-order reminders (backend/first_order_nudge.py), in Baghdad's
    daytime: each customer's code to every phone they get notifications on."""
    if not reminder_time(now):
        return
    codes = dict(first_order_nudge.claim_nudges())
    if not codes:
        return
    messages = [
        message(
            token,
            language,
            first_order_nudge.TEXT,
            "/cart",
            code=codes[customer_id],
            percent=first_order_nudge.PERCENT,
            max=money(language, first_order_nudge.MAX_DISCOUNT_IQD),
            min=money(language, first_order_nudge.MIN_ORDER_IQD),
            days=first_order_nudge.VALID_DAYS,
        )
        for token, language, customer_id in first_order_nudge.devices_of(list(codes))
    ]
    sent = send(messages) if messages else 0
    log_event(
        "first_order_nudges_sent",
        "First-order reminders sent",
        customers=len(codes),
        count=sent,
    )


def send_weekly_news(now: datetime | None = None) -> None:
    """On Thursday evening, send "New this week" (backend/weekly_news.py) to the next phones
    not sent it yet this week; those whose stores added nothing get nothing."""
    if not weekly_news.news_time(now):
        return
    devices = weekly_news.claim_devices()
    if not devices:
        return
    news = weekly_news.news_of([token for token, _language in devices])
    messages = []
    for token, language in devices:
        if token not in news:
            continue
        title, body = weekly_news.words(language, news[token])
        # The words are filled in already (a store's name may hold braces).
        note = message(
            token, language, {"en": ("{title}", "{body}")}, weekly_news.URL, title=title, body=body
        )
        # Not urgent: Android may hold it a little to save battery.
        note["priority"] = "normal"
        messages.append(note)
    sent = send(messages) if messages else 0
    log_event(
        "weekly_news_sent",
        "New this week sent",
        phones=len(devices),
        withNews=len(messages),
        count=sent,
    )


def put_back_cart_reminders(tokens: list[str], claimed_at: datetime | None) -> None:
    """Make these phones' just-claimed cart reminders due again."""
    if not tokens:
        return
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE wasl_cart_reminders SET reminded_at = NULL
                WHERE token = ANY(%s) AND reminded_at = %s
                """,
                (tokens, claimed_at),
            )


def start_low_stock_alerts() -> threading.Event:
    """Start and end flash sales (backend/flash_sales.py), send the queued low-stock alerts,
    the back-in-stock alerts, the cart reminders, the first-order reminders and the weekly
    "New this week", and read the push
    delivery reports that are due, about once a minute, until the returned event is set."""
    stop = threading.Event()

    def run() -> None:
        while not stop.wait(LOW_STOCK_SECONDS):
            try:
                send_low_stock_alerts()
            except Exception:
                logger.exception(
                    "Low-stock notifications failed", extra={"fields": {"event": "push_failed"}}
                )
            try:
                send_back_in_stock_alerts()
            except Exception:
                logger.exception(
                    "Back-in-stock notifications failed",
                    extra={"fields": {"event": "push_failed"}},
                )
            try:
                run_flash_sales()
            except Exception:
                logger.exception(
                    "Flash sales failed", extra={"fields": {"event": "flash_sales_failed"}}
                )
            for announce in (announce_coupons, announce_bundle_deals):
                try:
                    announce()
                except Exception:
                    logger.exception(
                        "Discount announcements failed",
                        extra={"fields": {"event": "push_failed"}},
                    )
            try:
                send_cart_reminders()
            except Exception:
                logger.exception(
                    "Cart reminders failed", extra={"fields": {"event": "push_failed"}}
                )
            try:
                send_first_order_nudges()
            except Exception:
                logger.exception(
                    "First-order reminders failed", extra={"fields": {"event": "push_failed"}}
                )
            try:
                send_weekly_news()
            except Exception:
                logger.exception("New this week failed", extra={"fields": {"event": "push_failed"}})
            try:
                check_receipts(expo_headers(), forget_devices)
            except Exception:
                logger.exception(
                    "Push delivery reports failed", extra={"fields": {"event": "push_failed"}}
                )

    threading.Thread(target=run, name="low-stock-alerts", daemon=True).start()
    return stop
