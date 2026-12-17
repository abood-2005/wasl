"""Phone numbers that got a first-order code, kept after their account is deleted.

wasl_first_order_phones: one row per phone number whose account got a first-order code and was
then deleted (backend/customer_auth.py delete_customer). phone_key is a fingerprint of the
number (backend/secret_box.py phone_fingerprint), not the number. A new account with that
number gets no second code (backend/first_order_nudge.py).

The API account can read and write it like every table (ALTER DEFAULT PRIVILEGES in 0032).

Revision ID: 0092_first_order_phones
Revises: 0091_function_rights
Created: 2026-12-17
"""

from alembic import op

revision = "0092_first_order_phones"
down_revision = "0091_function_rights"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE wasl_first_order_phones (
            phone_key text PRIMARY KEY,
            kept_at timestamptz NOT NULL DEFAULT now()
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS wasl_first_order_phones")
