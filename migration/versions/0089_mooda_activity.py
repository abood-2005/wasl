"""Activity log entries about all of Mooda: wasl_admin_activity.store_id may be empty.

Admin changes that belong to no one store (point values, Home banners, categories, events,
Mooda coupons, the flash sale switch, announcements, blocking or deleting app customers,
admin passwords and two-step sign-in, a store deleted forever) left no activity log entry,
because every entry had to name a store. They are now saved with no store_id and the store
name "Mooda (all stores)" (backend/admin_activity.py record_mooda_activity). The admin site
shows them with the rest and can filter by them; a seller's activity page asks for its own
store_id, so sellers never see them.

Only the NOT NULL rule changes: no data moves, and the table is never rewritten.

Revision ID: 0089_mooda_activity
Revises: 0088_gold_delivery_reopen
Created: 2026-12-16
"""

from alembic import op

revision = "0089_mooda_activity"
down_revision = "0088_gold_delivery_reopen"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE wasl_admin_activity ALTER COLUMN store_id DROP NOT NULL")


def downgrade() -> None:
    # Mooda-wide entries can't keep an empty store: they go.
    op.execute("DELETE FROM wasl_admin_activity WHERE store_id IS NULL")
    op.execute("ALTER TABLE wasl_admin_activity ALTER COLUMN store_id SET NOT NULL")
