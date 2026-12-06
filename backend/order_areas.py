"""The Arabic name of the area of an app order's map pin, such as "بغداد، المنصور، حي الاندلس، محلة 613".

The courier slip and the order details on the seller site show it, so nobody types the pin's
coordinates into a map. Once per pin: every RUN_SECONDS this looks up the orders whose pin
has no name yet, through OpenStreetMap's Nominatim, at most one lookup a second (its usage
rule), and saves the name in the order's data as "area". Only the pin's coordinates are sent.

data.areaLookedUpAt marks an order as looked up (even when no name was found), so it is asked
once; two copies of the API can't both ask. A customer changing the address removes both, so
the new pin is looked up (backend/customer_orders.py). If Nominatim can't be reached, the
order is unmarked and tried again on the next run.
"""

import json
import logging
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from psycopg.types.json import Jsonb

from backend.database import open_database

logger = logging.getLogger("wasl")

RUN_SECONDS = 60
PER_RUN = 20
LOOKUP_GAP_SECONDS = 1.1
RECENT_DAYS = 14
NOMINATIM = "https://nominatim.openstreetmap.org/reverse"

# Nominatim's address parts, biggest first. In Iraq: the city; the area (its ناحية, such as
# المنصور or الكرادة); the named quarter (حي الاندلس); the block number (محلة 613).
CITY = ("city", "town", "village")
AREA = ("subdistrict", "suburb", "municipality", "city_district", "district")
QUARTER = ("quarter", "residential")
BLOCK = ("neighbourhood", "hamlet")
# Words before an area's name that the slip doesn't need.
PREFIXES = ("ناحية ", "قضاء ", "بلدية ")


def short(name: str) -> str:
    name = name.strip()
    for prefix in PREFIXES:
        if name.startswith(prefix):
            return name[len(prefix) :].strip()
    return name


def area_name(answer: dict) -> str | None:
    """ "بغداد، المنصور، حي الاندلس، محلة 613" from a Nominatim answer; None if it names
    nothing."""
    address = answer.get("address") if isinstance(answer, dict) else None
    if not isinstance(address, dict):
        return None

    def first(keys):
        for key in keys:
            value = address.get(key)
            # "ناحية مركز قضاء الكرخ" (the district's centre) names no area: the next one does.
            if isinstance(value, str) and value.strip() and "مركز" not in value.replace("ک", "ك"):
                return short(value)
        return None

    parts = []
    for keys in (CITY, AREA, QUARTER, BLOCK):
        name = first(keys)
        if name and name not in parts:
            parts.append(name)
    return "، ".join(parts)[:120] or None


def look_up(latitude: float, longitude: float) -> str | None:
    """The area's Arabic name; raises URLError/OSError/ValueError when there's no answer."""
    query = urllib.parse.urlencode(
        {
            "format": "jsonv2",
            "lat": f"{latitude:.6f}",
            "lon": f"{longitude:.6f}",
            "zoom": 18,
            "addressdetails": 1,
            "accept-language": "ar",
        }
    )
    request = urllib.request.Request(
        f"{NOMINATIM}?{query}",
        # Nominatim asks every app to name itself.
        headers={"User-Agent": "Mooda-API/1.0 (+https://mooda.company)"},
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        return area_name(json.loads(response.read()))


def claim_pinned_orders(cursor) -> list[tuple]:
    """Mark the orders whose pin needs a name and return (store_id, reference, location)."""
    cursor.execute(
        """
        UPDATE wasl_orders AS o
        SET data = o.data || jsonb_build_object('areaLookedUpAt', now())
        WHERE (o.store_id, o.reference) IN (
            SELECT store_id, reference FROM wasl_orders
            WHERE deleted_at IS NULL
              AND created_at > now() - make_interval(days => %s)
              AND jsonb_typeof(data -> 'addressDetails' -> 'location') = 'object'
              AND NOT (data ? 'areaLookedUpAt')
            ORDER BY created_at
            LIMIT %s
            FOR UPDATE SKIP LOCKED
        )
        RETURNING o.store_id, o.reference, o.data -> 'addressDetails' -> 'location'
        """,
        (RECENT_DAYS, PER_RUN),
    )
    return cursor.fetchall()


def save_area(cursor, store_id: str, reference: str, location: dict, area: str) -> None:
    """Saves the name, unless the customer moved the pin meanwhile."""
    cursor.execute(
        """
        UPDATE wasl_orders SET data = data || %s
        WHERE store_id = %s AND reference = %s
          AND data -> 'addressDetails' -> 'location' = %s
        """,
        (Jsonb({"area": area}), store_id, reference, Jsonb(location)),
    )


def unclaim(cursor, store_id: str, reference: str) -> None:
    cursor.execute(
        "UPDATE wasl_orders SET data = data - 'areaLookedUpAt' WHERE store_id = %s AND reference = %s",
        (store_id, reference),
    )


def name_pinned_orders(sleep=time.sleep) -> int:
    """Look up the pins waiting for a name; answers how many got one."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            claimed = claim_pinned_orders(cursor)
    named = 0
    for index, (store_id, reference, location) in enumerate(claimed):
        if index:
            sleep(LOOKUP_GAP_SECONDS)
        try:
            area = look_up(float(location["latitude"]), float(location["longitude"]))
        except (urllib.error.URLError, OSError, ValueError, KeyError, TypeError) as error:
            logger.warning("Area lookup failed (status %s)", getattr(error, "code", None))
            # Nominatim can't be reached: these orders wait for the next run.
            with open_database() as connection:
                with connection.cursor() as cursor:
                    for store, ref, _ in claimed[index:]:
                        unclaim(cursor, store, ref)
            break
        if not area:
            continue
        with open_database() as connection:
            with connection.cursor() as cursor:
                save_area(cursor, store_id, reference, location, area)
        named += 1
    if named:
        logger.info("Areas named for %s orders", named, extra={"fields": {"orders": named}})
    return named


def start_order_areas() -> threading.Event:
    """Name new pins every RUN_SECONDS, until the returned event is set."""
    stop = threading.Event()

    def run() -> None:
        while not stop.wait(RUN_SECONDS):
            try:
                name_pinned_orders(sleep=stop.wait)
            except Exception:
                logger.exception("Order areas failed")

    threading.Thread(target=run, name="order-areas", daemon=True).start()
    return stop
