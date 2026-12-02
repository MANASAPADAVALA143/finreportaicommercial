-- ============================================================================
-- STAGING ONLY. SYNTHETIC DATA ONLY. NOT FOR PRODUCTION.
-- staging_cleanup.sql  -  remove ONE run's probe rows, and nothing else
--
-- Status: DRAFT FOR REVIEW. Not executed anywhere. No production authorisation.
--
-- SCOPE
--   Deletes only rows listed in stg_probe.rows for the given run id, by primary key.
--   Rows flagged keep_row (the my-company row used as the companies UPDATE target)
--   are never deleted. Any other data in staging is outside its scope.
--   The anonymous INSERT probes never create rows (they send a NULL primary key),
--   so there is nothing of theirs to clean up.
--
-- TWO BLOCKS, run separately:
--   Both blocks first run the staging marker check (M0-M3, below). The marker is
--   provisioned independently in staging (see staging_seed.sql, BEFORE RUNNING step 0)
--   and this script never creates it. Set v_marker_token in BOTH blocks to the same token.
--   Block 1 (read-only)  exactly what would be deleted, row by row, with a total.
--   Block 2 (deletes)    re-checks everything, then deletes. It aborts and rolls back if:
--     M0  v_marker_token unset or placeholder   M1  staging_guard.environment_marker missing
--     M2  marker unreadable                     M3  marker not 'staging' or token mismatch
--     G1  v_confirm not edited            G3  any company name not 'STAGING ...'
--     G4  auth.users > 10 rows            C1  run id unknown
--     C2  a candidate row neither carries the run marker nor matches its seed hash
--     C3  the number of candidates differs from v_expected (copy it from Block 1)
--     C4  a delete affects other than exactly one row
--     C5  ANY table in schema public loses more rows than this script deleted from it
--         (protects unrelated rows from ON DELETE CASCADE or trigger deletions)
--   Deletion order is the reverse of seed order. Seed order created parents before
--   children (foreign keys point at earlier probe rows), so children are deleted first.
-- ============================================================================


-- ============================================================================
-- BLOCK 1 - preview (read-only). Edit the run id.
-- action: DELETE        row exists and is identified as this run's probe row
--         ALREADY_GONE  row no longer exists (for example deleted by the anon DELETE probe)
--         BLOCKED       row exists but cannot be proven to be the probe row -> Block 2 aborts
-- ============================================================================
BEGIN READ ONLY;

-- staging marker check (M0-M3). Read-only; a failure aborts this preview.
DO $m1$
DECLARE
  v_marker_token text := 'SET_FROM_PROVISIONING_RECORD';  -- same token as Block 2
  v_marker_env   text;
  v_marker_read  text;
BEGIN
  IF v_marker_token IS NULL OR length(v_marker_token) < 32
     OR v_marker_token = 'SET_FROM_PROVISIONING_RECORD' THEN
    RAISE EXCEPTION 'ABORT M0: v_marker_token is not set to the token from the staging provisioning record.';
  END IF;
  IF to_regclass('staging_guard.environment_marker') IS NULL THEN
    RAISE EXCEPTION 'ABORT M1: staging marker not found. Provision it in the STAGING project only.';
  END IF;
  BEGIN
    SELECT m.environment, m.token INTO v_marker_env, v_marker_read
      FROM staging_guard.environment_marker m WHERE m.id = 1;
  EXCEPTION WHEN OTHERS THEN
    RAISE EXCEPTION 'ABORT M2: staging marker could not be read (%).', SQLERRM;
  END;
  IF v_marker_env IS DISTINCT FROM 'staging' OR v_marker_read IS DISTINCT FROM v_marker_token THEN
    RAISE EXCEPTION 'ABORT M3: staging marker is missing, not "staging", or does not match v_marker_token.';
  END IF;
END
$m1$;

