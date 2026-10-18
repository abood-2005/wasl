"""PostgreSQL connection shared by Wasl backend endpoints."""

import os

import psycopg


def open_database() -> psycopg.Connection:
    """Open a connection using the server-side DATABASE_URL secret."""
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise RuntimeError("DATABASE_URL is not configured")
    return psycopg.connect(database_url, connect_timeout=5)


def database_is_available() -> bool:
    """Return whether PostgreSQL can answer a read-only test query."""

    try:
        with open_database() as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
                return cursor.fetchone() == (1,)
    except (psycopg.Error, RuntimeError):
        return False
