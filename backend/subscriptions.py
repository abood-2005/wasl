"""The store subscription rule, in one place.

A subscription runs in 30-day cycles from its start date (Baghdad dates).
`paidCycleIndex` is the last cycle that was paid; the current cycle is paid
when the two match. The admin site only shows what `subscription_status`
returns, so changing the rule here changes it everywhere.
"""

from datetime import date, timedelta

CYCLE_DAYS = 30


def start_date(subscription) -> date | None:
    try:
        return date.fromisoformat(subscription["startedAt"])
    except (KeyError, TypeError, ValueError):
        return None


def current_cycle(started: date, today: date) -> int:
    return max(0, (today - started).days // CYCLE_DAYS)


def subscription_status(subscription, today: date) -> dict:
    """Status, cycle, next due date and days until it (negative: overdue)."""
    started = start_date(subscription)
    if started is None:
        return {"status": "Unknown", "cycle": None, "dueDate": None, "daysUntilDue": None}

    cycle = current_cycle(started, today)
    paid = subscription.get("paidCycleIndex") == cycle
    # Paid: due when the next cycle starts. Not paid: due since this cycle began.
    due = started + timedelta(days=CYCLE_DAYS * (cycle + 1 if paid else cycle))
    return {
        "status": "Paid" if paid else "Not paid",
        "cycle": cycle,
        "dueDate": due.isoformat(),
        "daysUntilDue": (due - today).days,
    }
