-- =====================================================================================
-- PHASE 1b PRECHECK  (READ ONLY) -- anon INSERT on the 15 non-invoice tables
-- =====================================================================================
-- Status : FOR REVIEW. Not authorised for production. Apply only AFTER the API-log check
--          in BLOCK 3 shows no legitimate anonymous POST traffic to these tables, and
--          only after Phase 1 has been verified.
--
-- Scope  : the 15 Phase 1 tables except public.invoices (anon INSERT on invoices stays,
--          the public vendor upload portal depends on it):
--   ap_audit_log, ap_intelligence, audit_log, companies, company_config, company_members,
--   company_settings, gl_accounts, goods_receipts, grn_line_items, match_results,
--   purchase_orders, training_uploads, vendor_profiles, vendors
--
-- Run each numbered block SEPARATELY (the SQL Editor shows only the last statement's
-- result). Save the CSVs: they are the "before" evidence, and BLOCK 1's restore_sql
-- column is the authoritative, generated rollback.
--
-- GO / NO-GO for the apply script:
--   * table_exists = true and can_revoke = true for all 15 rows
--   * public_ins = false and anon_ins_via_other_roles = false for all 15 rows
--   * matches_manifest = true for all 15 rows -> phase1b_rollback.sql is exact.
--       If any row is false, do NOT use phase1b_rollback.sql; use the restore_sql column.
-- =====================================================================================


-- ----------------------------------------------------------------------------------
-- BLOCK 1 : privilege matrix
-- ----------------------------------------------------------------------------------
BEGIN READ ONLY;
WITH want(table_name) AS (
  VALUES ('ap_audit_log'),('ap_intelligence'),('audit_log'),('companies'),('company_config'),
         ('company_members'),('company_settings'),('gl_accounts'),('goods_receipts'),
         ('grn_line_items'),('match_results'),('purchase_orders'),('training_uploads'),
         ('vendor_profiles'),('vendors')
),
r AS (
  SELECT (SELECT oid FROM pg_roles WHERE rolname = 'anon') AS anon_oid
),
t AS (
  SELECT w.table_name, c.oid, c.relowner, c.relrowsecurity, c.relacl
  FROM want w
  LEFT JOIN (pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace AND n.nspname = 'public')
         ON c.relname = w.table_name AND c.relkind IN ('r', 'p')
),
acl AS (
  SELECT t.table_name, x.grantee, x.privilege_type, x.is_grantable
  FROM t
  CROSS JOIN LATERAL aclexplode(COALESCE(t.relacl, acldefault('r', t.relowner))) x
  WHERE t.oid IS NOT NULL
)
SELECT
  t.table_name,
  (t.oid IS NOT NULL)                                              AS table_exists,
  pg_get_userbyid(t.relowner)                                      AS owner,
  current_user                                                     AS running_as,
  COALESCE(pg_has_role(current_user, t.relowner, 'USAGE'), false)  AS can_revoke,
  t.relrowsecurity                                                 AS rls_enabled,
  has_table_privilege('anon', t.oid, 'INSERT')                     AS anon_ins_effective,
  COALESCE(g.anon_ins_direct, false)                               AS anon_ins_direct,
  COALESCE(g.anon_ins_grantopt, false)                             AS anon_ins_grant_option,
  COALESCE(g.public_ins, false)                                    AS public_ins,
  COALESCE(h.ins_via_roles, false)                                 AS anon_ins_via_other_roles,
  (COALESCE(has_any_column_privilege('anon', t.oid, 'INSERT'), false)
     AND NOT COALESCE(has_table_privilege('anon', t.oid, 'INSERT'), false))
                                                                   AS anon_ins_column_level_only,
  has_table_privilege('authenticated', t.oid, 'INSERT')            AS auth_ins_effective,
  -- informational: Phase 1 state (expect false once Phase 1 is applied)
  has_table_privilege('anon', t.oid, 'UPDATE')                     AS anon_upd_effective,
  has_table_privilege('anon', t.oid, 'DELETE')                     AS anon_del_effective,
  (COALESCE(g.anon_ins_direct, false) AND NOT COALESCE(g.anon_ins_grantopt, false)
     AND NOT COALESCE(g.public_ins, false) AND NOT COALESCE(h.ins_via_roles, false))
                                                                   AS matches_manifest,
  CASE WHEN g.anon_ins_direct THEN
    format('GRANT INSERT ON TABLE public.%I TO anon%s;', t.table_name,
           CASE WHEN g.anon_ins_grantopt THEN ' WITH GRANT OPTION' ELSE '' END)
  END                                                              AS restore_sql,
  t.relacl::text                                                   AS raw_relacl
