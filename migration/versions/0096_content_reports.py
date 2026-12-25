"""Reports from the app (backend/content_reports.py), which the app stores require where people
see what others wrote, or what an AI wrote:

- wasl_review_reports: someone reported a review. One open report per person and review;
  closed when the admin is done with it (admin site, Comments). address is the internet
  address it came from (for the daily limit). Row-Level Security as for the other store
  tables (migration 0033).
- wasl_answer_reports: a customer reported an answer of the shopping assistant, with the
  question and the answer, since the API keeps neither otherwise.
- wasl_hidden_reviewers: whose reviews a customer chose not to see any more.

A deleted account takes its answer reports and hidden people with it; its review reports stay
without the customer.

Revision ID: 0096_content_reports
Revises: 0095_store_page_failures
Created: 2026-12-25
"""

from alembic import op

revision = "0096_content_reports"
down_revision = "0095_store_page_failures"
branch_labels = None
depends_on = None

RULE = (
    "(coalesce(current_setting('mooda.store_id', true), '') = ''"
    " OR store_id = current_setting('mooda.store_id', true))"
)


def upgrade() -> None:
    op.execute("""
        CREATE TABLE wasl_review_reports (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            store_id text NOT NULL,
            order_reference text NOT NULL,
            product_id text NOT NULL,
            reason text NOT NULL,
            customer_id text REFERENCES wasl_customers (id) ON DELETE SET NULL,
            address text NOT NULL,
            at timestamptz NOT NULL DEFAULT now(),
            closed_at timestamptz,
            closed_by text,
            FOREIGN KEY (store_id, order_reference)
                REFERENCES wasl_orders (store_id, reference) ON DELETE CASCADE
        )
    """)
    op.execute(
        "CREATE INDEX wasl_review_reports_order ON wasl_review_reports (store_id, order_reference)"
    )
    op.execute("CREATE INDEX wasl_review_reports_customer ON wasl_review_reports (customer_id)")
    op.execute("CREATE INDEX wasl_review_reports_address ON wasl_review_reports (address, at)")
    op.execute("ALTER TABLE wasl_review_reports ENABLE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY store_rows ON wasl_review_reports USING {RULE} WITH CHECK {RULE}")
    op.execute("""
        CREATE TABLE wasl_answer_reports (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            customer_id text NOT NULL REFERENCES wasl_customers (id) ON DELETE CASCADE,
            reason text NOT NULL,
            question text NOT NULL,
            answer text NOT NULL,
            at timestamptz NOT NULL DEFAULT now(),
            closed_at timestamptz,
            closed_by text
        )
    """)
    op.execute("CREATE INDEX wasl_answer_reports_customer ON wasl_answer_reports (customer_id, at)")
    op.execute("""
        CREATE TABLE wasl_hidden_reviewers (
            customer_id text NOT NULL REFERENCES wasl_customers (id) ON DELETE CASCADE,
            hidden_id text NOT NULL REFERENCES wasl_customers (id) ON DELETE CASCADE,
            at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (customer_id, hidden_id)
        )
    """)
    op.execute("CREATE INDEX wasl_hidden_reviewers_hidden ON wasl_hidden_reviewers (hidden_id)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS wasl_hidden_reviewers")
    op.execute("DROP TABLE IF EXISTS wasl_answer_reports")
    op.execute("DROP TABLE IF EXISTS wasl_review_reports")
