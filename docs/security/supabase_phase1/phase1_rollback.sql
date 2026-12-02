-- =====================================================================================
-- PHASE 1 ROLLBACK  -- restore exactly the two privileges that phase1_apply.sql revoked
-- =====================================================================================
-- Status : FOR REVIEW ONLY. NOT AUTHORISED FOR PRODUCTION.
--
-- What it restores
--   GRANT UPDATE, DELETE ON the 16 tables TO anon -- and nothing else. No ALL, no
--   SELECT/INSERT, no authenticated, no grant option, nothing for PUBLIC.
--
-- WHEN THIS FILE IS EXACT (read before running)
--   The static GRANTs below reproduce the previous state only if the precheck recorded,
--   for ALL 16 tables:   matches_manifest = true
--   i.e. anon held UPDATE and DELETE as DIRECT grants, WITHOUT grant option, and PUBLIC
--   held neither. If any precheck row had matches_manifest = false, DO NOT use this file.
--   Run the restore_sql column from the saved precheck output instead: it is generated
--   from the actual ACL (including grant options) before anything is changed.
--
-- Safety design
--   * One transaction; any failed guard or post-condition rolls everything back.
--   * Post-condition: the table ACL is IDENTICAL to the state after phase1_apply.sql plus
--     exactly the two anon entries (UPDATE, DELETE, no grant option). Nothing else moves.
--   * Idempotent.
--
-- Run as the table owner (postgres in the Supabase SQL Editor).
-- =====================================================================================

BEGIN;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

DO $phase1_rb$
DECLARE
  tbl_names text[] := ARRAY[
    'ap_audit_log','ap_intelligence','audit_log','companies','company_config',
    'company_members','company_settings','gl_accounts','goods_receipts','grn_line_items',
    'invoices','match_results','purchase_orders','training_uploads','vendor_profiles','vendors'
  ];
  -- ACL signature with the anon UPDATE/DELETE entries left out. $1 = table oid, $2 = anon oid
  sig_sql text := $q$
    SELECT COALESCE(string_agg(
             x.grantee::text || ':' || x.privilege_type || ':' || x.is_grantable::text || ':' || x.grantor::text,
             ',' ORDER BY x.grantee, x.privilege_type, x.grantor), '')
    FROM pg_class c
    CROSS JOIN LATERAL aclexplode(COALESCE(c.relacl, acldefault('r', c.relowner))) x
    WHERE c.oid = $1
      AND NOT (x.grantee = $2 AND x.privilege_type IN ('UPDATE', 'DELETE'))
  $q$;
  tn         text;
  rel        oid;
  own        oid;
  anon_oid   oid;
  sig        text;
  n_exact    int;
  before_sig jsonb := '{}'::jsonb;
BEGIN
  SELECT oid INTO anon_oid FROM pg_roles WHERE rolname = 'anon';
  IF anon_oid IS NULL THEN
    RAISE EXCEPTION 'ROLLBACK ABORTED: role anon does not exist';
  END IF;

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
    EXECUTE format('GRANT UPDATE, DELETE ON TABLE public.%I TO anon', tn);
  END LOOP;

  -- ---------------------------------------------------------------- post-conditions
  FOREACH tn IN ARRAY tbl_names LOOP
    rel := format('public.%I', tn)::regclass::oid;

    IF NOT (has_table_privilege('anon', rel, 'UPDATE') AND has_table_privilege('anon', rel, 'DELETE')) THEN
      RAISE EXCEPTION 'ROLLBACK ABORTED: anon is missing UPDATE or DELETE on public.% after the grant', tn;
    END IF;

    -- exactly two direct, non-grantable entries for anon
    SELECT count(*) INTO n_exact
    FROM pg_class c
    CROSS JOIN LATERAL aclexplode(COALESCE(c.relacl, acldefault('r', c.relowner))) x
    WHERE c.oid = rel AND x.grantee = anon_oid
      AND x.privilege_type IN ('UPDATE', 'DELETE') AND NOT x.is_grantable;
    IF n_exact <> 2 THEN
      RAISE EXCEPTION 'ROLLBACK ABORTED: public.% does not have exactly the two expected anon entries', tn;
    END IF;

    EXECUTE sig_sql INTO sig USING rel, anon_oid;
    IF sig IS DISTINCT FROM (before_sig ->> tn) THEN
      RAISE EXCEPTION 'ROLLBACK ABORTED: the ACL of public.% changed beyond the anon UPDATE/DELETE entries', tn;
    END IF;
  END LOOP;

  RAISE NOTICE 'PHASE 1 rolled back: anon UPDATE and DELETE restored on % tables', array_length(tbl_names, 1);
END
$phase1_rb$;

COMMIT;
