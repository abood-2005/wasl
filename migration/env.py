"""Alembic runner for Wasl.

Migrations are plain SQL (op.execute); there are no SQLAlchemy models.
SQLAlchemy is only used here to give Alembic a connection.

Migrations change tables, so they sign in with the server's main account
(MIGRATION_DATABASE_URL); the API itself signs in as the limited role mooda_api
(DATABASE_URL, see backend/api_role.py). Without MIGRATION_DATABASE_URL they use DATABASE_URL.
"""

import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool, text

from backend.api_role import password_sql

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Any fixed number works; it only has to be the same for every run.
# It makes a second, overlapping `alembic upgrade` wait instead of racing.
MIGRATION_LOCK_KEY = 727_500_001


def database_url() -> str:
    url = os.getenv("MIGRATION_DATABASE_URL") or os.getenv("DATABASE_URL")
    if not url:
        raise RuntimeError("MIGRATION_DATABASE_URL or DATABASE_URL is not configured")
    # Tell SQLAlchemy to use psycopg 3, the driver the API already uses.
    for prefix in ("postgresql://", "postgres://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix) :]
    return url


def run_migrations_offline() -> None:
    """`alembic upgrade head --sql`: print the SQL instead of running it."""
    context.configure(url=database_url(), target_metadata=None, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    engine = create_engine(database_url(), poolclass=pool.NullPool)
    with engine.connect() as connection:
        connection.execute(text("SELECT pg_advisory_lock(:key)"), {"key": MIGRATION_LOCK_KEY})
        connection.commit()
        try:
            context.configure(
                connection=connection,
                target_metadata=None,
                transaction_per_migration=True,
            )
            with context.begin_transaction():
                context.run_migrations()
            connection.commit()
            # mooda_api's password from API_DB_PASSWORD, on every deploy (backend/api_role.py).
            set_password = password_sql()
            if set_password:
                try:
                    connection.execute(text(set_password))
                except Exception as error:
                    # The statement holds the password, and the database error repeats
                    # the statement: only the kind of error goes to the deploy log.
                    connection.rollback()
                    raise RuntimeError(
                        f"Setting mooda_api's password failed ({type(error).__name__})"
                    ) from None
                connection.commit()
        finally:
            connection.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": MIGRATION_LOCK_KEY})
            connection.commit()
    engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
