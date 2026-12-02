-- =====================================================================================
-- PHASE 1 PRECHECK  (READ ONLY)  -- Supabase anon write-privilege containment
-- =====================================================================================
-- Status : FOR REVIEW. Do not run in production until the package is approved.
-- Purpose: record the CURRENT effective grants on the 16 in-scope tables, split into
--          direct grants to anon, grants inherited through PUBLIC, and grants inherited
--          through other roles. A REVOKE ... FROM anon removes ONLY direct grants, so any
--          inherited privilege must be known before the apply script runs.
--
-- How to run (Supabase SQL Editor): run each numbered block SEPARATELY. The editor shows
-- only the result of the last statement. Each block is wrapped in a READ ONLY transaction
-- and rolled back, so nothing can be written.
--
-- Save the CSV export of BLOCK 1 and BLOCK 2. They are the "before" evidence, and BLOCK 1's
-- restore_sql column is the authoritative, generated rollback for exactly what was granted.
--
-- In-scope tables (16): ap_audit_log, ap_intelligence, audit_log, companies, company_config,
--   company_members, company_settings, gl_accounts, goods_receipts, grn_line_items,
--   invoices, match_results, purchase_orders, training_uploads, vendor_profiles, vendors
--
-- GO / NO-GO for the apply script:
--   * table_exists            = true for all 16 rows
--   * can_revoke              = true for all 16 rows (run as the table owner, e.g. postgres)
--   * public_upd / public_del = false for all 16 rows (otherwise STOP: see the note in apply)
--   * anon_*_via_other_roles  = false for all 16 rows (otherwise STOP)
--   * matches_manifest        = true for all 16 rows  -> phase1_rollback.sql is exact.
--       If any row is false, do NOT use phase1_rollback.sql; use the restore_sql column.
-- =====================================================================================


