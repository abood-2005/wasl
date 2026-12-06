"""Blocking an app customer from the admin site (backend/admin_customers.py).

A blocked customer can't sign in or ask for a sign-in code, and their phones are signed out.
blocked_reason: why, as the admin typed it; blocked_by: the admin's email.

Revision ID: 0040_customer_blocks
Revises: 0039_courier_email
Created: 2026-12-06
"""

from alembic import op

revision = "0040_customer_blocks"
down_revision = "0039_courier_email"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE wasl_customers
            ADD COLUMN blocked_at timestamptz,
            ADD COLUMN blocked_reason text,
            ADD COLUMN blocked_by text
    """)


def downgrade() -> None:
    op.execute("""
        ALTER TABLE wasl_customers
            DROP COLUMN IF EXISTS blocked_at,
            DROP COLUMN IF EXISTS blocked_reason,
            DROP COLUMN IF EXISTS blocked_by
    """)
