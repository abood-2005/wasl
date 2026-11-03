"""Coupons: a code the customer types at checkout for money off the products.

A store's coupon works only in that store, and the store pays all of its discount. A
Mooda coupon (store_id empty) works in every store; Wasl chooses who pays its discount:
the store (100), Mooda (0) or half each (50), in store_share_percent.

An order with a coupon keeps it in wasl_orders.coupon_id and in its data (code, discount,
the store's and Mooda's part). Its productValueIqd is the price after the discount: what
the courier collects for the products, so receipts and settlements still match it.
A coupon's uses are its orders that weren't cancelled, so a cancelled order gives its
use back.

Revision ID: 0018_coupons
Revises: 0017_permanent_delete
Created: 2026-11-03
"""

from alembic import op

revision = "0018_coupons"
down_revision = "0017_permanent_delete"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE wasl_coupons (
            id text PRIMARY KEY,
            -- Empty: a Mooda coupon, for every store.
            store_id text REFERENCES wasl_stores (id) ON DELETE CASCADE,
            -- Capital letters, digits, - and _, such as "SUMMER10".
            code text NOT NULL CHECK (code ~ '^[A-Z0-9_-]{3,30}$'),
            kind text NOT NULL CHECK (kind IN ('percent', 'amount')),
            -- percent: 1 to 100. amount: IQD off.
            value bigint NOT NULL CHECK (
                value > 0 AND (kind = 'amount' OR value <= 100)
            ),
            -- At most this much off, for percent coupons; empty: no limit.
            max_discount_iqd bigint CHECK (max_discount_iqd > 0),
            -- The products' total (before the discount) must be at least this.
            min_order_iqd bigint NOT NULL DEFAULT 0 CHECK (min_order_iqd >= 0),
            starts_at timestamptz,
            ends_at timestamptz,
            -- Empty: no limit.
            max_uses integer CHECK (max_uses > 0),
            max_uses_per_customer integer CHECK (max_uses_per_customer > 0),
            -- How much of the discount the store pays: 100, 50 or 0 (Mooda pays the rest).
            store_share_percent integer NOT NULL DEFAULT 100
                CHECK (store_share_percent IN (0, 50, 100)),
            paused boolean NOT NULL DEFAULT false,
            created_at timestamptz NOT NULL DEFAULT now(),
            created_by text NOT NULL,
            deleted_at timestamptz,
            CHECK (store_id IS NULL OR store_share_percent = 100),
            CHECK (starts_at IS NULL OR ends_at IS NULL OR starts_at < ends_at)
        )
    """)
    # One code per store, and one per Mooda; a store's own code wins in that store.
    op.execute("""
        CREATE UNIQUE INDEX wasl_coupons_code_key
            ON wasl_coupons (coalesce(store_id, ''), code) WHERE deleted_at IS NULL
    """)
    op.execute("CREATE INDEX wasl_coupons_store_idx ON wasl_coupons (store_id)")

    # No foreign key: an order keeps its coupon's details after the coupon is deleted.
    op.execute("ALTER TABLE wasl_orders ADD COLUMN coupon_id text")
    op.execute("""
        CREATE INDEX wasl_orders_coupon_idx
            ON wasl_orders (coupon_id) WHERE coupon_id IS NOT NULL
    """)


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS wasl_orders_coupon_idx")
    op.execute("ALTER TABLE wasl_orders DROP COLUMN IF EXISTS coupon_id")
    op.execute("DROP TABLE IF EXISTS wasl_coupons")
