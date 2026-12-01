-- ============================================================================
-- STAGING ONLY. SYNTHETIC DATA ONLY. NOT FOR PRODUCTION.
-- staging_probe_seed.sql  -  per-run probe rows for the anonymous UPDATE/DELETE tests
--
-- Status: DRAFT FOR REVIEW. Not executed anywhere. No production authorisation.
--
-- WHAT IT DOES
--   For each of the 16 in-scope tables it inserts, as the table owner, two
--   synthetic rows tagged with a run identifier:
--     purpose 'update'  - target of the anonymous PATCH  (PATCH sets pk = pk, so no value changes)
--     purpose 'delete'  - target of the anonymous DELETE
--   Every row is recorded in the private manifest stg_probe.rows with its primary
--   key, the run marker, and its xmin and content hash at seed time. The read-only
--   staging_probe_verify.sql compares those values to prove whether an anonymous
--   UPDATE or DELETE actually happened. staging_cleanup.sql deletes only manifest rows.
--
--   Special cases:
--   * companies 'update' targets the existing my-company row itself (the only
--     company an anonymous caller resolves to). It is flagged keep_row and is never
--     deleted by cleanup. companies 'delete' is a separate probe company, so it
--     cannot show anonymous DELETE behaviour on my-company (see checklist).
--   * companies 'parent' is a helper company used only when a table allows one row
--     per company (unique company_id) and my-company already holds one.
--
--   Column values are generated from the live catalog (NOT NULL columns without a
--   default only): company_id -> my-company; foreign keys -> this run's probe row
--   in the referenced table; CHECK (x IN (...)) -> first allowed literal;
--   role -> 'viewer'; text -> the run marker; other types -> a fixed synthetic value.
--   A table that cannot be seeded is NOT worked around: it is recorded in
--   stg_probe.failures with the exact error, and shown in the result.
--
-- WHAT IT NEVER DOES: copy production rows, write emails or personal data, change
-- policies or grants on public tables, or touch rows that are not its own.
-- The private schema stg_probe is created with no access for anon, authenticated,
-- service_role or PUBLIC, and is not exposed through the REST API.
--
-- BEFORE RUNNING
--   0. STAGING MARKER (M0-M3). This script never creates the marker. It must already
--      exist in the STAGING project, provisioned as described in staging_seed.sql
--      (BEFORE RUNNING step 0). Paste the same token into v_marker_token below.
--      Do not commit an edited copy. Never run this script in a project without the marker.
--   1. staging_seed.sql has been run (my-company must exist).
--   2. Check the dashboard: this is the staging project, ref is NOT ftlycgfgbboxapxhlpad.
--   3. Edit v_confirm and v_run_id below. Use a NEW run id for every test run
--      (for example before_01, after_p1_01, after_p1b_01).
--   4. Export the final result as CSV. staging_anon_tests.ps1 takes it as -ProbeCsv.
--
-- GUARDS (any failure aborts the whole transaction; nothing persists):
--   M0 v_marker_token unset or placeholder.  M1 staging_guard.environment_marker missing.
--   M2 marker unreadable.  M3 marker not 'staging' or token mismatch.
--   G1 v_confirm edited.  G3 every company name starts with 'STAGING '.
--   G4 auth.users <= 10 rows.  G6 run id well-formed and unused.  G7 my-company exists.
-- ============================================================================

BEGIN;
SET LOCAL lock_timeout = '5s';

DO $probe$
DECLARE
  -- ---- EDIT THESE LINES (marker token, confirmation, run id) ----------------
  v_marker_token text := 'SET_FROM_PROVISIONING_RECORD'; -- the token provisioned in staging_guard.environment_marker
  v_confirm    text := 'NOT_CONFIRMED';   -- must become: THIS_IS_STAGING_NOT_PRODUCTION
  v_run_id     text := '';                -- new for every run: 3-24 chars, a-z 0-9 _
  -- ---------------------------------------------------------------------------
  v_max_users  int  := 10;
  v_tables     text[] := ARRAY[
    'companies','company_config','company_settings','company_members','gl_accounts',
    'vendors','vendor_profiles','purchase_orders','goods_receipts','grn_line_items',
    'invoices','match_results','ap_intelligence','ap_audit_log','audit_log','training_uploads'];
  v_real bigint; v_users bigint; n bigint;
  v_my_company uuid; v_parent uuid;
  t text; v_rel regclass; v_pk text; v_purpose text; v_purposes text[]; v_seq int := 0;
  v_try int; v_company uuid; v_company_ref text; v_company_used boolean;
  v_state text; v_err text; v_done boolean;
  a record; v_cols text[]; v_vals text[];
  v_marker text; v_marker_used text; v_marker_col text;
  v_expr text; v_lit text; v_fk_table text; v_fk_col text; v_ref_pk text;
  v_mc_name text; v_mc_mod int; v_mc_typ text;
  v_pkval text; v_xmin text; v_hash text; v_sql text;
  v_before jsonb := '{}';
  v_marker_env text; v_marker_read text;
