"""Where customers come from (backend/admin_signups.py): what the app knew had brought a new
customer when they signed up. wasl_customers.signup_source is 'store_link' (with
signup_store_id) or 'announcement' (with signup_announcement_id); null when nothing was
known, and for customers from before this. Invites need no column: they are the customers
whose order used a friend's invite code.

Revision ID: 0081_signup_sources
Revises: 0080_store_links
Created: 2026-12-15
"""

from alembic import op

revision = "0081_signup_sources"
down_revision = "0080_store_links"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE wasl_customers
            ADD COLUMN signup_source text
                CONSTRAINT wasl_customers_signup_source_check
                CHECK (signup_source IN ('store_link', 'announcement')),
            ADD COLUMN signup_store_id text,
            ADD COLUMN signup_announcement_id bigint
        """
    )


def downgrade() -> None:
    op.execute(
        """
        ALTER TABLE wasl_customers
            DROP COLUMN IF EXISTS signup_announcement_id,
            DROP COLUMN IF EXISTS signup_store_id,
            DROP COLUMN IF EXISTS signup_source
        """
    )
