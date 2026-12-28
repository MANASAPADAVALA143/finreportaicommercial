-- Lifts 2_freeze.sql. Run it before resuming the Render service.
-- Compare the last line with check 11 of 1_check.sql: it must show the same access as before the freeze.
BEGIN;
SET TRANSACTION READ WRITE;
DO $$
DECLARE r text;
BEGIN
  EXECUTE format('ALTER DATABASE %I RESET default_transaction_read_only', current_database());
  FOREACH r IN ARRAY ARRAY['anon','authenticated','service_role'] LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN EXECUTE format('GRANT USAGE ON SCHEMA public TO %I', r); END IF;
  END LOOP;
  GRANT USAGE ON SCHEMA public TO PUBLIC;
END $$;
COMMIT;
SELECT 'Writes allowed again' AS state, nspacl::text AS access FROM pg_namespace WHERE nspname = 'public';
