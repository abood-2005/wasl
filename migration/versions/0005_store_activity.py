"""Store actions in the activity log (step 7).

The activity log held only platform admin actions. Store users' actions
(products, orders, receipts, settings) go there too now, marked as such:
actor_type says who did it ("admin" or "store") and actor_role holds a store
user's role. Existing entries made by someone who is not a platform admin
(temporary passwords issued by store Owners and Admins) are marked "store".

Revision ID: 0005_store_activity
Revises: 0004_data_rules
Created: 2026-10-27
"""

from alembic import op

revision = "0005_store_activity"
down_revision = "0004_data_rules"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE wasl_admin_activity
            ADD COLUMN actor_type text NOT NULL DEFAULT 'admin'
                CHECK (actor_type IN ('admin', 'store')),
            ADD COLUMN actor_role text
    """)
    op.execute("""
        UPDATE wasl_admin_activity AS a
        SET actor_type = 'store',
            actor_role = (SELECT s.role FROM wasl_store_accounts AS s
                          WHERE s.store_id = a.store_id AND s.email = a.actor_email)
        WHERE NOT EXISTS (SELECT 1 FROM wasl_platform_admins AS p WHERE p.email = a.actor_email)
    """)


def downgrade() -> None:
    op.execute("""
        ALTER TABLE wasl_admin_activity
            DROP COLUMN IF EXISTS actor_role,
            DROP COLUMN IF EXISTS actor_type
    """)
