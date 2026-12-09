"""Mooda's background jobs, and where they run.

Each job is a loop that wakes up about once a minute, with nobody asking: stock alerts and
push delivery reports (push.py), product looks (looks.py), order reminders
(order_reminders.py), courier emails (courier_orders_email.py), order areas
(order_areas.py), and copying and cleaning up photos (photo_store.py).

They run in the worker service, `python -m backend.worker` (backend/worker.py), when the API
service has BACKGROUND_JOBS=worker; otherwise they run inside the API, as before. Every job
claims its work in the database, so for the minute or two while both run (switching over),
nothing is sent twice.
"""

import os
import threading

from backend.courier_orders_email import start_courier_emails
from backend.looks import start_looks_job
from backend.order_areas import start_order_areas
from backend.order_reminders import start_order_reminders
from backend.photo_store import start_photo_jobs
from backend.push import start_low_stock_alerts

JOBS = (
    start_low_stock_alerts,
    start_looks_job,
    start_order_reminders,
    start_courier_emails,
    start_order_areas,
    start_photo_jobs,
)


def run_in_api() -> bool:
    """Whether the API runs the jobs itself: yes, unless BACKGROUND_JOBS=worker."""
    return os.getenv("BACKGROUND_JOBS", "").strip().lower() != "worker"


def start_all() -> list[threading.Event]:
    """Start every job; returns what stops them (stop_all)."""
    return [start() for start in JOBS]


def stop_all(stops: list[threading.Event]) -> None:
    for stop in reversed(stops):
        stop.set()
