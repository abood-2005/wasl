"""Flash sales: a seller's discount on one product for a set time, optionally for a set
number of pieces (backend/flash_sales.py, backend/store_flash_sales.py).

wasl_flash_sales: one row per sale. 'scheduled' until its start, 'running' while the
product's price is the flash price, then 'ended' (or 'cancelled' before it ran). A product
has at most one scheduled or running sale. original_price/original_was: the product's price
and price before the sale when it started, put back when it ends. sold: pieces ordered in
the app at the flash price. Sellers see only their own store's rows (Row-Level Security, as
in migration 0033).

wasl_app_switches: on/off settings for the whole app that the admin site changes. The first
one, flash_sales_home, shows or hides Home's "Flash sale" row (backend/admin_flash_sales.py).

Revision ID: 0070_flash_sales
Revises: 0069_cart_reminders
Created: 2026-12-14
"""

from alembic import op

revision = "0070_flash_sales"
down_revision = "0069_cart_reminders"
branch_labels = None
depends_on = None

# The same rule as migration 0033: no store set for this request, or the row is its store.
RULE = (
    "(coalesce(current_setting('mooda.store_id', true), '') = ''"
    " OR store_id = current_setting('mooda.store_id', true))"
)


def upgrade() -> None:
    op.execute("""
        CREATE TABLE wasl_flash_sales (
            id text PRIMARY KEY,
            store_id text NOT NULL,
            product_id text NOT NULL,
            percent integer NOT NULL CHECK (percent BETWEEN 5 AND 90),
            starts_at timestamptz NOT NULL,
            ends_at timestamptz NOT NULL,
            quantity_limit integer CHECK (quantity_limit > 0),
            sold integer NOT NULL DEFAULT 0 CHECK (sold >= 0),
            state text NOT NULL DEFAULT 'scheduled'
                CHECK (state IN ('scheduled', 'running', 'ended', 'cancelled')),
            original_price bigint,
            original_was bigint,
            flash_price bigint,
            created_at timestamptz NOT NULL DEFAULT now(),
            started_at timestamptz,
            ended_at timestamptz,
            end_reason text,
            CHECK (ends_at > starts_at),
            FOREIGN KEY (store_id, product_id)
                REFERENCES wasl_products (store_id, id) ON DELETE CASCADE
        )
    """)
    op.execute("""
        CREATE UNIQUE INDEX wasl_flash_sales_one_per_product ON wasl_flash_sales (store_id, product_id)
            WHERE state IN ('scheduled', 'running')
    """)
    op.execute(
        "CREATE INDEX wasl_flash_sales_due_idx ON wasl_flash_sales (state, starts_at, ends_at)"
        " WHERE state IN ('scheduled', 'running')"
    )
    op.execute("CREATE INDEX wasl_flash_sales_store_idx ON wasl_flash_sales (store_id, created_at)")
    op.execute("ALTER TABLE wasl_flash_sales ENABLE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY store_rows ON wasl_flash_sales USING {RULE} WITH CHECK {RULE}")

    op.execute("""
        CREATE TABLE wasl_app_switches (
            name text PRIMARY KEY,
            is_on boolean NOT NULL,
            changed_at timestamptz NOT NULL DEFAULT now(),
            changed_by text
        )
    """)
    op.execute("INSERT INTO wasl_app_switches (name, is_on) VALUES ('flash_sales_home', true)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS wasl_app_switches")
    op.execute("DROP TABLE IF EXISTS wasl_flash_sales")
