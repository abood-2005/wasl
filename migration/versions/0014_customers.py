"""Customers of the Mooda app: sign-in by phone number and a one-time code.

wasl_customers: one row per phone number (name null until the customer types it).
A deleted customer keeps the row, so their past orders still have a customer, but
loses the phone number and name; the number can then sign up again.
wasl_customer_codes: the latest code sent to a phone, stored only as a hash.
wasl_customer_code_requests: when codes were asked for, to limit how often.
wasl_customer_sessions: signed-in phones. Separate from wasl_sessions, whose
sessions end after 30 idle minutes; a phone stays signed in much longer.

Revision ID: 0014_customers
Revises: 0013_product_categories
Created: 2026-11-02
"""

from alembic import op

revision = "0014_customers"
down_revision = "0013_product_categories"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE wasl_customers (
            id text PRIMARY KEY,
            phone text NOT NULL,
            name text,
            created_at timestamptz NOT NULL DEFAULT now(),
            deleted_at timestamptz
        )
    """)
    op.execute("""
        CREATE UNIQUE INDEX wasl_customers_phone_key
            ON wasl_customers (phone) WHERE deleted_at IS NULL
    """)
    op.execute("""
        CREATE TABLE wasl_customer_codes (
            phone text PRIMARY KEY,
            code_hash text NOT NULL,
            channel text NOT NULL CHECK (channel IN ('whatsapp', 'sms')),
            attempts integer NOT NULL DEFAULT 0,
            sent_at timestamptz NOT NULL DEFAULT now(),
            expires_at timestamptz NOT NULL
        )
    """)
    op.execute("""
        CREATE TABLE wasl_customer_code_requests (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            phone text NOT NULL,
            ip text NOT NULL,
            at timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute(
        "CREATE INDEX wasl_customer_code_requests_phone_idx"
        " ON wasl_customer_code_requests (phone, at)"
    )
    op.execute(
        "CREATE INDEX wasl_customer_code_requests_ip_idx ON wasl_customer_code_requests (ip, at)"
    )
    op.execute("""
        CREATE TABLE wasl_customer_sessions (
            token_hash text PRIMARY KEY,
            customer_id text NOT NULL REFERENCES wasl_customers (id),
            created_at timestamptz NOT NULL DEFAULT now(),
            last_used_at timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute(
        "CREATE INDEX wasl_customer_sessions_customer_idx ON wasl_customer_sessions (customer_id)"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS wasl_customer_sessions")
    op.execute("DROP TABLE IF EXISTS wasl_customer_code_requests")
    op.execute("DROP TABLE IF EXISTS wasl_customer_codes")
    op.execute("DROP TABLE IF EXISTS wasl_customers")
