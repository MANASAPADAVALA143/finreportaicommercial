-- Stops every write to the database until 6_unfreeze.sql is run. Suspend the Render service first.
-- 1. New connections (backend, scheduled jobs, SQL tools) are read-only.
-- 2. The Supabase data API, which browsers and other services use directly, loses access to the tables.
-- 3. Connections that were already open are closed, so none keeps the old setting.
DO $$
DECLARE r text;
BEGIN
  EXECUTE format('ALTER DATABASE %I SET default_transaction_read_only = on', current_database());
  REVOKE USAGE ON SCHEMA public FROM PUBLIC;
  FOREACH r IN ARRAY ARRAY['anon','authenticated','service_role'] LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN EXECUTE format('REVOKE USAGE ON SCHEMA public FROM %I', r); END IF;
  END LOOP;
END $$;
SELECT 'Frozen' AS state, count(pg_terminate_backend(pid)) AS connections_closed FROM pg_stat_activity
WHERE datname = current_database() AND pid <> pg_backend_pid() AND usename = current_user;
