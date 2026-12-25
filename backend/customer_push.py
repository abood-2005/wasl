"""The Mooda app registers each phone here for push notifications (backend/push.py).

PUT /api/customer/push-device with the phone's Expo push token, the app's language and
the stores and products saved in Favorites. With a signed-in customer's token in the Authorization
header, the phone also gets that customer's order notifications; without one (signed
out), it gets none. The app sends this when it opens and whenever the language, the
saved stores and products, or the signed-in customer change.

Notifications are always sent in Arabic, whatever language the app is in: the phone is saved
with NOTIFICATION_LANGUAGE, which every sender reads (backend/push.py).

New phones are limited to NEW_DEVICES_PER_HOUR an hour from one internet address (an IPv6
address's /64, like sign-in codes) and PUSH_NEW_DEVICES_PER_HOUR an hour from all addresses
together, so made-up phones can't be added without end.
"""

import os
import threading
import time
from collections import deque
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from backend.customer_auth import bearer, code_ip_key, require_customer
from backend.database import open_database
from backend.login_limits import client_ip

router = APIRouter(prefix="/api/customer", tags=["customer"])

PushToken = Annotated[
    str, StringConstraints(pattern=r"^Expo(nent)?PushToken\[[A-Za-z0-9_-]{1,200}\]$")
]
Id = Annotated[str, StringConstraints(min_length=1, max_length=64)]


# The language of every notification.
NOTIFICATION_LANGUAGE = "ar"


class PushDeviceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: PushToken
    # The app's language: the app sends it, but notifications don't follow it.
    language: Literal["en", "ar"]
    storeIds: Annotated[list[Id], Field(max_length=500)] = []
    productIds: Annotated[list[Id], Field(max_length=500)] = []


# New phones one internet address may register per hour (the app registers a phone once;
# later calls update it). Kept in memory: the API is a single process.
NEW_DEVICES_PER_HOUR = 30
# New phones per hour from all addresses together: raise it on Railway (wasl_api) if real new
# phones are refused (the app tries again the next time it opens).
ALL_NEW_DEVICES_PER_HOUR = int(os.getenv("PUSH_NEW_DEVICES_PER_HOUR", "1000"))
_all_new_devices: deque = deque()
# Phones that haven't opened the app for this long are forgotten.
FORGET_AFTER_DAYS = 120
_new_devices: dict[str, deque] = {}
_lock = threading.Lock()
_last_cleanup = 0.0


def _may_add_device(ip: str) -> bool:
    now = time.monotonic()
    with _lock:
        if len(_new_devices) > 10_000:
            for key in [k for k, v in _new_devices.items() if not v or now - v[-1] > 3600]:
                del _new_devices[key]
        recent = _new_devices.setdefault(ip, deque())
        while recent and now - recent[0] > 3600:
            recent.popleft()
        while _all_new_devices and now - _all_new_devices[0] > 3600:
            _all_new_devices.popleft()
        if len(recent) >= NEW_DEVICES_PER_HOUR:
            return False
        if len(_all_new_devices) >= ALL_NEW_DEVICES_PER_HOUR:
            return False
        recent.append(now)
        _all_new_devices.append(now)
        return True


def optional_customer(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
) -> dict | None:
    """The signed-in customer, or None when signed out or the sign-in has ended."""
    if credentials is None:
        return None
    try:
        return require_customer(credentials)
    except HTTPException:
        return None


@router.put("/push-device", status_code=status.HTTP_204_NO_CONTENT)
def save_push_device(
    request: PushDeviceRequest,
    http_request: Request,
    customer: dict | None = Depends(optional_customer),
):
    global _last_cleanup
    with open_database() as connection:
        with connection.cursor() as cursor:
            if time.monotonic() - _last_cleanup > 3600:
                _last_cleanup = time.monotonic()
                cursor.execute(
                    "DELETE FROM wasl_push_devices"
                    " WHERE updated_at < now() - make_interval(days => %s)",
                    (FORGET_AFTER_DAYS,),
                )
            cursor.execute("SELECT 1 FROM wasl_push_devices WHERE token = %s", (request.token,))
            if cursor.fetchone() is None and not _may_add_device(
                code_ip_key(client_ip(http_request))
            ):
                raise HTTPException(
                    status_code=429,
                    detail="Too many phones registered. Try again later.",
                    headers={"Retry-After": "3600"},
                )
            # Only stores and products that exist are kept.
            cursor.execute(
                "SELECT coalesce(array_agg(id), '{}') FROM wasl_stores"
                " WHERE id = ANY(%s) AND deleted_at IS NULL",
                (sorted(set(request.storeIds)),),
            )
            store_ids = sorted(cursor.fetchone()[0])
            cursor.execute(
                "SELECT coalesce(array_agg(DISTINCT id), '{}') FROM wasl_products"
                " WHERE id = ANY(%s) AND deleted_at IS NULL AND hidden_at IS NULL",
                (sorted(set(request.productIds)),),
            )
            product_ids = sorted(cursor.fetchone()[0])
            cursor.execute(
                """
                INSERT INTO wasl_push_devices
                    (token, customer_id, language, store_ids, product_ids)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (token) DO UPDATE SET
                    customer_id = EXCLUDED.customer_id,
                    language = EXCLUDED.language,
                    store_ids = EXCLUDED.store_ids,
                    product_ids = EXCLUDED.product_ids,
                    updated_at = now()
                """,
                (
                    request.token,
                    customer["id"] if customer else None,
                    NOTIFICATION_LANGUAGE,
                    store_ids,
                    product_ids,
                ),
            )
            # Every account that signs in on this phone (admin "Customers to watch").
            if customer:
                cursor.execute(
                    """
                    INSERT INTO wasl_device_accounts (token, customer_id)
                    VALUES (%s, %s)
                    ON CONFLICT (token, customer_id) DO UPDATE SET last_seen = now()
                    """,
                    (request.token, customer["id"]),
                )
