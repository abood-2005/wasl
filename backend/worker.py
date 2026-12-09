"""The worker service: runs Mooda's background jobs (backend/background_jobs.py) and answers
no requests. Start command: `python -m backend.worker`.

It is its own Railway service (wasl_worker), built from the same code as the API. The API
service runs the migrations (its pre-deploy command); the worker never does. After a push
both deploy at about the same time, so the worker first waits until the database has this
code's migrations, then starts the jobs. On Railway's stop signal (a new deploy, a restart)
it stops them and closes its database connections.
"""

import signal
import threading
from pathlib import Path

from backend.background_jobs import start_all, stop_all
from backend.database import close_pool, open_database, open_pool
from backend.observability import configure_logging, log_event, logger

ROOT = Path(__file__).resolve().parents[1]
CHECK_SECONDS = 10
# While waiting for the migrations, a line in the logs this often.
WAITING_NOTE_SECONDS = 600


def code_revision() -> str:
    """The newest migration in this code (migration/versions)."""
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    heads = ScriptDirectory.from_config(Config(str(ROOT / "alembic.ini"))).get_heads()
    if len(heads) != 1:
        raise RuntimeError(f"Expected one newest migration, found {len(heads)}")
    return heads[0]


def database_revision() -> str | None:
    """The migration the database is at, or None when it can't be read yet."""
    try:
        with open_database() as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT version_num FROM alembic_version")
                row = cursor.fetchone()
                return row[0] if row else None
    except Exception as error:
        logger.warning("Database not ready: %s", type(error).__name__)
        return None


def wait_for_migrations(stop: threading.Event) -> bool:
    """Waits until the database is at this code's migration; False if stopped first."""
    wanted = code_revision()
    waited = 0
    while not stop.is_set():
        found = database_revision()
        if found == wanted:
            return True
        if waited % WAITING_NOTE_SECONDS == 0:
            logger.info(
                "Worker waiting for the migrations",
                extra={"fields": {"event": "worker_waiting", "wanted": wanted, "found": found}},
            )
        stop.wait(CHECK_SECONDS)
        waited += CHECK_SECONDS
    return False


def run(stop: threading.Event) -> None:
    open_pool()
    try:
        if not wait_for_migrations(stop):
            return
        stops = start_all()
        log_event("worker_started", "Worker started its background jobs", jobs=len(stops))
        stop.wait()
        stop_all(stops)
        log_event("worker_stopped", "Worker stopped its background jobs")
    finally:
        close_pool()


def main() -> None:
    configure_logging()
    stop = threading.Event()

    def on_signal(number, _frame) -> None:
        logger.info("Worker stopping (signal %s)", number)
        stop.set()

    signal.signal(signal.SIGTERM, on_signal)
    signal.signal(signal.SIGINT, on_signal)
    run(stop)


if __name__ == "__main__":
    main()