-- ----------------------------------------------------------------------------------
-- BLOCK 1 : privilege matrix for the 16 tables
-- ----------------------------------------------------------------------------------
BEGIN READ ONLY;
WITH want(table_name) AS (
  VALUES ('ap_audit_log'),('ap_intelligence'),('audit_log'),('companies'),('company_config'),
         ('company_members'),('company_settings'),('gl_accounts'),('goods_receipts'),
         ('grn_line_items'),('invoices'),('match_results'),('purchase_orders'),
         ('training_uploads'),('vendor_profiles'),('vendors')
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
  -- what anon can really do today (direct + PUBLIC + inherited)
  has_table_privilege('anon', t.oid, 'INSERT')                     AS anon_ins_effective,
  has_table_privilege('anon', t.oid, 'UPDATE')                     AS anon_upd_effective,
  has_table_privilege('anon', t.oid, 'DELETE')                     AS anon_del_effective,
  -- explicit entries for anon in the table ACL (what REVOKE FROM anon can remove)
  COALESCE(g.anon_ins_direct, false)                               AS anon_ins_direct,
  COALESCE(g.anon_upd_direct, false)                               AS anon_upd_direct,
  COALESCE(g.anon_del_direct, false)                               AS anon_del_direct,
  COALESCE(g.anon_upd_grantopt, false)                             AS anon_upd_grant_option,
  COALESCE(g.anon_del_grantopt, false)                             AS anon_del_grant_option,
  -- entries granted to PUBLIC (inherited by anon AND authenticated)
  COALESCE(g.public_ins, false)                                    AS public_ins,
  COALESCE(g.public_upd, false)                                    AS public_upd,
  COALESCE(g.public_del, false)                                    AS public_del,
  -- inherited through membership of another role (true even if anon ALSO has a direct grant)
  COALESCE(h.upd_via_roles, false)                                 AS anon_upd_via_other_roles,
  COALESCE(h.del_via_roles, false)                                 AS anon_del_via_other_roles,
  -- column-level UPDATE only (not visible to has_table_privilege)
  (COALESCE(has_any_column_privilege('anon', t.oid, 'UPDATE'), false)
     AND NOT COALESCE(has_table_privilege('anon', t.oid, 'UPDATE'), false))
                                                                   AS anon_upd_column_level_only,
  -- authenticated must stay exactly as it is
  has_table_privilege('authenticated', t.oid, 'INSERT')            AS auth_ins_effective,
  has_table_privilege('authenticated', t.oid, 'UPDATE')            AS auth_upd_effective,
  has_table_privilege('authenticated', t.oid, 'DELETE')            AS auth_del_effective,
  -- is the static phase1_rollback.sql an exact inverse for this table?
  (COALESCE(g.anon_upd_direct, false) AND COALESCE(g.anon_del_direct, false)
     AND NOT COALESCE(g.anon_upd_grantopt, false) AND NOT COALESCE(g.anon_del_grantopt, false)
     AND NOT COALESCE(g.public_upd, false) AND NOT COALESCE(g.public_del, false)
     AND NOT COALESCE(h.upd_via_roles, false) AND NOT COALESCE(h.del_via_roles, false))
                                                                   AS matches_manifest,
  -- exact statements that would restore what anon holds directly today
  concat_ws(E'\n',
    CASE WHEN g.anon_upd_direct THEN
      format('GRANT UPDATE ON TABLE public.%I TO anon%s;', t.table_name,
             CASE WHEN g.anon_upd_grantopt THEN ' WITH GRANT OPTION' ELSE '' END) END,
    CASE WHEN g.anon_del_direct THEN
      format('GRANT DELETE ON TABLE public.%I TO anon%s;', t.table_name,
             CASE WHEN g.anon_del_grantopt THEN ' WITH GRANT OPTION' ELSE '' END) END
  )                                                                AS restore_sql,
  t.relacl::text                                                   AS raw_relacl
FROM t
LEFT JOIN LATERAL (
  SELECT
    bool_or(a.grantee = r.anon_oid AND a.privilege_type = 'INSERT')                      AS anon_ins_direct,
    bool_or(a.grantee = r.anon_oid AND a.privilege_type = 'UPDATE')                      AS anon_upd_direct,
    bool_or(a.grantee = r.anon_oid AND a.privilege_type = 'DELETE')                      AS anon_del_direct,
    bool_or(a.grantee = r.anon_oid AND a.privilege_type = 'UPDATE' AND a.is_grantable)   AS anon_upd_grantopt,
    bool_or(a.grantee = r.anon_oid AND a.privilege_type = 'DELETE' AND a.is_grantable)   AS anon_del_grantopt,
    bool_or(a.grantee = 0 AND a.privilege_type = 'INSERT')                               AS public_ins,
    bool_or(a.grantee = 0 AND a.privilege_type = 'UPDATE')                               AS public_upd,
    bool_or(a.grantee = 0 AND a.privilege_type = 'DELETE')                               AS public_del
  FROM acl a CROSS JOIN r
  WHERE a.table_name = t.table_name
) g ON true
LEFT JOIN LATERAL (
  SELECT
    bool_or(has_table_privilege(rr.oid, t.oid, 'UPDATE')) AS upd_via_roles,
    bool_or(has_table_privilege(rr.oid, t.oid, 'DELETE')) AS del_via_roles
  FROM pg_roles rr
  WHERE rr.rolname <> 'anon' AND pg_has_role('anon', rr.oid, 'USAGE')
) h ON true
ORDER BY t.table_name;
ROLLBACK;


-- ----------------------------------------------------------------------------------
-- BLOCK 2 : role membership, role attributes and default privileges
--           (explains WHERE grants come from; informs the Phase 1b / future-table risk)
-- ----------------------------------------------------------------------------------
BEGIN READ ONLY;
SELECT 'role_membership'::text AS kind,
       pg_get_userbyid(m.roleid)::text AS detail_a,
       'anon is a member of this role'::text AS detail_b,
       ('admin_option=' || m.admin_option)::text AS detail_c
FROM pg_auth_members m
WHERE m.member = (SELECT oid FROM pg_roles WHERE rolname = 'anon')
UNION ALL
SELECT 'role_attributes',
       rolname::text,
       ('rolinherit=' || rolinherit || ' canlogin=' || rolcanlogin || ' superuser=' || rolsuper)::text,
       ''::text
FROM pg_roles
WHERE rolname IN ('anon', 'authenticated', 'service_role', 'authenticator')
UNION ALL
SELECT 'default_privileges_tables',
       pg_get_userbyid(d.defaclrole)::text,
       (COALESCE(n.nspname::text, '(all schemas)') || ' / objtype=' || d.defaclobjtype::text)::text,
       d.defaclacl::text
FROM pg_default_acl d
LEFT JOIN pg_namespace n ON n.oid = d.defaclnamespace
WHERE d.defaclobjtype = 'r'
ORDER BY 1, 2;
ROLLBACK;


-- ----------------------------------------------------------------------------------
-- BLOCK 3 : NOT SQL -- measure real anonymous write usage BEFORE applying
-- ----------------------------------------------------------------------------------
-- The login flow in frontend/src/context/AuthContext.tsx mirrors the backend login into
-- Supabase Auth. If that mirror fails, the browser keeps running as role anon, and PO/GRN
-- writes only succeed today because of the open "true" policies (migrations 017 and 020).
-- Revoking anon UPDATE/DELETE will stop update/delete for those sessions.
--
-- Supabase Dashboard -> Logs -> API Edge Logs, last 7 days (Pro plan retention):
--   filter method = PATCH or DELETE and path containing one of the 16 table names;
--   look at the JWT role of each request. Any request whose role is "anon" is a workflow
--   that the revoke will break. Record the count per table.
-- (Log field names vary by dashboard version, so this is a manual step on purpose.)
