"""Invite a friend without the inviter's reward: a friend's order with an invite code no longer
gives the inviter a coupon (backend/invites.py), so wasl_invite_reward (migration 0052),
which made and took back that coupon, goes. Reward coupons already given are kept and work
until they end; the friend's 4,000 IQD off is unchanged.

Revision ID: 0086_no_invite_reward
Revises: 0085_points_earning
Created: 2026-12-15
"""

import importlib.util
from pathlib import Path

from alembic import op

revision = "0086_no_invite_reward"
down_revision = "0085_points_earning"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS wasl_invite_reward(text, text)")


def downgrade() -> None:
    # The function as migration 0052 made it.
    path = Path(__file__).with_name("0052_invite_friend.py")
    spec = importlib.util.spec_from_file_location("invite_friend_0052", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    op.execute(module.REWARD)
