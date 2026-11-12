"""The API's own limited database role, mooda_api.

The API used to sign in to Postgres as "postgres", the server's superuser: a bug in the API
could then drop tables, read other databases or change server settings. mooda_api can only
read and write rows (SELECT, INSERT, UPDATE, DELETE) in this database's tables; it can't
create, change or drop tables, make databases or roles, or change alembic_version.
Tables made by later migrations get the same rights automatically (ALTER DEFAULT PRIVILEGES).

The role is made without a password, so it can't sign in yet. migration/env.py gives it the
password in API_DB_PASSWORD on each deploy; the API's DATABASE_URL then signs in as mooda_api,
and migrations use MIGRATION_DATABASE_URL (the main account). See backup/README.md.

Revision ID: 0032_api_role
Revises: 0031_product_colors
Created: 2026-11-12
"""

from alembic import op

revision = "0032_api_role"
down_revision = "0031_product_colors"
branch_labels = None
depends_on = None

# The same as backup/api_grants.sql, which restore.sh runs on a restored database.
GRANTS = """
DO $$
BEGIN
  IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'mooda_api') THEN
    EXECUTE 'GRANT CONNECT ON DATABASE ' || quote_ident(current_database()) || ' TO mooda_api';
    GRANT USAGE ON SCHEMA public TO mooda_api;
    GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO mooda_api;
    GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO mooda_api;
    IF to_regclass('public.alembic_version') IS NOT NULL THEN
      REVOKE INSERT, UPDATE, DELETE ON alembic_version FROM mooda_api;
    END IF;
    ALTER DEFAULT PRIVILEGES IN SCHEMA public
      GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO mooda_api;
    ALTER DEFAULT PRIVILEGES IN SCHEMA public
      GRANT USAGE, SELECT ON SEQUENCES TO mooda_api;
  END IF;
END
$$;
"""


def upgrade() -> None:
    # Roles belong to the whole server, so another database there may have made it already.
    op.execute("""
        DO $$
        BEGIN
          IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'mooda_api') THEN
            CREATE ROLE mooda_api NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION
              NOBYPASSRLS;
          END IF;
        END
        $$
    """)
    op.execute(GRANTS)


def downgrade() -> None:
    # Takes the rights away in this database; the role itself stays (it belongs to the server).
    op.execute("""
        DO $$
        BEGIN
          IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'mooda_api') THEN
            ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON TABLES FROM mooda_api;
            ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON SEQUENCES FROM mooda_api;
            REVOKE ALL ON ALL TABLES IN SCHEMA public FROM mooda_api;
            REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM mooda_api;
            REVOKE USAGE ON SCHEMA public FROM mooda_api;
            EXECUTE 'REVOKE CONNECT ON DATABASE ' || quote_ident(current_database())
              || ' FROM mooda_api';
          END IF;
        END
        $$
    """)
