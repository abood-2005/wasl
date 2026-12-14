"""Customers to watch and what customers search for (admin site).

wasl_device_accounts: each phone (its push token) and every account that signed in on it,
kept when the app registers the phone (backend/customer_push.py). Several accounts on one
phone, or an invite code used on its owner's own phone, put a customer on "Customers to
watch" (backend/admin_customers.py). The phones saved today are copied in.

wasl_searches: each search typed in the app (products on Home, stores on Search), what was
found, and an anonymous key for the searcher that changes every day (backend/search_log.py),
used only to keep the finished search rather than each letter typed. Kept 90 days.

Revision ID: 0076_watch_and_searches
Revises: 0075_store_payouts
Created: 2026-12-15
"""

from alembic import op

revision = "0076_watch_and_searches"
down_revision = "0075_store_payouts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE wasl_device_accounts (
            token text NOT NULL,
            customer_id text NOT NULL REFERENCES wasl_customers (id) ON DELETE CASCADE,
            first_seen timestamptz NOT NULL DEFAULT now(),
            last_seen timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (token, customer_id)
        )
    """)
    op.execute(
        "CREATE INDEX wasl_device_accounts_customer_idx ON wasl_device_accounts (customer_id)"
    )
    op.execute("""
        INSERT INTO wasl_device_accounts (token, customer_id, first_seen, last_seen)
        SELECT token, customer_id, updated_at, updated_at
        FROM wasl_push_devices
        WHERE customer_id IS NOT NULL
        ON CONFLICT DO NOTHING
    """)

    op.execute("""
        CREATE TABLE wasl_searches (
            id bigserial PRIMARY KEY,
            kind text NOT NULL CHECK (kind IN ('products', 'stores')),
            query text NOT NULL CHECK (char_length(query) BETWEEN 2 AND 100),
            results integer NOT NULL CHECK (results >= 0),
            searcher text NOT NULL,
            searched_at timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("CREATE INDEX wasl_searches_time_idx ON wasl_searches (searched_at)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS wasl_searches")
    op.execute("DROP TABLE IF EXISTS wasl_device_accounts")
