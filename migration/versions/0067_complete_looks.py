"""The product page's "Complete the look" (backend/complete_look.py): the AI's answer for
each product, kept so visitors don't each ask again. `fingerprint` says what it was asked;
a different one means the store's products changed and the look is worked out again.

Revision ID: 0067_complete_looks
Revises: 0066_product_videos
Created: 2026-12-14
"""

from alembic import op

revision = "0067_complete_looks"
down_revision = "0066_product_videos"
branch_labels = None
depends_on = None

# The same rule as migration 0033: no store set for this request, or the row is its store.
RULE = (
    "(coalesce(current_setting('mooda.store_id', true), '') = ''"
    " OR store_id = current_setting('mooda.store_id', true))"
)


def upgrade() -> None:
    op.execute("""
        CREATE TABLE wasl_complete_looks (
            store_id text NOT NULL,
            product_id text NOT NULL,
            fingerprint text NOT NULL,
            product_ids text[] NOT NULL DEFAULT '{}',
            failed boolean NOT NULL DEFAULT false,
            made_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (store_id, product_id),
            FOREIGN KEY (store_id, product_id)
                REFERENCES wasl_products (store_id, id) ON DELETE CASCADE,
            CHECK (cardinality(product_ids) <= 4)
        )
    """)
    op.execute("ALTER TABLE wasl_complete_looks ENABLE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY store_rows ON wasl_complete_looks USING {RULE} WITH CHECK {RULE}")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS wasl_complete_looks")
