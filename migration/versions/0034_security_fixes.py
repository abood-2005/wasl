"""Fixes from the security audit of 2026-11-13.

- wasl_login_failures: a new kind 'store_code' (wrong two-step codes at the store sign-in),
  counted apart from wrong passwords so that signing in elsewhere can't reset code guessing.
- wasl_coupon_uses(): a coupon's limits and uses over every store, for reopening a cancelled
  order. It runs as the tables' owner, so Row-Level Security (migration 0033) doesn't hide
  other stores' orders from the count; it returns only four numbers.
- wasl_ai_usage.phone: the AI allowance follows the phone, so deleting the account and
  signing up again doesn't renew it. The rows no longer go with a deleted account; they are
  deleted after KEEP_DAYS like the rest (backend/ai.py).
- wasl_coupons: Mooda's coupons (no store) visible again to a store's requests, read only,
  when they apply to that store. Migration 0033 had hidden them from the seller coupon list.

Revision ID: 0034_security_fixes
Revises: 0033_store_row_security
Created: 2026-11-13
"""

from alembic import op

revision = "0034_security_fixes"
down_revision = "0033_store_row_security"
branch_labels = None
depends_on = None

COUPON_USES = """
    CREATE FUNCTION wasl_coupon_uses(p_coupon text, p_customer text, p_phone text)
    RETURNS TABLE (max_uses bigint, max_uses_per_customer bigint, uses bigint, my_uses bigint)
    LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $fn$
        SELECT
            CAST(c.max_uses AS bigint),
            CAST(c.max_uses_per_customer AS bigint),
            (SELECT count(*) FROM wasl_orders AS o
             WHERE o.coupon_id = p_coupon AND o.deleted_at IS NULL
               AND o.status IS DISTINCT FROM 'Cancelled'),
            (SELECT count(*) FROM wasl_orders AS o
             WHERE o.coupon_id = p_coupon AND o.deleted_at IS NULL
               AND o.status IS DISTINCT FROM 'Cancelled'
               AND (o.customer_id = p_customer OR o.data->>'phone' = p_phone))
        FROM wasl_coupons AS c
        WHERE c.id = p_coupon
    $fn$
"""

MOODA_COUPONS = """
    CREATE POLICY mooda_coupons_visible ON wasl_coupons FOR SELECT
    USING (
        store_id IS NULL
        AND (only_store_ids IS NULL
             OR current_setting('mooda.store_id', true) = ANY (only_store_ids))
    )
"""


def upgrade() -> None:
    op.execute("ALTER TABLE wasl_login_failures DROP CONSTRAINT wasl_login_failures_kind_check")
    op.execute(
        "ALTER TABLE wasl_login_failures ADD CONSTRAINT wasl_login_failures_kind_check"
        " CHECK (kind IN ('store', 'store_code', 'admin'))"
    )
    op.execute(COUPON_USES)
    op.execute("ALTER TABLE wasl_ai_usage ADD COLUMN phone text")
    op.execute(
        "UPDATE wasl_ai_usage AS u SET phone = c.phone FROM wasl_customers AS c"
        " WHERE c.id = u.customer_id"
    )
    op.execute("ALTER TABLE wasl_ai_usage DROP CONSTRAINT wasl_ai_usage_customer_id_fkey")
    op.execute("CREATE INDEX wasl_ai_usage_phone_idx ON wasl_ai_usage (phone, day)")
    op.execute(MOODA_COUPONS)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS mooda_coupons_visible ON wasl_coupons")
    op.execute("DROP INDEX IF EXISTS wasl_ai_usage_phone_idx")
    op.execute(
        "DELETE FROM wasl_ai_usage AS u"
        " WHERE NOT EXISTS (SELECT 1 FROM wasl_customers AS c WHERE c.id = u.customer_id)"
    )
    op.execute(
        "ALTER TABLE wasl_ai_usage ADD CONSTRAINT wasl_ai_usage_customer_id_fkey"
        " FOREIGN KEY (customer_id) REFERENCES wasl_customers (id) ON DELETE CASCADE"
    )
    op.execute("ALTER TABLE wasl_ai_usage DROP COLUMN IF EXISTS phone")
    op.execute("DROP FUNCTION IF EXISTS wasl_coupon_uses(text, text, text)")
    op.execute("DELETE FROM wasl_login_failures WHERE kind = 'store_code'")
    op.execute("ALTER TABLE wasl_login_failures DROP CONSTRAINT wasl_login_failures_kind_check")
    op.execute(
        "ALTER TABLE wasl_login_failures ADD CONSTRAINT wasl_login_failures_kind_check"
        " CHECK (kind IN ('store', 'admin'))"
    )
