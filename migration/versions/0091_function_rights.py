"""Only mooda_api may run the owner-run (SECURITY DEFINER) functions.

Five functions run with the tables owner's rights, so a store's request gets one small answer
across all stores: wasl_coupon_uses (0034), wasl_points_balance (0051), wasl_invite_reward
(0052), wasl_first_order_taken (0087) and wasl_gold_delivery_taken (0088). Postgres lets every
account (PUBLIC) run a new function, so an account added later (a reporting tool, a read-only
helper) could call them too: read any customer's points or coupon use, or give an invite reward.

Every SECURITY DEFINER function in public is now taken from PUBLIC and given to mooda_api
(found by the database itself, so a later one can't be forgotten), and functions made later by
this account (migrations) start closed to PUBLIC and open to mooda_api. A backup holds no rights,
so backup/api_grants.sql, which a restore runs, repeats FUNCTION_RIGHTS
(tests/test_api_role.py checks that).

Revision ID: 0091_function_rights
Revises: 0090_personal_codes_hidden
Created: 2026-12-17
"""

from alembic import op

revision = "0091_function_rights"
down_revision = "0090_personal_codes_hidden"
branch_labels = None
depends_on = None

FUNCTION_RIGHTS = """
DO $$
DECLARE
  definer regprocedure;
BEGIN
  FOR definer IN
    SELECT p.oid::regprocedure
      FROM pg_proc p
      JOIN pg_namespace n ON n.oid = p.pronamespace
     WHERE n.nspname = 'public' AND p.prosecdef
  LOOP
    EXECUTE format('REVOKE EXECUTE ON FUNCTION %s FROM PUBLIC', definer);
    IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'mooda_api') THEN
      EXECUTE format('GRANT EXECUTE ON FUNCTION %s TO mooda_api', definer);
    END IF;
  END LOOP;
  ALTER DEFAULT PRIVILEGES REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;
  IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'mooda_api') THEN
    ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT EXECUTE ON FUNCTIONS TO mooda_api;
  END IF;
END
$$;
"""

UNDO = """
DO $$
DECLARE
  definer regprocedure;
BEGIN
  FOR definer IN
    SELECT p.oid::regprocedure
      FROM pg_proc p
      JOIN pg_namespace n ON n.oid = p.pronamespace
     WHERE n.nspname = 'public' AND p.prosecdef
  LOOP
    EXECUTE format('GRANT EXECUTE ON FUNCTION %s TO PUBLIC', definer);
  END LOOP;
  ALTER DEFAULT PRIVILEGES GRANT EXECUTE ON FUNCTIONS TO PUBLIC;
  IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'mooda_api') THEN
    ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE EXECUTE ON FUNCTIONS FROM mooda_api;
  END IF;
END
$$;
"""


def upgrade() -> None:
    op.execute(FUNCTION_RIGHTS)


def downgrade() -> None:
    op.execute(UNDO)
