"""wasl_login_failures: a new kind 'store_page', the wrong passwords and codes on the pages of
someone already signed in to the seller site (change password, two-step sign-in).

They are counted apart from the wrong sign-ins (backend/login_limits.py): anyone who knows an
email can type wrong passwords at sign-in, and those no longer end the sessions already open.

Revision ID: 0095_store_page_failures
Revises: 0094_first_order_app_only
Created: 2026-12-25
"""

from alembic import op

revision = "0095_store_page_failures"
down_revision = "0094_first_order_app_only"
branch_labels = None
depends_on = None


def allow(kinds: str) -> None:
    op.execute("ALTER TABLE wasl_login_failures DROP CONSTRAINT wasl_login_failures_kind_check")
    op.execute(
        "ALTER TABLE wasl_login_failures ADD CONSTRAINT wasl_login_failures_kind_check"
        f" CHECK (kind IN ({kinds}))"
    )


def upgrade() -> None:
    allow("'store', 'store_code', 'store_page', 'admin'")


def downgrade() -> None:
    op.execute("DELETE FROM wasl_login_failures WHERE kind = 'store_page'")
    allow("'store', 'store_code', 'admin'")
