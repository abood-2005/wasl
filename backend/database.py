"""PostgreSQL connections shared by Wasl backend endpoints.

Connections come from one pool that is opened when the app starts, so a
request reuses an open connection instead of connecting to Postgres again.
"""

import os
import threading

import psycopg
from psycopg_pool import ConnectionPool, PoolTimeout

_pool: ConnectionPool | None = None
_pool_lock = threading.Lock()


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


def open_database():
    """Borrow a pooled connection for a `with` block.

    Same behaviour as before: the transaction commits when the block ends
    normally and rolls back if it raises; the connection then goes back to
    the pool instead of being closed.
    """
    return open_pool().connection()


def database_is_available() -> bool:
    """Return whether PostgreSQL can answer a read-only test query."""

    try:
        with open_database() as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
                return cursor.fetchone() == (1,)
    except (psycopg.Error, PoolTimeout, RuntimeError):
        return False
