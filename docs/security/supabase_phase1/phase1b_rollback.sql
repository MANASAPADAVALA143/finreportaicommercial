-- =====================================================================================
-- PHASE 1b ROLLBACK -- restore exactly the one privilege that phase1b_apply.sql revoked
-- =====================================================================================
-- Status : FOR REVIEW ONLY. NOT AUTHORISED FOR PRODUCTION.
--
-- What it restores
--   GRANT INSERT ON the 15 tables TO anon -- and nothing else. No ALL, no SELECT/UPDATE/
--   DELETE, no authenticated, no grant option, nothing for PUBLIC, nothing on invoices.
--
-- WHEN THIS FILE IS EXACT (read before running)
--   The static GRANTs reproduce the previous state only if phase1b_precheck.sql recorded,
--   for ALL 15 tables:   matches_manifest = true
--   (anon held INSERT as a DIRECT grant, WITHOUT grant option, PUBLIC held none, and nothing
--   was inherited through another role). If any row was false, DO NOT use this file. Run the
--   restore_sql column from the saved precheck output instead (generated from the real ACL).
--
-- Safety design
--   * One transaction; any failed guard or post-condition rolls everything back.
--   * Post-condition: each table has exactly one direct, non-grantable anon INSERT entry and
--     every other ACL entry is identical to before; the ACL of public.invoices is unchanged.
--   * Idempotent.
--
-- Run as the table owner (postgres in the Supabase SQL Editor).
-- =====================================================================================

BEGIN;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

DO $phase1b_rb$
DECLARE
  tbl_names text[] := ARRAY[
    'ap_audit_log','ap_intelligence','audit_log','companies','company_config','company_members',
    'company_settings','gl_accounts','goods_receipts','grn_line_items','match_results',
    'purchase_orders','training_uploads','vendor_profiles','vendors'
  ];
  sig_sql text := $q$
    SELECT COALESCE(string_agg(
             x.grantee::text || ':' || x.privilege_type || ':' || x.is_grantable::text || ':' || x.grantor::text,
             ',' ORDER BY x.grantee, x.privilege_type, x.grantor), '')
    FROM pg_class c
    CROSS JOIN LATERAL aclexplode(COALESCE(c.relacl, acldefault('r', c.relowner))) x
    WHERE c.oid = $1
      AND NOT (x.grantee = $2 AND x.privilege_type = 'INSERT')
  $q$;
  full_sig_sql text := $q$
    SELECT COALESCE(string_agg(
             x.grantee::text || ':' || x.privilege_type || ':' || x.is_grantable::text || ':' || x.grantor::text,
             ',' ORDER BY x.grantee, x.privilege_type, x.grantor), '')
    FROM pg_class c
    CROSS JOIN LATERAL aclexplode(COALESCE(c.relacl, acldefault('r', c.relowner))) x
    WHERE c.oid = $1
  $q$;
  tn         text;
  rel        oid;
  own        oid;
  anon_oid   oid;
  sig        text;
  n_exact    int;
  before_sig jsonb := '{}'::jsonb;
  inv_oid    oid;
  inv_before text;
BEGIN
  SELECT oid INTO anon_oid FROM pg_roles WHERE rolname = 'anon';
  IF anon_oid IS NULL THEN
    RAISE EXCEPTION 'ROLLBACK ABORTED: role anon does not exist';
  END IF;

  SELECT c.oid INTO inv_oid
  FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
  WHERE n.nspname = 'public' AND c.relname = 'invoices' AND c.relkind IN ('r', 'p');
  IF inv_oid IS NULL THEN
    RAISE EXCEPTION 'ROLLBACK ABORTED: table public.invoices not found';
  END IF;
  EXECUTE full_sig_sql INTO inv_before USING inv_oid;

  -- ---------------------------------------------------------------- guards
  FOREACH tn IN ARRAY tbl_names LOOP
    SELECT c.oid, c.relowner INTO rel, own
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE n.nspname = 'public' AND c.relname = tn AND c.relkind IN ('r', 'p');

    IF rel IS NULL THEN
      RAISE EXCEPTION 'ROLLBACK ABORTED: table public.% not found', tn;
    END IF;
    IF NOT pg_has_role(current_user, own, 'USAGE') THEN
      RAISE EXCEPTION 'ROLLBACK ABORTED: % cannot grant on public.% (owner is %)',
        current_user, tn, pg_get_userbyid(own);
    END IF;

    EXECUTE sig_sql INTO sig USING rel, anon_oid;
    before_sig := before_sig || jsonb_build_object(tn, sig);
  END LOOP;

  -- ---------------------------------------------------------------- restore
  FOREACH tn IN ARRAY tbl_names LOOP
    EXECUTE format('GRANT INSERT ON TABLE public.%I TO anon', tn);
  END LOOP;

  -- ---------------------------------------------------------------- post-conditions
  FOREACH tn IN ARRAY tbl_names LOOP
    rel := format('public.%I', tn)::regclass::oid;

    IF NOT has_table_privilege('anon', rel, 'INSERT') THEN
      RAISE EXCEPTION 'ROLLBACK ABORTED: anon is missing INSERT on public.% after the grant', tn;
    END IF;

    SELECT count(*) INTO n_exact
    FROM pg_class c
    CROSS JOIN LATERAL aclexplode(COALESCE(c.relacl, acldefault('r', c.relowner))) x
    WHERE c.oid = rel AND x.grantee = anon_oid
      AND x.privilege_type = 'INSERT' AND NOT x.is_grantable;
    IF n_exact <> 1 THEN
      RAISE EXCEPTION 'ROLLBACK ABORTED: public.% does not have exactly one direct, non-grantable anon INSERT entry', tn;
    END IF;

    EXECUTE sig_sql INTO sig USING rel, anon_oid;
    IF sig IS DISTINCT FROM (before_sig ->> tn) THEN
      RAISE EXCEPTION 'ROLLBACK ABORTED: the ACL of public.% changed beyond the anon INSERT entry', tn;
    END IF;
  END LOOP;

  EXECUTE full_sig_sql INTO sig USING inv_oid;
  IF sig IS DISTINCT FROM inv_before THEN
    RAISE EXCEPTION 'ROLLBACK ABORTED: the ACL of public.invoices changed, and it must not';
  END IF;

  RAISE NOTICE 'PHASE 1b rolled back: anon INSERT restored on % tables', array_length(tbl_names, 1);
END
$phase1b_rb$;

COMMIT;
