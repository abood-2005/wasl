"""Two-step sign-in for store accounts, and a store rule that requires it.

The totp_* columns on wasl_store_accounts work like the admin ones (0010).
wasl_stores.two_factor_required: the Owner or Admin can require every account
of the store to use two-step sign-in.

Revision ID: 0011_store_two_factor
Revises: 0010_admin_two_factor
Created: 2026-10-29
"""

from alembic import op

revision = "0011_store_two_factor"
down_revision = "0010_admin_two_factor"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE wasl_store_accounts
            ADD COLUMN totp_secret text,
            ADD COLUMN totp_pending_secret text,
            ADD COLUMN totp_last_step bigint,
            ADD COLUMN totp_enabled_at timestamptz
    """)
    op.execute("""
        ALTER TABLE wasl_stores
            ADD COLUMN two_factor_required boolean NOT NULL DEFAULT false
    """)


def downgrade() -> None:
    op.execute("ALTER TABLE wasl_stores DROP COLUMN IF EXISTS two_factor_required")
    op.execute("""
        ALTER TABLE wasl_store_accounts
            DROP COLUMN IF EXISTS totp_secret,
            DROP COLUMN IF EXISTS totp_pending_secret,
            DROP COLUMN IF EXISTS totp_last_step,
            DROP COLUMN IF EXISTS totp_enabled_at
    """)
