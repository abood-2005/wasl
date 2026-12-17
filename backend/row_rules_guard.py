"""At startup: the API's database account must not be able to skip the row rules.

The row rules (Row-Level Security, migration 0033) hide every other store's rows from a
seller's request. Postgres doesn't apply them to a superuser, to an account with BYPASSRLS, or
to a table's owner (or an account with the owner's rights). If DATABASE_URL ever signed in as
such an account (postgres, by mistake), every row rule would be off without any error. On
Railway the API then refuses to start, and Railway keeps the last working deployment running;
on this computer it only warns, since a local database often has only postgres.
"""

import logging
import os

import psycopg
from psycopg_pool import PoolTimeout

from backend.database import open_database

logger = logging.getLogger(__name__)

# The account's own rights, and how many tables with row rules it owns (or has the owner's
# rights on) without FORCE ROW LEVEL SECURITY, which is where Postgres skips the rules.
CHECK_SQL = """
    SELECT r.rolsuper, r.rolbypassrls,
           (SELECT count(*)
              FROM pg_class c
              JOIN pg_namespace n ON n.oid = c.relnamespace
             WHERE n.nspname = 'public'
               AND c.relrowsecurity
               AND NOT c.relforcerowsecurity
               AND pg_has_role(current_user, c.relowner, 'USAGE'))
      FROM pg_roles r
     WHERE r.rolname = current_user
"""


def problems(row) -> list[str]:
    """Why this account would skip the row rules (none: it can't)."""
    if row is None:
        return ["its rights could not be read"]
    superuser, bypass_rls, owned_tables = row
    found = []
    if superuser:
        found.append("it is a superuser")
    if bypass_rls:
        found.append("it has BYPASSRLS")
    if owned_tables:
        found.append(f"it owns {owned_tables} tables with row rules")
    return found


def strict() -> bool:
    """On Railway (test and production) the API must not start with such an account."""
    return bool(os.getenv("RAILWAY_ENVIRONMENT_NAME", "").strip())


def check_row_rules() -> None:
    """Refuses to go on (on Railway) when the database account can skip the row rules."""
    try:
        with open_database() as connection:
            row = connection.execute(CHECK_SQL).fetchone()
    except (psycopg.OperationalError, PoolTimeout):
        # The database isn't reachable yet: start as before rather than not at all; the
        # next deploy or restart checks again.
        logger.warning("Row rules check skipped: the database could not be reached")
        return
    found = problems(row)
    if not found:
        logger.info("Row rules check passed: the database account can't skip them")
        return
    message = "The database account can skip the row rules: " + "; ".join(found)
    if strict():
        logger.critical("Not started: %s. DATABASE_URL must sign in as mooda_api.", message)
        raise RuntimeError(message)
    logger.warning("%s (allowed on this computer only)", message)
