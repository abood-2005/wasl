"""Baseline: the schema as it was before Alembic (formerly migration/schema.sql).

Every statement uses IF NOT EXISTS, so on a database that already has these
tables (production, test) this changes nothing and only records the version;
on an empty database it creates everything.

Revision ID: 0001_baseline
Revises:
Created: 2026-10-26
"""

from alembic import op

revision = "0001_baseline"
down_revision = None
branch_labels = None
depends_on = None

STATEMENTS = [
    """
    CREATE TABLE IF NOT EXISTS wasl_browser_imports (
        backup_sha256 text PRIMARY KEY,
        source_origin text NOT NULL,
        exported_at timestamptz NOT NULL,
        imported_at timestamptz NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS wasl_stores (
        id text PRIMARY KEY,
        name text NOT NULL,
        owner_name text NOT NULL,
        created_at text NOT NULL,
        subscription jsonb NOT NULL,
        seller_profile jsonb,
        deleted_at timestamptz
    )
    """,
    """
    ALTER TABLE wasl_stores
        ADD COLUMN IF NOT EXISTS photo_bytes bytea,
        ADD COLUMN IF NOT EXISTS photo_content_type text
    """,
    """
    CREATE TABLE IF NOT EXISTS wasl_store_accounts (
        store_id text NOT NULL REFERENCES wasl_stores(id),
        email text NOT NULL,
        name text NOT NULL,
        role text NOT NULL CHECK (role IN ('Owner', 'Admin', 'Seller', 'Accountant')),
        blocked boolean NOT NULL DEFAULT false,
        created_at text,
        password_reset_required boolean NOT NULL DEFAULT true,
        source text[] NOT NULL,
        deleted_at timestamptz,
        PRIMARY KEY (store_id, email)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS wasl_products (
        store_id text NOT NULL REFERENCES wasl_stores(id),
        id text NOT NULL,
        data jsonb NOT NULL,
        deleted_at timestamptz,
        PRIMARY KEY (store_id, id)
    )
    """,
    """
    ALTER TABLE wasl_products
        ADD COLUMN IF NOT EXISTS photo_bytes bytea,
        ADD COLUMN IF NOT EXISTS photo_content_type text
    """,
    """
    CREATE TABLE IF NOT EXISTS wasl_orders (
        store_id text NOT NULL REFERENCES wasl_stores(id),
        reference text NOT NULL,
        data jsonb NOT NULL,
        deleted_at timestamptz,
        PRIMARY KEY (store_id, reference)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS wasl_receipts (
        store_id text NOT NULL REFERENCES wasl_stores(id),
        reference text NOT NULL,
        order_reference text NOT NULL,
        data jsonb NOT NULL,
        deleted_at timestamptz,
        PRIMARY KEY (store_id, reference),
        FOREIGN KEY (store_id, order_reference)
            REFERENCES wasl_orders(store_id, reference)
    )
    """,
    """
    ALTER TABLE wasl_store_accounts
        ADD COLUMN IF NOT EXISTS password_hash text
    """,
    """
    ALTER TABLE wasl_store_accounts
        ADD COLUMN IF NOT EXISTS temporary_password_expires_at timestamptz
    """,
    """
    CREATE TABLE IF NOT EXISTS wasl_platform_admins (
        email text PRIMARY KEY,
        password_hash text NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS wasl_sessions (
        token_hash text PRIMARY KEY,
        subject_type text NOT NULL CHECK (subject_type IN ('admin', 'store')),
        store_id text,
        email text NOT NULL,
        expires_at timestamptz NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now(),
        CHECK (
            (subject_type = 'admin' AND store_id IS NULL)
            OR (subject_type = 'store' AND store_id IS NOT NULL)
        )
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS wasl_admin_activity (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        store_id text NOT NULL REFERENCES wasl_stores(id),
        store_name text NOT NULL,
        actor_email text NOT NULL,
        action text NOT NULL,
        details text NOT NULL,
        at timestamptz NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS wasl_admin_activity_store_at_idx
        ON wasl_admin_activity (store_id, at DESC)
    """,
]


def upgrade() -> None:
    for statement in STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    raise NotImplementedError("The baseline cannot be undone: it would drop every Wasl table.")
