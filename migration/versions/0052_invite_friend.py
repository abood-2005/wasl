"""Invite a friend: each customer's one invite code, and the coupon they get for it.

Both are Mooda coupons (wasl_coupons, store_id empty), so the checks, the "used once" limit
and what Mooda owes the store work as for any coupon (backend/invites.py):

- wasl_coupons.invite_of: the customer whose invite code this is (one ever: a unique
  index). 4,000 IQD off a friend's first order of at least 20,000 IQD; one use, and a
  cancelled order gives the use back, so the code works again.
- wasl_coupons.for_customer: a coupon only this customer can use: the inviter's reward,
  made when the friend's order is Delivered (reward_store_id, reward_order_reference: that
  order; one reward per order, a unique index). The same 4,000 IQD off, one use, for 60
  days.
- Mooda pays both discounts (store_share_percent 0).

wasl_invite_reward(store, reference) gives or takes back the reward to match the order's
status: it makes the reward when the order is Delivered (one per inviter), and takes it
back when the order is no longer Delivered and the reward hasn't been used. The seller changes the status, and
their requests can't add Mooda coupons (Row-Level Security, migration 0033), so it runs as
the tables' owner, like wasl_coupon_uses (migration 0034). It reads everything from the
order itself, so it can only do what the order's status says. It returns the inviter's id
when it has just made the reward (to tell their phones), or NULL.

wasl_orders_phone_idx: a customer's orders by phone, for "first order only" (an account
deleted and made again keeps its phone).

Revision ID: 0052_invite_friend
Revises: 0051_loyalty_points
Created: 2026-12-08
"""

from alembic import op

revision = "0052_invite_friend"
down_revision = "0051_loyalty_points"
branch_labels = None
depends_on = None

REWARD = """
    CREATE FUNCTION wasl_invite_reward(p_store text, p_reference text) RETURNS text
    LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = public AS $fn$
    DECLARE
        v_status text;
        v_coupon text;
        v_inviter text;
        v_value bigint;
        v_min_order bigint;
        v_reward text;
        v_reward_deleted timestamptz;
    BEGIN
        SELECT o.status, o.coupon_id INTO v_status, v_coupon
        FROM wasl_orders AS o
        WHERE o.store_id = p_store AND o.reference = p_reference AND o.deleted_at IS NULL;
        IF v_coupon IS NULL THEN
            RETURN NULL;
        END IF;
        SELECT c.invite_of, c.value, c.min_order_iqd INTO v_inviter, v_value, v_min_order
        FROM wasl_coupons AS c
        WHERE c.id = v_coupon AND c.invite_of IS NOT NULL;
        IF v_inviter IS NULL THEN
            RETURN NULL;
        END IF;
        SELECT c.id, c.deleted_at INTO v_reward, v_reward_deleted
        FROM wasl_coupons AS c
        WHERE c.reward_store_id = p_store AND c.reward_order_reference = p_reference
        FOR UPDATE;
        IF v_status = 'Delivered' THEN
            IF v_reward IS NULL AND NOT EXISTS (
                -- One reward per inviter: a second friend (after the first one's delivered
                -- order was cancelled) gives none while the first reward is kept.
                SELECT 1 FROM wasl_coupons AS c
                WHERE c.for_customer = v_inviter AND c.deleted_at IS NULL
            ) THEN
                INSERT INTO wasl_coupons
                    (id, store_id, code, kind, value, min_order_iqd, ends_at, max_uses,
                     store_share_percent, created_by, for_customer, reward_store_id,
                     reward_order_reference)
                VALUES (
                    gen_random_uuid()::text, NULL,
                    'GIFT-' || upper(substr(md5(gen_random_uuid()::text), 1, 8)),
                    'amount', v_value, v_min_order, now() + interval '60 days', 1, 0,
                    'invite', v_inviter, p_store, p_reference
                );
                RETURN v_inviter;
            ELSIF v_reward_deleted IS NOT NULL THEN
                -- Delivered again: the reward taken back is given back, with its last day.
                UPDATE wasl_coupons SET deleted_at = NULL WHERE id = v_reward;
            END IF;
        ELSIF v_reward IS NOT NULL AND v_reward_deleted IS NULL AND NOT EXISTS (
            SELECT 1 FROM wasl_orders AS o
            WHERE o.coupon_id = v_reward AND o.deleted_at IS NULL
              AND o.status IS DISTINCT FROM 'Cancelled'
        ) THEN
            UPDATE wasl_coupons SET deleted_at = now() WHERE id = v_reward;
        END IF;
        RETURN NULL;
    END
    $fn$
"""


def upgrade() -> None:
    op.execute("""
        ALTER TABLE wasl_coupons
            ADD COLUMN invite_of text REFERENCES wasl_customers (id) ON DELETE CASCADE,
            ADD COLUMN for_customer text REFERENCES wasl_customers (id) ON DELETE CASCADE,
            ADD COLUMN reward_store_id text,
            ADD COLUMN reward_order_reference text,
            ADD CONSTRAINT wasl_coupons_invites_are_mooda
                CHECK (store_id IS NULL OR (invite_of IS NULL AND for_customer IS NULL))
    """)
    op.execute("""
        CREATE UNIQUE INDEX wasl_coupons_invite_of_key
            ON wasl_coupons (invite_of) WHERE invite_of IS NOT NULL
    """)
    op.execute("""
        CREATE UNIQUE INDEX wasl_coupons_reward_order_key
            ON wasl_coupons (reward_store_id, reward_order_reference)
            WHERE reward_store_id IS NOT NULL
    """)
    op.execute("""
        CREATE INDEX wasl_coupons_for_customer_idx
            ON wasl_coupons (for_customer) WHERE for_customer IS NOT NULL
    """)
    op.execute("CREATE INDEX wasl_orders_phone_idx ON wasl_orders ((data ->> 'phone'))")
    op.execute(REWARD)


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS wasl_invite_reward(text, text)")
    op.execute("DROP INDEX IF EXISTS wasl_orders_phone_idx")
    # Without their owner these would be codes anyone could use; orders keep their details.
    op.execute("DELETE FROM wasl_coupons WHERE invite_of IS NOT NULL OR for_customer IS NOT NULL")
    op.execute("""
        ALTER TABLE wasl_coupons
            DROP CONSTRAINT IF EXISTS wasl_coupons_invites_are_mooda,
            DROP COLUMN IF EXISTS invite_of,
            DROP COLUMN IF EXISTS for_customer,
            DROP COLUMN IF EXISTS reward_store_id,
            DROP COLUMN IF EXISTS reward_order_reference
    """)