BEGIN
  -- M0-M3: staging marker (independently provisioned; never created by this script).
  -- Runs before any other check, and before any CREATE SCHEMA or INSERT.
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

  -- G1
  IF v_confirm IS DISTINCT FROM 'THIS_IS_STAGING_NOT_PRODUCTION' THEN
    RAISE EXCEPTION 'ABORT G1: edit v_confirm only after checking this is the staging project. Nothing was changed.';
  END IF;
  -- G6 (format)
  IF v_run_id !~ '^[a-z0-9_]{3,24}$' THEN
    RAISE EXCEPTION 'ABORT G6: set v_run_id to a new id (3-24 chars, a-z 0-9 _). Nothing was changed.';
  END IF;
  -- G3
  SELECT count(*) INTO v_real FROM public.companies WHERE name NOT LIKE 'STAGING %';
  IF v_real > 0 THEN
    RAISE EXCEPTION 'ABORT G3: % company row(s) are not synthetic. Nothing was changed.', v_real;
  END IF;
  -- G4
  SELECT count(*) INTO v_users FROM auth.users;
  IF v_users > v_max_users THEN
    RAISE EXCEPTION 'ABORT G4: auth.users has % rows (limit %). Nothing was changed.', v_users, v_max_users;
  END IF;
  -- G7
  SELECT id INTO v_my_company FROM public.companies WHERE slug = 'my-company';
  IF v_my_company IS NULL THEN
    RAISE EXCEPTION 'ABORT G7: company slug my-company not found. Run staging_seed.sql first. Nothing was changed.';
  END IF;

  -- private manifest (not in an API-exposed schema; no grants to API roles)
  CREATE SCHEMA IF NOT EXISTS stg_probe;
  CREATE TABLE IF NOT EXISTS stg_probe.runs (
    run_id     text PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp());
  CREATE TABLE IF NOT EXISTS stg_probe.rows (
    run_id        text NOT NULL REFERENCES stg_probe.runs(run_id),
    seq           int  NOT NULL,
    table_name    text NOT NULL,
    purpose       text NOT NULL CHECK (purpose IN ('update', 'delete', 'parent')),
    pk_column     text NOT NULL,
    pk_value      text NOT NULL,
    company_ref   text,
    marker        text NOT NULL,
    marker_column text,
    keep_row      boolean NOT NULL DEFAULT false,
    seed_xmin     text NOT NULL,
    seed_hash     text NOT NULL,
    cleaned_at    timestamptz,
    PRIMARY KEY (run_id, table_name, purpose));
  CREATE TABLE IF NOT EXISTS stg_probe.failures (
    run_id     text NOT NULL REFERENCES stg_probe.runs(run_id),
    table_name text NOT NULL,
    purpose    text NOT NULL,
    error      text NOT NULL,
    PRIMARY KEY (run_id, table_name, purpose));
  CREATE TABLE IF NOT EXISTS stg_probe.side_effects (
    run_id      text NOT NULL REFERENCES stg_probe.runs(run_id),
    table_name  text NOT NULL,
    rows_before bigint,
    rows_after  bigint,
    probe_rows  bigint,
    PRIMARY KEY (run_id, table_name));
  REVOKE ALL ON SCHEMA stg_probe FROM PUBLIC;
  REVOKE ALL ON ALL TABLES IN SCHEMA stg_probe FROM PUBLIC;
  FOR a IN SELECT rolname FROM pg_roles WHERE rolname IN ('anon', 'authenticated', 'service_role') LOOP
    EXECUTE format('REVOKE ALL ON SCHEMA stg_probe FROM %I', a.rolname);
    EXECUTE format('REVOKE ALL ON ALL TABLES IN SCHEMA stg_probe FROM %I', a.rolname);
  END LOOP;

  -- G6 (unused)
  IF EXISTS (SELECT 1 FROM stg_probe.runs WHERE run_id = v_run_id) THEN
    RAISE EXCEPTION 'ABORT G6: run id % was already used. Choose a new one. Nothing was changed.', v_run_id;
  END IF;
  INSERT INTO stg_probe.runs (run_id) VALUES (v_run_id);

  FOREACH t IN ARRAY v_tables LOOP
    IF to_regclass(format('public.%I', t)) IS NOT NULL THEN
      EXECUTE format('SELECT count(*) FROM public.%I', t) INTO n;
      v_before := v_before || jsonb_build_object(t, n);
    END IF;
  END LOOP;

  FOREACH t IN ARRAY v_tables LOOP
    v_rel := to_regclass(format('public.%I', t));
    IF v_rel IS NULL THEN
      INSERT INTO stg_probe.failures VALUES (v_run_id, t, 'all', 'table does not exist');
      CONTINUE;
    END IF;
    v_pk := NULL;
    SELECT pa.attname INTO v_pk
      FROM pg_index i JOIN pg_attribute pa ON pa.attrelid = i.indrelid AND pa.attnum = i.indkey[0]
     WHERE i.indrelid = v_rel AND i.indisprimary AND i.indnatts = 1;
    IF v_pk IS NULL THEN
      INSERT INTO stg_probe.failures VALUES (v_run_id, t, 'all', 'no single-column primary key');
      CONTINUE;
    END IF;

    v_purposes := CASE WHEN t = 'companies' THEN ARRAY['update', 'delete', 'parent']
                       ELSE ARRAY['update', 'delete'] END;
    FOREACH v_purpose IN ARRAY v_purposes LOOP
      IF t = 'companies' AND v_purpose = 'update' THEN
        v_seq := v_seq + 1;
        SELECT c.xmin::text, md5(to_jsonb(c)::text), c.name INTO v_xmin, v_hash, v_lit
          FROM public.companies c WHERE c.id = v_my_company;
        INSERT INTO stg_probe.rows (run_id, seq, table_name, purpose, pk_column, pk_value, company_ref,
                                    marker, marker_column, keep_row, seed_xmin, seed_hash)
        VALUES (v_run_id, v_seq, t, v_purpose, v_pk, v_my_company::text, 'my-company',
                v_lit, 'name', true, v_xmin, v_hash);
        CONTINUE;
      END IF;

      v_marker := format('STAGING PROBE %s %s', v_run_id, v_purpose);
      v_done := false; v_state := NULL; v_err := NULL;
      FOR v_try IN 1..2 LOOP
        IF v_try = 1 THEN
          v_company := v_my_company; v_company_ref := 'my-company';
        ELSE
          EXIT WHEN v_state IS DISTINCT FROM '23505' OR v_parent IS NULL;
          v_company := v_parent; v_company_ref := 'probe-parent-company';
        END IF;
        BEGIN
          v_cols := ARRAY[]::text[]; v_vals := ARRAY[]::text[];
          v_marker_col := NULL; v_marker_used := NULL; v_company_used := false;
          FOR a IN
            SELECT at.attnum, at.attname, format_type(at.atttypid, at.atttypmod) AS typ, at.atttypmod,
                   at.attnotnull, at.atthasdef, at.atttypid, ty.typname, ty.typtype, ty.typcategory
              FROM pg_attribute at JOIN pg_type ty ON ty.oid = at.atttypid
             WHERE at.attrelid = v_rel AND at.attnum > 0 AND NOT at.attisdropped
               AND at.attidentity = '' AND at.attgenerated = ''
             ORDER BY at.attnum
          LOOP
            IF NOT (a.attnotnull AND NOT a.atthasdef) AND a.attname <> 'company_id' THEN
              CONTINUE;
            END IF;
            v_expr := NULL; v_lit := NULL;
            SELECT regexp_replace(cf.confrelid::regclass::text, '^public\.', ''), fa.attname
              INTO v_fk_table, v_fk_col
              FROM pg_constraint cf
              JOIN pg_attribute fa ON fa.attrelid = cf.confrelid AND fa.attnum = cf.confkey[1]
             WHERE cf.conrelid = v_rel AND cf.contype = 'f' AND cf.conkey = ARRAY[a.attnum]::int2[]
             LIMIT 1;

            IF a.attname = 'company_id' OR v_fk_table = 'companies' THEN
              v_expr := quote_literal(v_company::text) || '::' || a.typ;
              v_company_used := true;
            ELSIF v_fk_table IS NOT NULL THEN
              v_ref_pk := NULL;
              SELECT r.pk_value INTO v_ref_pk FROM stg_probe.rows r
               WHERE r.run_id = v_run_id AND r.table_name = v_fk_table
                 AND r.purpose = 'update' AND r.pk_column = v_fk_col;
              IF v_ref_pk IS NULL THEN
                RAISE EXCEPTION 'column % references %.%, which has no probe row in this run', a.attname, v_fk_table, v_fk_col;
              END IF;
              v_expr := quote_literal(v_ref_pk) || '::' || a.typ;
            ELSE
              IF a.attname = 'role' THEN
                v_lit := 'viewer';
              ELSE
                SELECT substring(pg_get_constraintdef(cc.oid) FROM '''([^'']+)''') INTO v_lit
                  FROM pg_constraint cc
                 WHERE cc.conrelid = v_rel AND cc.contype = 'c' AND cc.conkey = ARRAY[a.attnum]::int2[]
                   AND pg_get_constraintdef(cc.oid) ~ '(= ANY \(ARRAY\[|= ''[^'']+''::)'
                 LIMIT 1;
              END IF;

              IF v_lit IS NOT NULL THEN
                v_expr := quote_literal(v_lit) || '::' || a.typ;
              ELSIF a.typtype = 'e' THEN
                SELECT quote_literal(e.enumlabel) || '::' || a.typ INTO v_expr
                  FROM pg_enum e WHERE e.enumtypid = a.atttypid ORDER BY e.enumsortorder LIMIT 1;
              ELSIF a.typcategory = 'S' THEN
                v_lit := CASE WHEN a.atttypmod > 4 THEN left(v_marker, a.atttypmod - 4) ELSE v_marker END;
                v_expr := quote_literal(v_lit) || '::' || a.typ;
                IF v_marker_col IS NULL THEN v_marker_col := a.attname; v_marker_used := v_lit; END IF;
              ELSIF a.typname = 'uuid' THEN
                v_expr := 'gen_random_uuid()';
              ELSIF a.typcategory = 'N' THEN
                v_expr := '1::' || a.typ;
              ELSIF a.typname = 'bool' THEN
                v_expr := 'false';
              ELSIF a.typname = 'date' THEN
                v_expr := 'current_date';
              ELSIF a.typname IN ('timestamp', 'timestamptz') THEN
                v_expr := 'now()';
              ELSIF a.typname IN ('time', 'timetz') THEN
                v_expr := 'current_time';
              ELSIF a.typname IN ('json', 'jsonb') OR a.typcategory = 'A' THEN
                v_expr := quote_literal('{}') || '::' || a.typ;
              ELSE
                RAISE EXCEPTION 'no synthetic value for %.% (type %)', t, a.attname, a.typ;
              END IF;
            END IF;
            v_cols := v_cols || quote_ident(a.attname);
            v_vals := v_vals || v_expr;
          END LOOP;

          IF v_marker_col IS NULL THEN
            v_mc_name := NULL;
            SELECT at.attname, at.atttypmod, format_type(at.atttypid, at.atttypmod)
              INTO v_mc_name, v_mc_mod, v_mc_typ
              FROM pg_attribute at JOIN pg_type ty ON ty.oid = at.atttypid
             WHERE at.attrelid = v_rel AND at.attnum > 0 AND NOT at.attisdropped
               AND at.attidentity = '' AND at.attgenerated = '' AND ty.typcategory = 'S'
               AND NOT (quote_ident(at.attname) = ANY (v_cols))
               AND NOT EXISTS (SELECT 1 FROM pg_constraint cc
                                WHERE cc.conrelid = v_rel AND cc.contype IN ('c', 'f')
                                  AND at.attnum = ANY (cc.conkey))
             ORDER BY at.attnum LIMIT 1;
            IF v_mc_name IS NOT NULL THEN
              v_marker_used := CASE WHEN v_mc_mod > 4 THEN left(v_marker, v_mc_mod - 4) ELSE v_marker END;
              v_cols := v_cols || quote_ident(v_mc_name);
              v_vals := v_vals || (quote_literal(v_marker_used) || '::' || v_mc_typ);
              v_marker_col := v_mc_name;
            END IF;
          END IF;

          IF cardinality(v_cols) = 0 THEN
            v_sql := format('INSERT INTO public.%I AS t DEFAULT VALUES RETURNING t.%I::text, t.xmin::text, md5(to_jsonb(t)::text)',
                            t, v_pk);
          ELSE
            v_sql := format('INSERT INTO public.%I AS t (%s) VALUES (%s) RETURNING t.%I::text, t.xmin::text, md5(to_jsonb(t)::text)',
                            t, array_to_string(v_cols, ', '), array_to_string(v_vals, ', '), v_pk);
          END IF;
          EXECUTE v_sql INTO v_pkval, v_xmin, v_hash;

          v_seq := v_seq + 1;
          INSERT INTO stg_probe.rows (run_id, seq, table_name, purpose, pk_column, pk_value, company_ref,
                                      marker, marker_column, keep_row, seed_xmin, seed_hash)
          VALUES (v_run_id, v_seq, t, v_purpose, v_pk, v_pkval,
                  CASE WHEN v_company_used THEN v_company_ref END,
                  COALESCE(v_marker_used, v_marker), v_marker_col, false, v_xmin, v_hash);
          IF t = 'companies' AND v_purpose = 'parent' THEN v_parent := v_pkval::uuid; END IF;
          v_done := true;
        EXCEPTION WHEN OTHERS THEN
          v_state := SQLSTATE;
          v_err := SQLSTATE || ': ' || SQLERRM;
        END;
        EXIT WHEN v_done;
      END LOOP;

      IF NOT v_done THEN
        INSERT INTO stg_probe.failures VALUES (v_run_id, t, v_purpose, COALESCE(v_err, 'unknown error'));
      END IF;
    END LOOP;
  END LOOP;

  FOREACH t IN ARRAY v_tables LOOP
    IF to_regclass(format('public.%I', t)) IS NOT NULL THEN
      EXECUTE format('SELECT count(*) FROM public.%I', t) INTO n;
      INSERT INTO stg_probe.side_effects VALUES (
        v_run_id, t, (v_before ->> t)::bigint, n,
        (SELECT count(*) FROM stg_probe.rows r
          WHERE r.run_id = v_run_id AND r.table_name = t AND NOT r.keep_row));
    END IF;
  END LOOP;

  RAISE NOTICE 'Probe seed done for run %: % manifest row(s), % failure(s).', v_run_id,
    (SELECT count(*) FROM stg_probe.rows WHERE run_id = v_run_id),
    (SELECT count(*) FROM stg_probe.failures WHERE run_id = v_run_id);
END
$probe$;

COMMIT;

-- Result for the latest run. Export as CSV and pass it to staging_anon_tests.ps1 -ProbeCsv.
-- status FAILED rows are evidence of live-schema differences: keep them, do not hide them.
-- side_effect_rows > 0 means triggers created extra rows during seeding; those rows are
-- not in the manifest and cleanup will not delete them.
WITH latest AS (SELECT run_id FROM stg_probe.runs ORDER BY created_at DESC LIMIT 1)
SELECT r.run_id, r.table_name, r.purpose, r.pk_column, r.pk_value, r.company_ref,
       r.marker_column, r.keep_row, 'SEEDED' AS status, NULL::text AS error,
       s.rows_after - s.rows_before - s.probe_rows AS side_effect_rows
  FROM stg_probe.rows r JOIN latest USING (run_id)
  LEFT JOIN stg_probe.side_effects s USING (run_id, table_name)
UNION ALL
SELECT f.run_id, f.table_name, f.purpose, NULL, NULL, NULL, NULL, NULL, 'FAILED', f.error, NULL
  FROM stg_probe.failures f JOIN latest USING (run_id)
ORDER BY 2, 3;