FROM t
LEFT JOIN LATERAL (
  SELECT
    bool_or(a.grantee = r.anon_oid AND a.privilege_type = 'INSERT')                      AS anon_ins_direct,
    bool_or(a.grantee = r.anon_oid AND a.privilege_type = 'INSERT' AND a.is_grantable)   AS anon_ins_grantopt,
    bool_or(a.grantee = 0 AND a.privilege_type = 'INSERT')                               AS public_ins
  FROM acl a CROSS JOIN r
  WHERE a.table_name = t.table_name
) g ON true
LEFT JOIN LATERAL (
  SELECT bool_or(has_table_privilege(rr.oid, t.oid, 'INSERT')) AS ins_via_roles
  FROM pg_roles rr
  WHERE rr.rolname <> 'anon' AND pg_has_role('anon', rr.oid, 'USAGE')
) h ON true
ORDER BY t.table_name;
ROLLBACK;


-- ----------------------------------------------------------------------------------
-- BLOCK 2 : policies that currently allow an anonymous INSERT on these tables
--           (this is what the revoke blocks; review each with_check)
-- ----------------------------------------------------------------------------------
BEGIN READ ONLY;
SELECT tablename, policyname, cmd, qual, with_check
FROM pg_policies
WHERE schemaname = 'public'
  AND tablename IN ('ap_audit_log','ap_intelligence','audit_log','companies','company_config',
    'company_members','company_settings','gl_accounts','goods_receipts','grn_line_items',
    'match_results','purchase_orders','training_uploads','vendor_profiles','vendors')
  AND cmd IN ('INSERT', 'ALL')
  AND ('anon' = ANY(roles) OR 'public' = ANY(roles))
ORDER BY tablename, policyname;
ROLLBACK;


-- ----------------------------------------------------------------------------------
-- BLOCK 3 : NOT SQL -- measure real anonymous INSERT usage BEFORE applying 1b
-- ----------------------------------------------------------------------------------
-- Phase 1b is riskier than Phase 1. These client paths insert into the in-scope tables
-- and run as anon whenever the Supabase session mirror failed (see AuthContext.tsx):
--   purchase_orders ........ PurchaseOrders.tsx (PO create, PO import)
--   goods_receipts / grn_line_items ... GoodsReceipts.tsx, threeWayMatchService.ts (GRN import)
--   match_results .......... threeWayMatchService.ts
--   audit_log .............. auditService.ts logAction (fire-and-forget)
--   gl_accounts ............ InvoiceDetailModal.tsx, accountingStandardService.ts, glAccountsStore.ts
--   company_config / company_settings ... Onboarding.tsx, Settings.tsx, companyService.ts
--   company_members ........ companyService.ts (owner auto-link, invites)
--
-- Supabase Dashboard -> Logs -> API Edge Logs, last 7 days (Pro plan retention):
--   filter method = POST and path containing one of the 15 table names; look at the JWT
--   role of each request. Every request whose role is "anon" is a workflow that 1b will
--   break. Record the count per table. Zero anon POSTs to these tables = safe to proceed.
-- (Log field names vary by dashboard version, so this is a manual step on purpose.)
