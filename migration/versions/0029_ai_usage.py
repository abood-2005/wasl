"""How much each customer used the app's AI each day (backend/ai.py).

wasl_ai_usage: one row per customer per Baghdad day that they used it: AI messages
(chat, order help and smart search) and photo searches, counted against the daily
allowance, and the tokens used, to see what it costs. Rows older than 90 days are
deleted; a deleted account's rows go with it.

Revision ID: 0029_ai_usage
Revises: 0028_security_watch
Created: 2026-11-10
"""

from alembic import op

revision = "0029_ai_usage"
down_revision = "0028_security_watch"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE wasl_ai_usage (
            customer_id text NOT NULL REFERENCES wasl_customers (id) ON DELETE CASCADE,
            day date NOT NULL,
            messages integer NOT NULL DEFAULT 0,
            photos integer NOT NULL DEFAULT 0,
            input_tokens bigint NOT NULL DEFAULT 0,
            output_tokens bigint NOT NULL DEFAULT 0,
            PRIMARY KEY (customer_id, day)
        )
    """)
    op.execute("CREATE INDEX wasl_ai_usage_day ON wasl_ai_usage (day)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS wasl_ai_usage")
