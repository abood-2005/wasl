"""The smart cart reminder (backend/cart_reminders.py): each phone's cart, with when each piece
went in and its price then, and when it was reminded.

A row leaves with its phone (wasl_push_devices) or its product. Rows not in the cart are kept
only once reminded, so a product is reminded once; backend/push.py removes them after 90 days.

Revision ID: 0069_cart_reminders
Revises: 0068_category_size_types
Created: 2026-12-14
"""

from alembic import op

revision = "0069_cart_reminders"
down_revision = "0068_category_size_types"
branch_labels = None
depends_on = None

# The same rule as migration 0033: no store set for this request, or the row is its store.
RULE = (
    "(coalesce(current_setting('mooda.store_id', true), '') = ''"
    " OR store_id = current_setting('mooda.store_id', true))"
)


def upgrade() -> None:
    op.execute("""
        CREATE TABLE wasl_cart_reminders (
            token text NOT NULL REFERENCES wasl_push_devices (token) ON DELETE CASCADE,
            store_id text NOT NULL,
            product_id text NOT NULL,
            size text NOT NULL DEFAULT '',
            color text NOT NULL DEFAULT '',
            price_iqd bigint,
            in_cart boolean NOT NULL DEFAULT true,
            added_at timestamptz NOT NULL DEFAULT now(),
            reminded_at timestamptz,
            PRIMARY KEY (token, product_id, size, color),
            FOREIGN KEY (store_id, product_id)
                REFERENCES wasl_products (store_id, id) ON DELETE CASCADE
        )
    """)
    op.execute(
        "CREATE INDEX wasl_cart_reminders_due_idx ON wasl_cart_reminders (added_at)"
        " WHERE in_cart AND reminded_at IS NULL"
    )
    op.execute(
        "CREATE INDEX wasl_cart_reminders_product_idx ON wasl_cart_reminders (store_id, product_id)"
    )
    op.execute("ALTER TABLE wasl_cart_reminders ENABLE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY store_rows ON wasl_cart_reminders USING {RULE} WITH CHECK {RULE}")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS wasl_cart_reminders")
