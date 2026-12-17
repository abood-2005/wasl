-- The rights of the API's limited role mooda_api (made by migration 0032_api_role).
-- restore.sh runs this on a restored database before swapping it in: a backup holds no rights
-- (pg_dump --no-acl), so without it the API couldn't read the restored data. It must stay the
-- same as GRANTS in migration/versions/0032_api_role.py followed by FUNCTION_RIGHTS in
-- migration/versions/0091_function_rights.py (tests/test_api_role.py checks that).
DO $$
BEGIN
  IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'mooda_api') THEN
    EXECUTE 'GRANT CONNECT ON DATABASE ' || quote_ident(current_database()) || ' TO mooda_api';
    GRANT USAGE ON SCHEMA public TO mooda_api;
    GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO mooda_api;
    GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO mooda_api;
    IF to_regclass('public.alembic_version') IS NOT NULL THEN
      REVOKE INSERT, UPDATE, DELETE ON alembic_version FROM mooda_api;
    END IF;
    ALTER DEFAULT PRIVILEGES IN SCHEMA public
      GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO mooda_api;
    ALTER DEFAULT PRIVILEGES IN SCHEMA public
      GRANT USAGE, SELECT ON SEQUENCES TO mooda_api;
  END IF;
END
$$;

-- Only mooda_api may run the owner-run (SECURITY DEFINER) functions (migration 0091).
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
