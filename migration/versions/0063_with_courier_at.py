"""When an order went With courier (backend/courier_orders_email.py).

The store's daily "orders with the courier" email lists only orders that have been With
courier for COURIER_DAYS days (2) or more: one handed over today is with the courier as it
should be. The status update sets with_courier_at when an order becomes With courier and
clears it when the order leaves that status, like delivered_at (0025).

Orders already With courier take the time of their last "→ With courier" entry in the
activity log, or the time they were placed if that entry is gone.

Revision ID: 0063_with_courier_at
Revises: 0062_unused_photos
Created: 2026-12-09
"""

from alembic import op

revision = "0063_with_courier_at"
down_revision = "0062_unused_photos"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE wasl_orders ADD COLUMN IF NOT EXISTS with_courier_at timestamptz")
    op.execute("""
        UPDATE wasl_orders AS o
        SET with_courier_at = coalesce(
            (
                SELECT max(a.at)
                FROM wasl_admin_activity AS a
                WHERE a.store_id = o.store_id
                  AND starts_with(a.details, o.reference || ': ')
                  AND strpos(a.details, ' → With courier') > 0
            ),
            o.created_at,
            now()
        )
        WHERE o.status = 'With courier' AND o.with_courier_at IS NULL
    """)


def downgrade() -> None:
    op.execute("ALTER TABLE wasl_orders DROP COLUMN IF EXISTS with_courier_at")
