-- ============================================================================
-- STAGING ONLY. READ ONLY. staging_baseline.sql
-- Pre-revocation baseline for the Phase 1 / 1b staging tests.
--
-- Status: DRAFT FOR REVIEW. Not executed anywhere.
-- Run each block SEPARATELY (the SQL Editor shows only the last statement's
-- result). Save each result as CSV and keep it as evidence.
-- Run Block 1 at three points: (a) after seed, before any test;
-- (b) after the "before" anonymous API run and cleanup;
-- (c) after every later API run. Row counts must return to the baseline
-- when no write got through.
-- ============================================================================


-- ============================================================================
-- BLOCK 1 - row counts and anon grants for the 16 in-scope tables
-- Expected at baseline (restored schema, nothing applied yet):
--   anon_insert/update/delete = true for all 16; row_count = 0 (or seed only).
-- ============================================================================
BEGIN READ ONLY;

SELECT t.tbl                                                          AS table_name,
       to_regclass('public.' || quote_ident(t.tbl)) IS NOT NULL       AS table_exists,
       CASE WHEN to_regclass('public.' || quote_ident(t.tbl)) IS NULL THEN NULL ELSE
         (xpath('/row/c/text()',
                query_to_xml(format('SELECT count(*) AS c FROM public.%I', t.tbl), false, true, '')))[1]::text::bigint
       END                                                             AS row_count,
       CASE WHEN to_regclass('public.' || quote_ident(t.tbl)) IS NULL THEN NULL
            ELSE has_table_privilege('anon', 'public.' || quote_ident(t.tbl), 'INSERT') END AS anon_insert,
       CASE WHEN to_regclass('public.' || quote_ident(t.tbl)) IS NULL THEN NULL
            ELSE has_table_privilege('anon', 'public.' || quote_ident(t.tbl), 'UPDATE') END AS anon_update,
       CASE WHEN to_regclass('public.' || quote_ident(t.tbl)) IS NULL THEN NULL
            ELSE has_table_privilege('anon', 'public.' || quote_ident(t.tbl), 'DELETE') END AS anon_delete,
       CASE WHEN to_regclass('public.' || quote_ident(t.tbl)) IS NULL THEN NULL
            ELSE has_table_privilege('authenticated', 'public.' || quote_ident(t.tbl), 'INSERT') END AS auth_insert,
       CASE WHEN to_regclass('public.' || quote_ident(t.tbl)) IS NULL THEN NULL
            ELSE has_table_privilege('authenticated', 'public.' || quote_ident(t.tbl), 'UPDATE') END AS auth_update,
       CASE WHEN to_regclass('public.' || quote_ident(t.tbl)) IS NULL THEN NULL
            ELSE has_table_privilege('authenticated', 'public.' || quote_ident(t.tbl), 'DELETE') END AS auth_delete
FROM unnest(ARRAY[
  'ap_audit_log','ap_intelligence','audit_log','companies','company_config',
  'company_members','company_settings','gl_accounts','goods_receipts',
  'grn_line_items','invoices','match_results','purchase_orders',
  'training_uploads','vendor_profiles','vendors'
]) AS t(tbl)
ORDER BY t.tbl;

ROLLBACK;


-- ============================================================================
-- BLOCK 2a - fallback company as an ANONYMOUS caller
-- Expected: company_id equals the my-company id from the seed result.
-- ============================================================================
BEGIN READ ONLY;
SET LOCAL ROLE anon;
SELECT public.get_effective_company_id() AS anon_effective_company_id,
       (SELECT id FROM public.companies WHERE slug = 'my-company') AS my_company_id;
ROLLBACK;


-- ============================================================================
-- BLOCK 2b - effective company for test account A (member of stg-tenant-b)
-- Paste account A's auth.users id in BOTH places marked <ACCOUNT_A_ID>.
-- Expected: effective company = stg-tenant-b; is_super_admin = false.
-- ============================================================================
BEGIN READ ONLY;
SELECT set_config('request.jwt.claims',
                  json_build_object('sub', '<ACCOUNT_A_ID>', 'role', 'authenticated')::text, true);
SET LOCAL ROLE authenticated;
SELECT public.get_effective_company_id()                                        AS effective_company_id,
       (SELECT slug FROM public.companies WHERE id = public.get_effective_company_id()) AS effective_slug,
       public.is_super_admin()                                                  AS is_super_admin;
ROLLBACK;


-- ============================================================================
-- BLOCK 2c - effective company for test account B (NO membership)
-- Paste account B's auth.users id where marked <ACCOUNT_B_ID>.
-- Expected: effective company = my-company (the fallback); is_super_admin = false.
-- This is the behaviour a later phase will remove; Phase 1/1b must not change it.
-- ============================================================================
BEGIN READ ONLY;
SELECT set_config('request.jwt.claims',
                  json_build_object('sub', '<ACCOUNT_B_ID>', 'role', 'authenticated')::text, true);
SET LOCAL ROLE authenticated;
SELECT public.get_effective_company_id()                                        AS effective_company_id,
       (SELECT slug FROM public.companies WHERE id = public.get_effective_company_id()) AS effective_slug,
       public.is_super_admin()                                                  AS is_super_admin;
ROLLBACK;
