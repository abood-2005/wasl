"""Push notifications for the Mooda app.

wasl_push_devices: one row per phone that allowed notifications, keyed by its Expo push
token. It keeps the app's language, the stores saved in its Favorites (for "new product"
notifications) and the customer signed in on it, if any (for their orders' notifications).
Deleting a customer leaves the phone's row without a customer.

wasl_push_store_notices: when each store last sent a "new product" notification, so a
store adding many products sends at most one a day.

Revision ID: 0022_push_devices
Revises: 0021_remove_phone_cases
Created: 2026-11-05
"""

from alembic import op

revision = "0022_push_devices"
down_revision = "0021_remove_phone_cases"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(r"""
        CREATE TABLE wasl_push_devices (
            token text PRIMARY KEY
                CHECK (token ~ '^Expo(nent)?PushToken\[[A-Za-z0-9_-]{1,200}\]$'),
            customer_id text REFERENCES wasl_customers (id) ON DELETE SET NULL,
            language text NOT NULL CHECK (language IN ('en', 'ar')),
            store_ids text[] NOT NULL DEFAULT '{}',
            updated_at timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("""
        CREATE INDEX wasl_push_devices_customer_idx
            ON wasl_push_devices (customer_id)
            WHERE customer_id IS NOT NULL
    """)
    op.execute(
        "CREATE INDEX wasl_push_devices_stores_idx ON wasl_push_devices USING gin (store_ids)"
    )
    op.execute("""
        CREATE TABLE wasl_push_store_notices (
            store_id text PRIMARY KEY REFERENCES wasl_stores (id) ON DELETE CASCADE,
            last_sent_at timestamptz NOT NULL
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS wasl_push_store_notices")
    op.execute("DROP TABLE IF EXISTS wasl_push_devices")
