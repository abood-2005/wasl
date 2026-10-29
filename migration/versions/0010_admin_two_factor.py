"""Two-step sign-in for platform admins (a code from an authenticator app).

totp_secret: the key shared with the admin's authenticator app; NULL means
two-step sign-in is off. totp_pending_secret: a key shown during setup, kept
until the admin confirms it with a code. totp_last_step: the time step of the
last code accepted, so the same code cannot be used twice.

Revision ID: 0010_admin_two_factor
Revises: 0009_unique_store_names
Created: 2026-10-29
"""

from alembic import op

revision = "0010_admin_two_factor"
down_revision = "0009_unique_store_names"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE wasl_platform_admins
            ADD COLUMN totp_secret text,
            ADD COLUMN totp_pending_secret text,
            ADD COLUMN totp_last_step bigint,
            ADD COLUMN totp_enabled_at timestamptz
    """)


def downgrade() -> None:
    op.execute("""
        ALTER TABLE wasl_platform_admins
            DROP COLUMN IF EXISTS totp_secret,
            DROP COLUMN IF EXISTS totp_pending_secret,
            DROP COLUMN IF EXISTS totp_last_step,
            DROP COLUMN IF EXISTS totp_enabled_at
    """)
