"""PostgreSQL connections shared by Wasl backend endpoints.

Connections come from one pool that is opened when the app starts, so a
request reuses an open connection instead of connecting to Postgres again.
"""

import os
import threading
from contextlib import contextmanager
from contextvars import ContextVar

import psycopg
from psycopg_pool import ConnectionPool, PoolTimeout

_pool: ConnectionPool | None = None
_pool_lock = threading.Lock()

# The store a seller's request is for. Every connection the request borrows tells Postgres
# (mooda.store_id), and its Row-Level Security (migration 0033_store_row_security) then
# hides every other store's rows, even from a query that forgot its store_id check.
# Customer, admin and background work set no store and see every store, as before.
# A dict, so that require_store (run in a worker thread with a copy of the request's
# context) can fill it in for the rest of the request.
_store_scope: ContextVar[dict | None] = ContextVar("store_scope", default=None)


def start_store_scope():
    """Called once per request (backend/observability.py), before anything else."""
    return _store_scope.set({})


def end_store_scope(token) -> None:
    _store_scope.reset(token)


def limit_to_store(store_id: str) -> None:
    """From here on, this request's connections see only this store's rows."""
    scope = _store_scope.get()
    if scope is not None:
        scope["store_id"] = store_id


def scoped_store() -> str:
    """The store this request is limited to, or "" for none."""
    scope = _store_scope.get()
    return scope.get("store_id", "") if scope else ""


def _database_url() -> str:
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise RuntimeError("DATABASE_URL is not configured")
    return database_url


def _statement_timeout_ms() -> int:
    """The longest one SQL statement may run, in milliseconds (0 = no limit). A runaway
    query is stopped by Postgres instead of holding a pooled connection for minutes."""
    value = os.getenv("DATABASE_STATEMENT_TIMEOUT_MS", "").strip() or "10000"
    if not value.isdigit():
        raise RuntimeError("DATABASE_STATEMENT_TIMEOUT_MS must be a whole number of ms")
    return int(value)


def open_pool() -> ConnectionPool:
    """Open the shared pool (called once at startup; safe to call again)."""
    global _pool
    with _pool_lock:
        if _pool is None:
            pool = ConnectionPool(
                _database_url(),
                min_size=int(os.getenv("DATABASE_POOL_MIN", "2")),
                max_size=int(os.getenv("DATABASE_POOL_MAX", "10")),
                # Wait this long for a free connection before failing the request.
                timeout=10,
                # Drop connections Railway's proxy may have closed while idle.
                max_idle=300,
                check=ConnectionPool.check_connection,
                kwargs={
                    "connect_timeout": 5,
                    "options": f"-c statement_timeout={_statement_timeout_ms()}",
                },
                open=False,
            )
            pool.open(wait=False)
            _pool = pool
        return _pool


def close_pool() -> None:
    global _pool
    with _pool_lock:
        if _pool is not None:
            _pool.close()
            _pool = None


@contextmanager
def open_database():
    """Borrow a pooled connection for a `with` block.

    Same behaviour as before: the transaction commits when the block ends
    normally and rolls back if it raises; the connection then goes back to
    the pool instead of being closed. It first tells Postgres which store this
    request is limited to ("" for none), for Row-Level Security.
    """
    with open_pool().connection() as connection:
        # Outside a transaction and for the whole session, so a commit or rollback inside
        # the block can't undo it; the next borrower sets its own.
        connection.autocommit = True
        try:
            connection.execute("SELECT set_config('mooda.store_id', %s, false)", (scoped_store(),))
        finally:
            connection.autocommit = False
        yield connection


@contextmanager
def only_one(name: str):
    """For a background job that the API and the worker may both run (backend/
    background_jobs.py): yields True in the one process that holds the lock `name` for the
    whole block, False in any other (which then skips this run). The lock is held on a
    connection of its own, outside the pool, so the job's own short transactions don't
    hold it; when the block ends, or the process dies, the connection closes and the lock
    goes with it. False too when Postgres can't be reached."""
    try:
        connection = psycopg.connect(_database_url(), autocommit=True, connect_timeout=5)
    except (psycopg.Error, RuntimeError):
        yield False
        return
    try:
        try:
            got = connection.execute(
                "SELECT pg_try_advisory_lock(hashtext(%s))", (name,)
            ).fetchone()[0]
        except psycopg.Error:
            got = False
        yield bool(got)
    finally:
        connection.close()


def database_is_available() -> bool:
    """Return whether PostgreSQL can answer a read-only test query."""

    try:
        with open_database() as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
                return cursor.fetchone() == (1,)
    except (psycopg.Error, PoolTimeout, RuntimeError):
        return False
