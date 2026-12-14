"""Discount notifications on the day a discount starts, not only when it is saved, and one a
day of each kind per store.

wasl_coupons.notify_saved: the store ticked "Tell customers who saved my store";
announced_at: when backend/push.py announce_coupons sent it (once it worked: not paused,
its first day come). Bundle deals keep "announcedOn" in each deal (wasl_stores.bundle_deals).

wasl_push_store_notices: flash_sent_at, bundle_sent_at and coupon_sent_at, when the store last
sent each kind (backend/push.py OFFER_COLUMNS), in place of 0073's one offer_sent_at.

Revision ID: 0074_announce_later
Revises: 0073_offer_notices
Created: 2026-12-14
"""

from alembic import op

revision = "0074_announce_later"
down_revision = "0073_offer_notices"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE wasl_coupons
            ADD COLUMN notify_saved boolean NOT NULL DEFAULT false,
            ADD COLUMN announced_at timestamptz
        """
    )
    op.execute(
        """
        ALTER TABLE wasl_push_store_notices
            ADD COLUMN flash_sent_at timestamptz,
            ADD COLUMN bundle_sent_at timestamptz,
            ADD COLUMN coupon_sent_at timestamptz
        """
    )
    op.execute("ALTER TABLE wasl_push_store_notices DROP COLUMN offer_sent_at")
    # The coupons still waiting for their announcement: few, read once a minute.
    op.execute(
        """
        CREATE INDEX wasl_coupons_to_announce ON wasl_coupons (starts_at)
        WHERE notify_saved AND announced_at IS NULL AND deleted_at IS NULL
        """
    )


def downgrade() -> None:
    op.execute(
        "ALTER TABLE wasl_push_store_notices ADD COLUMN IF NOT EXISTS offer_sent_at timestamptz"
    )
    for column in ("flash_sent_at", "bundle_sent_at", "coupon_sent_at"):
        op.execute(f"ALTER TABLE wasl_push_store_notices DROP COLUMN IF EXISTS {column}")
    op.execute("DROP INDEX IF EXISTS wasl_coupons_to_announce")
    op.execute("ALTER TABLE wasl_coupons DROP COLUMN IF EXISTS announced_at")
    op.execute("ALTER TABLE wasl_coupons DROP COLUMN IF EXISTS notify_saved")
