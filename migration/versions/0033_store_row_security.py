"""Row-Level Security: a seller's request can only see and change its own store's rows.

Every seller endpoint already filters by store_id. This is a second lock in Postgres itself:
when the API (signed in as mooda_api, migration 0032) has said which store a request is for
(mooda.store_id, set by backend/database.py after require_store), every other store's rows
are hidden from it, and it can't write a row for another store. A query that forgets its
store_id check still sees only its own store.

With no store set (customer, admin and background work) everything stays visible, as
before. The tables' owner, postgres (migrations, backups, restores), is never limited.
A new table with a store_id needs the same policy, in the migration that makes it.

Revision ID: 0033_store_row_security
Revises: 0032_api_role
Created: 2026-11-12
"""

from alembic import op

revision = "0033_store_row_security"
down_revision = "0032_api_role"
branch_labels = None
depends_on = None

# Each table and its store column. Left out on purpose: sessions, sign-ins and admin
# activity (read while signing in, before a store is known, or by the admin only) and
# push devices (a list of stores per device, used for customers).
TABLES = {
    "wasl_stores": "id",
    "wasl_store_accounts": "store_id",
    "wasl_products": "store_id",
    "wasl_product_color_photos": "store_id",
    "wasl_product_looks": "store_id",
    "wasl_product_ratings": "store_id",
    "wasl_store_ratings": "store_id",
    "wasl_orders": "store_id",
    "wasl_order_lines": "store_id",
    "wasl_receipts": "store_id",
    "wasl_coupons": "store_id",
    "wasl_reference_counters": "store_id",
    "wasl_push_low_stock": "store_id",
    "wasl_push_store_notices": "store_id",
}

# Visible: no store set for this request, or the row is the request's store.
RULE = (
    "(coalesce(current_setting('mooda.store_id', true), '') = ''"
    " OR {column} = current_setting('mooda.store_id', true))"
)


def upgrade() -> None:
    for table, column in TABLES.items():
        rule = RULE.format(column=column)
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY store_rows ON {table} USING {rule} WITH CHECK {rule}")


def downgrade() -> None:
    for table in TABLES:
        op.execute(f"DROP POLICY IF EXISTS store_rows ON {table}")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
