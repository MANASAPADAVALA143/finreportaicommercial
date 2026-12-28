-- READ ONLY. Is this database ready for 038 and 039? Paste into the Supabase SQL Editor and run.
-- Every row must say OK. STOP rows must be resolved first. REVIEW rows are for the owner to read.
WITH t AS (
  SELECT to_regclass('public.alembic_version') AS av, to_regclass('public.uae_journal_entries') AS je,
         to_regclass('public.uae_journal_lines') AS jl, to_regclass('public.uae_sales_invoices') AS si,
         to_regclass('public.ai_close_controls') AS cc
), v AS (
  SELECT CASE WHEN av IS NULL THEN NULL ELSE
    (xpath('/row/v/text()', query_to_xml('select string_agg(version_num, '','') v from public.alembic_version', false, true, '')))[1]::text END AS version,
    CASE WHEN jl IS NULL THEN NULL ELSE
    (xpath('/row/v/text()', query_to_xml('select coalesce(sum(debit),0) - coalesce(sum(credit),0) v from public.uae_journal_lines', false, true, '')))[1]::text::numeric END AS gap,
    CASE WHEN je IS NULL THEN NULL ELSE
    (xpath('/row/v/text()', query_to_xml($q$select count(*) v from (select 1 from public.uae_journal_entries
       where source in ('AP_SETTLEMENT','ap_payment_run') and status = 'posted' and coalesce(reference,'') <> ''
       group by tenant_id, coalesce(company_id::text,''), source, reference having count(*) > 1) d$q$, false, true, '')))[1]::text::int END AS dup,
    CASE WHEN cc IS NULL THEN NULL ELSE
    (xpath('/row/v/text()', query_to_xml('select string_agg(company_id::text, '', '') v from public.ai_close_controls where not require_segregation', false, true, '')))[1]::text END AS seg_off
  FROM t
), new_tables AS (
  SELECT string_agg(n, ', ') AS present FROM unnest(ARRAY['uae_cash_allocations','agent_configs','agent_executions','agent_execution_tools',
    'agent_findings','agent_approvals','agent_triggers']) n WHERE to_regclass('public.' || n) IS NOT NULL
), ids AS (
  SELECT string_agg(attrelid::regclass || '.id is ' || format_type(atttypid, atttypmod), ', ') AS types,
         bool_and(format_type(atttypid, atttypmod) LIKE 'character varying%' OR atttypid = 'text'::regtype) AND count(*) = 2 AS ok
  FROM pg_attribute, t WHERE attrelid IN (t.je, t.si) AND attname = 'id' AND NOT attisdropped
), open_tables AS (
  SELECT string_agg(c.relname, ', ' ORDER BY c.relname) AS names FROM pg_class c
  WHERE c.relnamespace = 'public'::regnamespace AND c.relkind IN ('r','p') AND NOT c.relrowsecurity
    AND EXISTS (SELECT 1 FROM pg_roles r WHERE r.rolname = 'anon' AND has_table_privilege(r.oid, c.oid, 'SELECT, INSERT, UPDATE, DELETE'))
), cols AS (
  SELECT string_agg(n, ', ') AS missing FROM unnest(ARRAY['net_amount','category','property_id','property_name','workspace_id']) n
  WHERE NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = 'public' AND table_name = 'invoices' AND column_name = n)
)
SELECT 1 AS no, 'Migration level' AS "check", CASE WHEN version = '037_ap_settlement_je_uniqueness' THEN 'OK' ELSE 'STOP' END AS result,
       coalesce(version, 'No migration history: the app created these tables at startup, not Alembic') AS detail FROM v
UNION ALL SELECT 2, 'New tables do not exist yet', CASE WHEN present IS NULL THEN 'OK' ELSE 'STOP' END, coalesce('Already there: ' || present, 'None present') FROM new_tables
UNION ALL SELECT 3, 'Ledger and invoice id types', CASE WHEN ok THEN 'OK' ELSE 'STOP' END, coalesce(types, 'Tables not found') FROM ids
UNION ALL SELECT 4, 'Ledger balances', CASE WHEN gap = 0 THEN 'OK' ELSE 'STOP' END, 'Debits minus credits: ' || coalesce(gap::text, 'no ledger found') FROM v
UNION ALL SELECT 5, 'Duplicate settlement protection (037)', CASE WHEN to_regclass('public.uq_je_ap_settlement_ref') IS NOT NULL THEN 'OK' ELSE 'STOP' END,
       CASE WHEN to_regclass('public.uq_je_ap_settlement_ref') IS NOT NULL THEN 'Index present' ELSE 'Index missing. Duplicate settlement references found: ' || coalesce(dup::text, 'unknown') END FROM v
UNION ALL SELECT 6, 'Backend connects as the table owner', CASE WHEN pg_has_role(current_user, c.relowner, 'USAGE') THEN 'OK' ELSE 'STOP' END,
       'You are ' || current_user || '; the ledger belongs to ' || pg_get_userbyid(c.relowner) FROM t JOIN pg_class c ON c.oid = t.je
UNION ALL SELECT 7, 'Tables open to browsers without access rules', CASE WHEN names IS NULL THEN 'OK' ELSE 'REVIEW' END, coalesce(names, 'None') FROM open_tables
UNION ALL SELECT 8, 'Companies with separation of duties switched off', CASE WHEN seg_off IS NULL THEN 'OK' ELSE 'REVIEW' END, coalesce(seg_off, 'None') FROM v
UNION ALL SELECT 9, 'Optional invoice columns', CASE WHEN missing IS NULL THEN 'OK' ELSE 'REVIEW' END,
       coalesce('Missing: ' || missing || '. The live release needs them for payment runs; the new one does not', 'All present') FROM cols
UNION ALL SELECT 10, 'Database server', 'REVIEW', 'PostgreSQL ' || current_setting('server_version') || ', size ' || pg_size_pretty(pg_database_size(current_database()))
UNION ALL SELECT 11, 'Who may use the public schema (needed to undo the freeze)', 'REVIEW', nspacl::text FROM pg_namespace WHERE nspname = 'public'
ORDER BY no;
