"""Customers' personal codes hidden from stores by the database too, not only by the code.

A store's requests see Mooda's coupons (no store) through the row-level security policy
mooda_coupons_visible (migration 0034), so the seller coupon list can show the ones that
apply to that store. Customers' personal codes are also Mooda coupons with no store: each
customer's invite code (invite_of, migration 0052) and first-order code (for_customer,
backend/first_order_nudge.py). The policy let every store's requests read them; only the
seller list's own WHERE (backend/store_coupons.py LIST_SQL) left them out. A seller query
that forgot it could list every customer's code and whose it is.

The policy now leaves them out as well. Nothing a store needs is lost: the seller list
already hides them, and the checks a seller's order changes make on a personal code run
through wasl_coupon_uses (migration 0034) and wasl_first_order_taken (migration 0087), which
read as the tables' owner and answer only numbers or true/false. Checkout, invites and the
admin site run with no store set, which the store_rows policy (migration 0033) lets see all.

Revision ID: 0090_personal_codes_hidden
Revises: 0089_mooda_activity
Created: 2026-12-16
"""

from alembic import op

revision = "0090_personal_codes_hidden"
down_revision = "0089_mooda_activity"
branch_labels = None
depends_on = None

POLICY = """
    CREATE POLICY mooda_coupons_visible ON wasl_coupons FOR SELECT
    USING (
        store_id IS NULL
        AND (only_store_ids IS NULL
             OR current_setting('mooda.store_id', true) = ANY (only_store_ids))
        {personal}
    )
"""
# Not one customer's own code: an invite code or a first-order code.
NOT_PERSONAL = "AND invite_of IS NULL AND for_customer IS NULL"


def upgrade() -> None:
    op.execute("DROP POLICY IF EXISTS mooda_coupons_visible ON wasl_coupons")
    op.execute(POLICY.format(personal=NOT_PERSONAL))


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS mooda_coupons_visible ON wasl_coupons")
    op.execute(POLICY.format(personal=""))
