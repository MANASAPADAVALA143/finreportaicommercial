-- =====================================================================================
-- PHASE 1 APPLY  -- revoke anon UPDATE and DELETE on the 16 approved tables
-- =====================================================================================
-- Status : FOR REVIEW ONLY. NOT AUTHORISED FOR PRODUCTION. Test on staging first.
--
-- Exact scope
--   REVOKE UPDATE, DELETE ON the 16 tables FROM anon.
--   Nothing else: no INSERT or SELECT change, nothing for authenticated, no policy,
--   schema, function or data change.
--   anon INSERT on public.invoices is deliberately retained (public vendor upload portal).
--
-- Safety design
--   * One transaction. Any failed guard or post-condition raises an exception and the
--     whole change is rolled back. There is no half-applied state.
--   * Guards (abort before any change):
--       - role anon exists and all 16 tables exist in schema public
--       - the running role owns (or is a member of the owner of) every table
--       - PUBLIC holds no UPDATE/DELETE on any table. A revoke from anon cannot remove a
--         privilege inherited through PUBLIC, and revoking from PUBLIC would also strip
--         authenticated. If this guard fires, STOP and design a PUBLIC-aware variant.
--   * Post-conditions (abort and roll back if not true):
--       - anon has NO effective UPDATE or DELETE on any table, including privileges
--         inherited through other roles, and no column-level UPDATE grant
--       - the table ACL is IDENTICAL to before except for the removed anon UPDATE/DELETE
--         entries (so authenticated, service_role, the owner and every other entry,
--         including anon INSERT on invoices, are untouched)
--   * Idempotent: running it twice is harmless.
--
-- NOT changed by this script (remaining exposure after Phase 1)
--   * anon SELECT and anon INSERT on all 16 tables stay. The open "true" policies still let
--     anon READ goods_receipts, purchase_orders, grn_line_items, match_results,
--     company_members and company_settings, and anon INSERT into company_members and the
--     procurement tables is still allowed by policy.
--   * authenticated keeps every privilege. Any signed-in user (sign-up stays open) keeps
--     today's capabilities, including company_members writes. Phase 1 removes the
--     no-account UPDATE/DELETE surface only. Phases 2-3 close the rest.
--   * Future tables still receive default grants for anon (see pg_default_acl).
--
-- Run as the table owner (postgres in the Supabase SQL Editor), after phase1_precheck.sql.
-- =====================================================================================

BEGIN;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

DO $phase1$
DECLARE
  tbl_names text[] := ARRAY[
    'ap_audit_log','ap_intelligence','audit_log','companies','company_config',
    'company_members','company_settings','gl_accounts','goods_receipts','grn_line_items',
    'invoices','match_results','purchase_orders','training_uploads','vendor_profiles','vendors'
  ];
  -- Signature of the table ACL with the two entries being removed left out.
  -- $1 = table oid, $2 = anon role oid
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
  n_public   int;
  sig        text;
  before_sig jsonb := '{}'::jsonb;
BEGIN
  SELECT oid INTO anon_oid FROM pg_roles WHERE rolname = 'anon';
  IF anon_oid IS NULL THEN
    RAISE EXCEPTION 'PHASE 1 ABORTED: role anon does not exist';
  END IF;

  -- ---------------------------------------------------------------- guards
  FOREACH tn IN ARRAY tbl_names LOOP
    SELECT c.oid, c.relowner INTO rel, own
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE n.nspname = 'public' AND c.relname = tn AND c.relkind IN ('r', 'p');

    IF rel IS NULL THEN
      RAISE EXCEPTION 'PHASE 1 ABORTED: table public.% not found', tn;
    END IF;

    IF NOT pg_has_role(current_user, own, 'USAGE') THEN
      RAISE EXCEPTION 'PHASE 1 ABORTED: % cannot revoke on public.% (owner is %)',
        current_user, tn, pg_get_userbyid(own);
    END IF;

    SELECT count(*) INTO n_public
    FROM pg_class c
    CROSS JOIN LATERAL aclexplode(COALESCE(c.relacl, acldefault('r', c.relowner))) x
    WHERE c.oid = rel AND x.grantee = 0 AND x.privilege_type IN ('UPDATE', 'DELETE');
    IF n_public > 0 THEN
      RAISE EXCEPTION 'PHASE 1 ABORTED: PUBLIC holds UPDATE/DELETE on public.%. A revoke from anon would not remove it, and revoking from PUBLIC would also strip authenticated. Stop and design a PUBLIC-aware variant.', tn;
    END IF;

    EXECUTE sig_sql INTO sig USING rel, anon_oid;
    before_sig := before_sig || jsonb_build_object(tn, sig);
  END LOOP;

  -- ---------------------------------------------------------------- the approved change
  FOREACH tn IN ARRAY tbl_names LOOP
    EXECUTE format('REVOKE UPDATE, DELETE ON TABLE public.%I FROM anon', tn);
  END LOOP;

  -- ---------------------------------------------------------------- post-conditions
  FOREACH tn IN ARRAY tbl_names LOOP
    rel := format('public.%I', tn)::regclass::oid;

    IF has_table_privilege('anon', rel, 'UPDATE') OR has_table_privilege('anon', rel, 'DELETE') THEN
      RAISE EXCEPTION 'PHASE 1 ABORTED: anon still has an effective UPDATE or DELETE on public.% (inherited through another role?)', tn;
    END IF;

    IF has_any_column_privilege('anon', rel, 'UPDATE') THEN
      RAISE EXCEPTION 'PHASE 1 ABORTED: anon still has a column-level UPDATE grant on public.%', tn;
    END IF;

    EXECUTE sig_sql INTO sig USING rel, anon_oid;
    IF sig IS DISTINCT FROM (before_sig ->> tn) THEN
      RAISE EXCEPTION 'PHASE 1 ABORTED: the ACL of public.% changed beyond the anon UPDATE/DELETE entries', tn;
    END IF;
  END LOOP;

  IF NOT has_table_privilege('anon', 'public.invoices'::regclass, 'INSERT') THEN
    RAISE WARNING 'anon INSERT on public.invoices is not present (it was not removed by this script); the public vendor portal would not work';
  END IF;

  RAISE NOTICE 'PHASE 1 applied: anon UPDATE and DELETE revoked on % tables; every other ACL entry unchanged', array_length(tbl_names, 1);
END
$phase1$;

COMMIT;
