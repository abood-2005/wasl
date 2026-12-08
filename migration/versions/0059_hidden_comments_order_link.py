"""Links each hidden rating comment to its order, so deleting the order removes it too.

wasl_hidden_rating_comments (0041) had no link to wasl_orders. Today the only place that
deletes orders for good (backend/admin_cleanup.py, delete_orders) removes their hidden
comments first, so nothing is left behind; with the link (ON DELETE CASCADE) any later way
of deleting orders does it by itself. A hidden comment whose order is already gone (none is
expected) is removed first, or the link couldn't be added. The primary key
(store_id, order_reference) already serves as the link's index.

Revision ID: 0059_hidden_comments_order_link
Revises: 0058_hidden_rating_photos_index
Created: 2026-12-08
"""

from alembic import op

revision = "0059_hidden_comments_order_link"
down_revision = "0058_hidden_rating_photos_index"
branch_labels = None
depends_on = None

LINK = "wasl_hidden_rating_comments_order_fkey"


def upgrade() -> None:
    op.execute("""
        DELETE FROM wasl_hidden_rating_comments AS h
        WHERE NOT EXISTS (
            SELECT 1 FROM wasl_orders AS o
            WHERE o.store_id = h.store_id AND o.reference = h.order_reference
        )
    """)
    op.execute(f"ALTER TABLE wasl_hidden_rating_comments DROP CONSTRAINT IF EXISTS {LINK}")
    op.execute(f"""
        ALTER TABLE wasl_hidden_rating_comments ADD CONSTRAINT {LINK}
        FOREIGN KEY (store_id, order_reference)
        REFERENCES wasl_orders (store_id, reference) ON DELETE CASCADE
    """)


def downgrade() -> None:
    op.execute(f"ALTER TABLE wasl_hidden_rating_comments DROP CONSTRAINT IF EXISTS {LINK}")
