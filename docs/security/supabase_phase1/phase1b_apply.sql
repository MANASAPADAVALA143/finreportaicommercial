-- =====================================================================================
-- PHASE 1b APPLY -- revoke anon INSERT on the 15 non-invoice tables
-- =====================================================================================
-- Status : FOR REVIEW ONLY. NOT AUTHORISED FOR PRODUCTION. Test on staging first.
--          Apply only after Phase 1 is verified and the API-log check in
--          phase1b_precheck.sql BLOCK 3 shows no legitimate anonymous POST traffic.
--
-- Exact scope
--   REVOKE INSERT ON the 15 tables FROM anon:
--     ap_audit_log, ap_intelligence, audit_log, companies, company_config, company_members,
--     company_settings, gl_accounts, goods_receipts, grn_line_items, match_results,
--     purchase_orders, training_uploads, vendor_profiles, vendors
--   Nothing else. public.invoices is NOT touched: anon INSERT stays (vendor upload portal).
--   No SELECT/UPDATE/DELETE change, nothing for authenticated, no policy, schema, function
--   or data change.
--
-- Safety design (same as Phase 1)
--   * One transaction; any failed guard or post-condition aborts and rolls everything back.
--   * Guards: anon exists; all 15 tables exist; running role owns every table; PUBLIC holds
--     no INSERT (a revoke from anon cannot remove an inherited PUBLIC privilege, and revoking
--     from PUBLIC would also strip authenticated).
--   * Post-conditions: anon has no effective INSERT (including through other roles) and no
--     column-level INSERT; every table ACL is identical to before except the removed anon
--     INSERT entry; the ACL of public.invoices is completely unchanged.
--   * Idempotent.
--
-- Known cost: any anonymous session (for example an account whose Supabase session mirror
-- failed) can no longer insert POs, GRNs, match results, audit rows, GL accounts, settings,
-- config or memberships. Logged-in (authenticated) sessions are unaffected.
--
-- Run as the table owner (postgres in the Supabase SQL Editor).
-- =====================================================================================

BEGIN;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

DO $phase1b$
DECLARE
  tbl_names text[] := ARRAY[
    'ap_audit_log','ap_intelligence','audit_log','companies','company_config','company_members',
    'company_settings','gl_accounts','goods_receipts','grn_line_items','match_results',
    'purchase_orders','training_uploads','vendor_profiles','vendors'
  ];
  -- ACL signature without the anon INSERT entry. $1 = table oid, $2 = anon role oid
  sig_sql text := $q$
    SELECT COALESCE(string_agg(
             x.grantee::text || ':' || x.privilege_type || ':' || x.is_grantable::text || ':' || x.grantor::text,
             ',' ORDER BY x.grantee, x.privilege_type, x.grantor), '')
    FROM pg_class c
    CROSS JOIN LATERAL aclexplode(COALESCE(c.relacl, acldefault('r', c.relowner))) x
    WHERE c.oid = $1
      AND NOT (x.grantee = $2 AND x.privilege_type = 'INSERT')
  $q$;
  -- Complete ACL signature (used for public.invoices, which must not change at all)
  full_sig_sql text := $q$
    SELECT COALESCE(string_agg(
             x.grantee::text || ':' || x.privilege_type || ':' || x.is_grantable::text || ':' || x.grantor::text,
             ',' ORDER BY x.grantee, x.privilege_type, x.grantor), '')
    FROM pg_class c
    CROSS JOIN LATERAL aclexplode(COALESCE(c.relacl, acldefault('r', c.relowner))) x
    WHERE c.oid = $1
  $q$;
  tn           text;
  rel          oid;
  own          oid;
  anon_oid     oid;
  n_public     int;
  sig          text;
  before_sig   jsonb := '{}'::jsonb;
  inv_oid      oid;
  inv_before   text;
BEGIN
  SELECT oid INTO anon_oid FROM pg_roles WHERE rolname = 'anon';
  IF anon_oid IS NULL THEN
    RAISE EXCEPTION 'PHASE 1b ABORTED: role anon does not exist';
  END IF;

  SELECT c.oid INTO inv_oid
  FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
  WHERE n.nspname = 'public' AND c.relname = 'invoices' AND c.relkind IN ('r', 'p');
  IF inv_oid IS NULL THEN
    RAISE EXCEPTION 'PHASE 1b ABORTED: table public.invoices not found';
  END IF;
  EXECUTE full_sig_sql INTO inv_before USING inv_oid;

  -- ---------------------------------------------------------------- guards
  FOREACH tn IN ARRAY tbl_names LOOP
    SELECT c.oid, c.relowner INTO rel, own
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE n.nspname = 'public' AND c.relname = tn AND c.relkind IN ('r', 'p');

    IF rel IS NULL THEN
      RAISE EXCEPTION 'PHASE 1b ABORTED: table public.% not found', tn;
    END IF;
    IF NOT pg_has_role(current_user, own, 'USAGE') THEN
      RAISE EXCEPTION 'PHASE 1b ABORTED: % cannot revoke on public.% (owner is %)',
        current_user, tn, pg_get_userbyid(own);
    END IF;

    SELECT count(*) INTO n_public
    FROM pg_class c
    CROSS JOIN LATERAL aclexplode(COALESCE(c.relacl, acldefault('r', c.relowner))) x
    WHERE c.oid = rel AND x.grantee = 0 AND x.privilege_type = 'INSERT';
    IF n_public > 0 THEN
      RAISE EXCEPTION 'PHASE 1b ABORTED: PUBLIC holds INSERT on public.%. A revoke from anon would not remove it, and revoking from PUBLIC would also strip authenticated. Stop and design a PUBLIC-aware variant.', tn;
    END IF;

    EXECUTE sig_sql INTO sig USING rel, anon_oid;
    before_sig := before_sig || jsonb_build_object(tn, sig);
  END LOOP;

  -- ---------------------------------------------------------------- the approved change
  FOREACH tn IN ARRAY tbl_names LOOP
    EXECUTE format('REVOKE INSERT ON TABLE public.%I FROM anon', tn);
  END LOOP;

  -- ---------------------------------------------------------------- post-conditions
  FOREACH tn IN ARRAY tbl_names LOOP
    rel := format('public.%I', tn)::regclass::oid;

    IF has_table_privilege('anon', rel, 'INSERT') THEN
      RAISE EXCEPTION 'PHASE 1b ABORTED: anon still has an effective INSERT on public.% (inherited through another role?)', tn;
    END IF;
    IF has_any_column_privilege('anon', rel, 'INSERT') THEN
      RAISE EXCEPTION 'PHASE 1b ABORTED: anon still has a column-level INSERT grant on public.%', tn;
    END IF;

    EXECUTE sig_sql INTO sig USING rel, anon_oid;
    IF sig IS DISTINCT FROM (before_sig ->> tn) THEN
      RAISE EXCEPTION 'PHASE 1b ABORTED: the ACL of public.% changed beyond the anon INSERT entry', tn;
    END IF;
  END LOOP;

  EXECUTE full_sig_sql INTO sig USING inv_oid;
  IF sig IS DISTINCT FROM inv_before THEN
    RAISE EXCEPTION 'PHASE 1b ABORTED: the ACL of public.invoices changed, and it must not';
  END IF;

  RAISE NOTICE 'PHASE 1b applied: anon INSERT revoked on % tables; public.invoices and every other ACL entry unchanged', array_length(tbl_names, 1);
END
$phase1b$;

COMMIT;