WITH params AS (SELECT 'REPLACE_RUN_ID'::text AS run_id),
p AS (
  SELECT r.* FROM stg_probe.rows r JOIN params USING (run_id)
   WHERE NOT r.keep_row AND r.cleaned_at IS NULL
),
x AS (
  SELECT p.*,
         query_to_xml(format(
           'SELECT md5(to_jsonb(t)::text) AS cur_hash, '
           'EXISTS (SELECT 1 FROM jsonb_each_text(to_jsonb(t)) e WHERE e.value = %L) AS marker_ok '
           'FROM public.%I t WHERE t.%I::text = %L',
           p.marker, p.table_name, p.pk_column, p.pk_value), false, true, '') AS doc
    FROM p
),
v AS (
  SELECT x.*,
         (xpath('/row/cur_hash/text()',  doc))[1]::text AS cur_hash,
         (xpath('/row/marker_ok/text()', doc))[1]::text AS marker_ok
    FROM x
)
SELECT v.seq, v.table_name, v.purpose, v.pk_column, v.pk_value,
       v.cur_hash IS NOT NULL                       AS row_exists,
       v.marker_ok = 'true'                         AS marker_ok,
       v.cur_hash = v.seed_hash                     AS unchanged_since_seed,
       CASE
         WHEN v.cur_hash IS NULL THEN 'ALREADY_GONE'
         WHEN v.marker_ok = 'true' OR v.cur_hash = v.seed_hash THEN 'DELETE'
         ELSE 'BLOCKED'
       END AS action,
       count(*) FILTER (WHERE v.cur_hash IS NOT NULL
                          AND (v.marker_ok = 'true' OR v.cur_hash = v.seed_hash)) OVER () AS total_to_delete
  FROM v
 ORDER BY v.seq DESC;

ROLLBACK;


-- ============================================================================
-- BLOCK 2 - delete. Edit v_confirm, v_run_id and v_expected (= total_to_delete).
-- ============================================================================
BEGIN;
SET LOCAL lock_timeout = '5s';

DO $cleanup$
DECLARE
  -- ---- EDIT THESE LINES (marker token, confirmation, run id, expected count) --
  v_marker_token text := 'SET_FROM_PROVISIONING_RECORD';  -- same token as Block 1
  v_confirm  text := 'NOT_CONFIRMED';   -- must become: THIS_IS_STAGING_NOT_PRODUCTION
  v_run_id   text := '';
  v_expected int  := -1;                -- total_to_delete from Block 1
  -- ---------------------------------------------------------------------------
  r record; c record;
  v_real bigint; v_users bigint; n bigint;
  v_hash text; v_marker_ok boolean;
  v_ids text[] := ARRAY[]::text[];
  v_before jsonb := '{}'; v_deleted jsonb := '{}';
  v_count int := 0; v_gone int := 0; v_drop bigint; v_exp bigint;
  v_marker_env text; v_marker_read text;
