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
