-- =====================================================================================
-- PHASE 1 VERIFY  (READ ONLY) -- run after phase1_apply.sql (staging first)
-- =====================================================================================
-- Status : FOR REVIEW. Run each numbered block SEPARATELY (the SQL Editor shows only the
--          last statement's result). Compare raw_relacl with the BLOCK 1 output saved from
--          phase1_precheck.sql: the ONLY difference must be the removed anon "w" (UPDATE)
--          and "d" (DELETE) letters in the anon=... entry.
--
-- PASS criteria per table (status column):
--   * anon has no effective UPDATE or DELETE, no column-level UPDATE
--   * PUBLIC holds no UPDATE or DELETE
--   * authenticated still has INSERT, UPDATE and DELETE (unchanged by Phase 1)
--   * for public.invoices: anon INSERT is still present (vendor portal)
-- Informational (must match the precheck, not asserted here): anon INSERT and SELECT.
-- =====================================================================================


-- ----------------------------------------------------------------------------------
-- BLOCK 1 : per-table result
-- ----------------------------------------------------------------------------------
BEGIN READ ONLY;
WITH want(table_name) AS (
  VALUES ('ap_audit_log'),('ap_intelligence'),('audit_log'),('companies'),('company_config'),
         ('company_members'),('company_settings'),('gl_accounts'),('goods_receipts'),
         ('grn_line_items'),('invoices'),('match_results'),('purchase_orders'),
         ('training_uploads'),('vendor_profiles'),('vendors')
),
t AS (
  SELECT w.table_name, c.oid, c.relowner, c.relacl
  FROM want w
  LEFT JOIN (pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace AND n.nspname = 'public')
         ON c.relname = w.table_name AND c.relkind IN ('r', 'p')
),
pub AS (
  SELECT t.table_name,
         bool_or(x.grantee = 0 AND x.privilege_type = 'UPDATE') AS public_upd,
         bool_or(x.grantee = 0 AND x.privilege_type = 'DELETE') AS public_del
  FROM t
  CROSS JOIN LATERAL aclexplode(COALESCE(t.relacl, acldefault('r', t.relowner))) x
  WHERE t.oid IS NOT NULL
  GROUP BY t.table_name
),
res AS (
  SELECT
    t.table_name,
    (t.oid IS NOT NULL)                                              AS table_exists,
    COALESCE(has_table_privilege('anon', t.oid, 'UPDATE'), false)    AS anon_upd_effective,
    COALESCE(has_table_privilege('anon', t.oid, 'DELETE'), false)    AS anon_del_effective,
    COALESCE(has_any_column_privilege('anon', t.oid, 'UPDATE'), false) AS anon_upd_any_column,
    COALESCE(p.public_upd, false)                                    AS public_upd,
    COALESCE(p.public_del, false)                                    AS public_del,
    COALESCE(has_table_privilege('anon', t.oid, 'INSERT'), false)    AS anon_ins_effective,
    COALESCE(has_table_privilege('anon', t.oid, 'SELECT'), false)    AS anon_sel_effective,
    COALESCE(has_table_privilege('authenticated', t.oid, 'INSERT'), false) AS auth_ins_effective,
    COALESCE(has_table_privilege('authenticated', t.oid, 'UPDATE'), false) AS auth_upd_effective,
    COALESCE(has_table_privilege('authenticated', t.oid, 'DELETE'), false) AS auth_del_effective,
    t.relacl::text                                                   AS raw_relacl
  FROM t LEFT JOIN pub p ON p.table_name = t.table_name
)
SELECT
  res.*,
  CASE WHEN table_exists
        AND NOT anon_upd_effective AND NOT anon_del_effective AND NOT anon_upd_any_column
        AND NOT public_upd AND NOT public_del
        AND auth_ins_effective AND auth_upd_effective AND auth_del_effective
        AND (table_name <> 'invoices' OR anon_ins_effective)
       THEN 'PASS' ELSE 'FAIL' END                                   AS status
FROM res
ORDER BY table_name;
ROLLBACK;


-- ----------------------------------------------------------------------------------
-- BLOCK 2 : one-line summary (expect: tables_checked = 16, failing_tables = 0)
-- ----------------------------------------------------------------------------------
BEGIN READ ONLY;
WITH want(table_name) AS (
  VALUES ('ap_audit_log'),('ap_intelligence'),('audit_log'),('companies'),('company_config'),
         ('company_members'),('company_settings'),('gl_accounts'),('goods_receipts'),
         ('grn_line_items'),('invoices'),('match_results'),('purchase_orders'),
         ('training_uploads'),('vendor_profiles'),('vendors')
),
t AS (
  SELECT w.table_name, c.oid
  FROM want w
  LEFT JOIN (pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace AND n.nspname = 'public')
         ON c.relname = w.table_name AND c.relkind IN ('r', 'p')
)
SELECT
  count(*) FILTER (WHERE oid IS NOT NULL) AS tables_checked,
  count(*) FILTER (WHERE oid IS NULL
        OR has_table_privilege('anon', oid, 'UPDATE')
        OR has_table_privilege('anon', oid, 'DELETE')
        OR has_any_column_privilege('anon', oid, 'UPDATE')
        OR NOT has_table_privilege('authenticated', oid, 'INSERT')
        OR NOT has_table_privilege('authenticated', oid, 'UPDATE')
        OR NOT has_table_privilege('authenticated', oid, 'DELETE')
        OR (table_name = 'invoices' AND NOT has_table_privilege('anon', oid, 'INSERT'))
  ) AS failing_tables
FROM t;
ROLLBACK;


-- ----------------------------------------------------------------------------------
-- BLOCK 3 : NOT SQL -- functional checks on STAGING with a real anon key (no login)
-- ----------------------------------------------------------------------------------
--   * PATCH  /rest/v1/purchase_orders?id=eq.<id>   with the anon key -> expect 401/403 (was 204)
--   * DELETE /rest/v1/goods_receipts?id=eq.<id>    with the anon key -> expect 401/403 (was 204)
--   * POST   /rest/v1/invoices (vendor portal payload) with the anon key -> still succeeds
--   * Logged-in app session: create/update/delete a PO, GRN and invoice -> still works
--   * Account whose Supabase session mirror failed (RBAC-only user): update/delete of a
--     PO/GRN now fails. Record this; it is the known compatibility cost of Phase 1.