BEGIN
  -- M0-M3: staging marker (independently provisioned; never created by this script)
  IF v_marker_token IS NULL OR length(v_marker_token) < 32
     OR v_marker_token = 'SET_FROM_PROVISIONING_RECORD' THEN
    RAISE EXCEPTION 'ABORT M0: v_marker_token is not set to the token from the staging provisioning record. Nothing was changed.';
  END IF;
  IF to_regclass('staging_guard.environment_marker') IS NULL THEN
    RAISE EXCEPTION 'ABORT M1: staging marker not found. Provision it in the STAGING project only. Nothing was changed.';
  END IF;
  BEGIN
    SELECT m.environment, m.token INTO v_marker_env, v_marker_read
      FROM staging_guard.environment_marker m WHERE m.id = 1;
  EXCEPTION WHEN OTHERS THEN
    RAISE EXCEPTION 'ABORT M2: staging marker could not be read (%). Nothing was changed.', SQLERRM;
  END;
  IF v_marker_env IS DISTINCT FROM 'staging' OR v_marker_read IS DISTINCT FROM v_marker_token THEN
    RAISE EXCEPTION 'ABORT M3: staging marker is missing, not "staging", or does not match v_marker_token. Nothing was changed.';
  END IF;

  IF v_confirm IS DISTINCT FROM 'THIS_IS_STAGING_NOT_PRODUCTION' THEN
    RAISE EXCEPTION 'ABORT G1: edit v_confirm only after checking this is the staging project. Nothing was changed.';
  END IF;
  SELECT count(*) INTO v_real FROM public.companies WHERE name NOT LIKE 'STAGING %';
  IF v_real > 0 THEN
    RAISE EXCEPTION 'ABORT G3: % company row(s) are not synthetic. Nothing was changed.', v_real;
  END IF;
  SELECT count(*) INTO v_users FROM auth.users;
  IF v_users > 10 THEN
    RAISE EXCEPTION 'ABORT G4: auth.users has % rows. Nothing was changed.', v_users;
  END IF;
  IF to_regclass('stg_probe.rows') IS NULL THEN
    RAISE EXCEPTION 'ABORT C1: no probe manifest (stg_probe.rows). Nothing was changed.';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM stg_probe.runs WHERE run_id = v_run_id) THEN
    RAISE EXCEPTION 'ABORT C1: run id "%" not found in the manifest. Nothing was changed.', v_run_id;
  END IF;
  IF v_expected < 0 THEN
    RAISE EXCEPTION 'ABORT C3: set v_expected to total_to_delete from Block 1. Nothing was changed.';
  END IF;

  -- identify candidates; every existing row must prove it is this run's probe row
  FOR r IN
    SELECT * FROM stg_probe.rows
     WHERE run_id = v_run_id AND NOT keep_row AND cleaned_at IS NULL
     ORDER BY seq DESC
  LOOP
    EXECUTE format(
      'SELECT md5(to_jsonb(t)::text), EXISTS (SELECT 1 FROM jsonb_each_text(to_jsonb(t)) e WHERE e.value = $1) '
      'FROM public.%I t WHERE t.%I::text = $2', r.table_name, r.pk_column)
      INTO v_hash, v_marker_ok USING r.marker, r.pk_value;
    IF NOT FOUND THEN
      v_gone := v_gone + 1;
      CONTINUE;
    END IF;
    IF NOT (v_marker_ok OR v_hash = r.seed_hash) THEN
      RAISE EXCEPTION 'ABORT C2: %.% = % does not carry marker "%" and changed since seed. Not deleting anything.',
        r.table_name, r.pk_column, r.pk_value, r.marker;
    END IF;
    v_count := v_count + 1;
  END LOOP;
  IF v_count <> v_expected THEN
    RAISE EXCEPTION 'ABORT C3: % candidate row(s) now, Block 1 said %. Re-run Block 1. Nothing was changed.', v_count, v_expected;
  END IF;

  -- row counts of every public table before
  FOR c IN SELECT cl.relname FROM pg_class cl JOIN pg_namespace ns ON ns.oid = cl.relnamespace
            WHERE ns.nspname = 'public' AND cl.relkind IN ('r', 'p') LOOP
    EXECUTE format('SELECT count(*) FROM public.%I', c.relname) INTO n;
    v_before := v_before || jsonb_build_object(c.relname, n);
  END LOOP;

  -- delete children first (reverse seed order), by primary key only
  FOR r IN
    SELECT * FROM stg_probe.rows
     WHERE run_id = v_run_id AND NOT keep_row AND cleaned_at IS NULL
     ORDER BY seq DESC
  LOOP
    EXECUTE format('SELECT 1 FROM public.%I t WHERE t.%I::text = $1', r.table_name, r.pk_column)
      USING r.pk_value;
    IF NOT FOUND THEN CONTINUE; END IF;
    EXECUTE format('DELETE FROM public.%I t WHERE t.%I::text = $1', r.table_name, r.pk_column)
      USING r.pk_value;
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n <> 1 THEN
      RAISE EXCEPTION 'ABORT C4: delete of %.% = % affected % rows. Rolling back.', r.table_name, r.pk_column, r.pk_value, n;
    END IF;
    v_deleted := jsonb_set(v_deleted, ARRAY[r.table_name],
                           to_jsonb(COALESCE((v_deleted ->> r.table_name)::bigint, 0) + 1));
    RAISE NOTICE 'deleted %.% = % (%)', r.table_name, r.pk_column, r.pk_value, r.purpose;
  END LOOP;

  -- no table may lose more rows than this script deleted from it
  FOR c IN SELECT key AS relname, value::text::bigint AS before_n FROM jsonb_each(v_before) LOOP
    IF to_regclass(format('public.%I', c.relname)) IS NULL THEN
      RAISE EXCEPTION 'ABORT C5: table % disappeared. Rolling back.', c.relname;
    END IF;
    EXECUTE format('SELECT count(*) FROM public.%I', c.relname) INTO n;
    v_drop := c.before_n - n;
    v_exp  := COALESCE((v_deleted ->> c.relname)::bigint, 0);
    IF v_drop > v_exp THEN
      RAISE EXCEPTION 'ABORT C5: public.% lost % row(s) but cleanup deleted only %. Unrelated rows would be removed (cascade or trigger). Rolling back.',
        c.relname, v_drop, v_exp;
    ELSIF v_drop < v_exp THEN
      RAISE NOTICE 'public.% gained % row(s) during cleanup (trigger side effect; not deleted).', c.relname, v_exp - v_drop;
    END IF;
  END LOOP;

  UPDATE stg_probe.rows SET cleaned_at = now()
   WHERE run_id = v_run_id AND NOT keep_row AND cleaned_at IS NULL;

  RAISE NOTICE 'Cleanup OK for run %: % row(s) deleted, % already gone.', v_run_id, v_count, v_gone;
END
$cleanup$;

COMMIT;
