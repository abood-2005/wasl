"""Closing a store to orders until a date, with a message ("Back on 10 January").

The store's Owner or Admin sets it on the seller site (Settings): the day the store takes
orders again, and an optional message. It is kept in wasl_stores.seller_profile as
"pausedUntil" (YYYY-MM-DD) and "pauseMessage". Until that day (Baghdad time) the store and
its products stay visible in the Mooda app, with the message, but no order can be placed
(backend/customer_orders.py); from that day it takes orders again by itself.

While paused, the app gets no delivery fee for the store (backend/customer_stores.py), so
older app versions, which don't know about pausing, already show it as not taking orders.
"""

from datetime import date, datetime, timedelta
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, StringConstraints

from backend.auth import require_permission, require_ready_store
from backend.database import open_database
from backend.permissions import Permission
from backend.store_helpers import lock_active_store, record_store_activity

router = APIRouter(prefix="/api/store", tags=["store"])

BAGHDAD = ZoneInfo("Asia/Baghdad")
MAX_DAYS = 366


def today() -> date:
    return datetime.now(BAGHDAD).date()


def pause_of(profile: dict | None) -> dict | None:
    """{"until": "2027-01-10", "message": "..."} while the store is closed; else None."""
    profile = profile if isinstance(profile, dict) else {}
    try:
        until = date.fromisoformat(str(profile.get("pausedUntil")))
    except ValueError:
        return None
    if until <= today():
        return None
    message = profile.get("pauseMessage")
    return {"until": until.isoformat(), "message": message if isinstance(message, str) else ""}


def day_text(day: str) -> str:
    """ "10 January 2027" for the activity log and messages."""
    day = date.fromisoformat(day)
    return f"{day.day} {day:%B %Y}"


class PauseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # The day the store takes orders again; null opens it now.
    until: date | None
    message: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] = ""


@router.get("/pause")
def get_pause(identity: dict = Depends(require_ready_store)):
    with open_database() as connection:
        with connection.cursor() as cursor:
            (profile,) = lock_active_store(
                cursor, identity["store_id"], lock="share", columns="seller_profile"
            )
    return {"pause": pause_of(profile)}


@router.put("/pause")
def set_pause(
    request: PauseRequest,
    identity: dict = Depends(require_permission(Permission.MANAGE_SETTINGS)),
):
    if request.until is not None:
        if request.until <= today():
            raise HTTPException(
                status_code=400, detail="Choose a day after today for when you're back."
            )
        if request.until > today() + timedelta(days=MAX_DAYS):
            raise HTTPException(status_code=400, detail="Choose a day within the next year.")

    change = (
        {"pausedUntil": request.until.isoformat(), "pauseMessage": request.message}
        if request.until is not None
        else {"pausedUntil": None, "pauseMessage": ""}
    )
    with open_database() as connection:
        with connection.cursor() as cursor:
            (old_profile,) = lock_active_store(
                cursor, identity["store_id"], lock="update", columns="seller_profile"
            )
            was = pause_of(old_profile)
            cursor.execute(
                """
                UPDATE wasl_stores
                SET seller_profile = COALESCE(seller_profile, '{}'::jsonb) || %s
                WHERE id = %s
                """,
                (Jsonb(change), identity["store_id"]),
            )
            now = pause_of({**(old_profile or {}), **change})
            if now != was:
                record_store_activity(
                    cursor,
                    identity,
                    "Store closed to orders" if now else "Store open to orders",
                    f"Closed until {day_text(now['until'])}."
                    + (f' Message: "{now["message"]}".' if now["message"] else "")
                    if now
                    else "Taking orders again.",
                )
    return {"pause": now}
