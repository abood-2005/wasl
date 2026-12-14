"""What the events code shares (admin_events.py, store_events.py, customer_events.py)."""

# Today in Baghdad, the day events start and end by.
TODAY = "(now() AT TIME ZONE 'Asia/Baghdad')::date"
# An event the app shows now (`ev` is wasl_events).
RUNNING = f"ev.starts_on <= {TODAY} AND ev.ends_on >= {TODAY}"


def in_event_condition() -> str:
    """A product (`p`) approved for the running event given as the next %s value."""
    return f"""EXISTS (
        SELECT 1 FROM wasl_event_products AS ep
        JOIN wasl_events AS ev ON ev.id = ep.event_id
        WHERE ep.event_id = %s AND ep.store_id = p.store_id AND ep.product_id = p.id
          AND ep.status = 'approved' AND {RUNNING}
    )"""


def mark_event_lines(cursor, store_id: str, lines: list[dict], asked: dict) -> None:
    """Marks the order's lines added to the cart from an event's page (`asked`: {(productId,
    size, color): event id}, the app's word) with "eventId", when the product is approved for
    that event and the event runs today. The admin's event orders count only these."""
    if not asked:
        return
    cursor.execute(
        f"""
        SELECT ep.event_id, ep.product_id
        FROM wasl_event_products AS ep
        JOIN wasl_events AS ev ON ev.id = ep.event_id
        WHERE ep.store_id = %s AND ep.status = 'approved' AND {RUNNING}
          AND ep.event_id = ANY(%s)
        """,
        (store_id, sorted(set(asked.values()))),
    )
    approved = set(cursor.fetchall())
    for line in lines:
        event_id = asked.get((line["productId"], line["size"], line["color"]))
        if event_id and (event_id, line["productId"]) in approved:
            line["eventId"] = event_id
