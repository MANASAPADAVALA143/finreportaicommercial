-- =====================================================================================
-- PHASE 1b VERIFY (READ ONLY) -- run after phase1b_apply.sql (staging first)
-- =====================================================================================
-- Status : FOR REVIEW. Run each numbered block SEPARATELY. Compare raw_relacl with the
--          BLOCK 1 output saved from phase1b_precheck.sql: the ONLY difference must be the
--          removed anon "a" (INSERT) letter in the anon=... entry.
--
-- PASS criteria per row:
--   15 tables : anon has no effective INSERT, no column-level INSERT, PUBLIC holds no INSERT,
--               authenticated still has INSERT
--   invoices  : anon INSERT is still present (vendor upload portal) and authenticated INSERT
--               is still present
-- =====================================================================================


-- ----------------------------------------------------------------------------------
-- BLOCK 1 : per-table result (15 tables + invoices)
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
  SELECT t.table_name, bool_or(x.grantee = 0 AND x.privilege_type = 'INSERT') AS public_ins
  FROM t
  CROSS JOIN LATERAL aclexplode(COALESCE(t.relacl, acldefault('r', t.relowner))) x
  WHERE t.oid IS NOT NULL
  GROUP BY t.table_name
),
res AS (
  SELECT
    t.table_name,
    (t.oid IS NOT NULL)                                                   AS table_exists,
    COALESCE(has_table_privilege('anon', t.oid, 'INSERT'), false)         AS anon_ins_effective,
    COALESCE(has_any_column_privilege('anon', t.oid, 'INSERT'), false)    AS anon_ins_any_column,
    COALESCE(p.public_ins, false)                                         AS public_ins,
    COALESCE(has_table_privilege('authenticated', t.oid, 'INSERT'), false) AS auth_ins_effective,
    COALESCE(has_table_privilege('anon', t.oid, 'SELECT'), false)         AS anon_sel_effective,
    COALESCE(has_table_privilege('anon', t.oid, 'UPDATE'), false)         AS anon_upd_effective,
    COALESCE(has_table_privilege('anon', t.oid, 'DELETE'), false)         AS anon_del_effective,
    t.relacl::text                                                        AS raw_relacl
  FROM t LEFT JOIN pub p ON p.table_name = t.table_name
)
SELECT
  res.*,
  CASE
    WHEN NOT table_exists THEN 'FAIL'
    WHEN table_name = 'invoices' THEN
      CASE WHEN anon_ins_effective AND auth_ins_effective THEN 'PASS' ELSE 'FAIL' END
    ELSE
      CASE WHEN NOT anon_ins_effective AND NOT anon_ins_any_column AND NOT public_ins
                AND auth_ins_effective THEN 'PASS' ELSE 'FAIL' END
  END AS status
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
        OR NOT has_table_privilege('authenticated', oid, 'INSERT')
        OR (table_name = 'invoices' AND NOT has_table_privilege('anon', oid, 'INSERT'))
        OR (table_name <> 'invoices' AND (has_table_privilege('anon', oid, 'INSERT')
                                          OR has_any_column_privilege('anon', oid, 'INSERT')))
  ) AS failing_tables
FROM t;
ROLLBACK;


-- ----------------------------------------------------------------------------------
-- BLOCK 3 : NOT SQL -- functional checks on STAGING with a real anon key (no login)
-- ----------------------------------------------------------------------------------
--   * POST /rest/v1/company_members (any payload) with the anon key -> expect 401/403
--   * POST /rest/v1/purchase_orders, /goods_receipts, /match_results with the anon key -> 401/403
--   * POST /rest/v1/invoices (vendor portal payload) with the anon key -> still succeeds
--   * Logged-in app session: create a PO, import a GRN, run a three-way match, save settings,
--     complete onboarding, confirm audit_log rows are written -> all still work
--   * Account whose Supabase session mirror failed (RBAC-only user): PO/GRN creation and
--     audit logging now fail. Record this; it is the known compatibility cost of 1b.
