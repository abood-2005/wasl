"""An automatic block (6 wrong passwords) now ends by itself after an hour: when it started.

wasl_store_accounts.blocked_at is set when an account is blocked for wrong passwords
(backend/login_limits.py). Accounts blocked that way before this migration count from now.

Revision ID: 0035_block_ends
Revises: 0034_security_fixes
Created: 2026-11-15
"""

from alembic import op

revision = "0035_block_ends"
down_revision = "0034_security_fixes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE wasl_store_accounts ADD COLUMN blocked_at timestamptz")
    op.execute(
        "UPDATE wasl_store_accounts SET blocked_at = now()"
        " WHERE blocked AND blocked_reason = 'failed_sign_ins'"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE wasl_store_accounts DROP COLUMN IF EXISTS blocked_at")
