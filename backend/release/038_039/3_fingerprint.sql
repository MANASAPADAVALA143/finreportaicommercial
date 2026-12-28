-- READ ONLY. Run while frozen: once before 4_apply.sql and once after. Every value must be identical.
-- "writes" counts every row inserted, changed or deleted since the statistics began, so it proves that nothing was written.
WITH ledger AS (
  SELECT count(*) n, coalesce(sum(debit),0) dr, coalesce(sum(credit),0) cr, md5(string_agg(md5(l::text), '' ORDER BY id)) sum FROM public.uae_journal_lines l
), entries AS (
  SELECT count(*) n, md5(string_agg(md5(e::text), '' ORDER BY id)) sum FROM public.uae_journal_entries e
), finance AS (
  SELECT relname, n_tup_ins + n_tup_upd + n_tup_del AS writes,
         (xpath('/row/n/text()', query_to_xml(format('select count(*) n from public.%I', relname), false, true, '')))[1]::text AS n
  FROM pg_stat_user_tables WHERE schemaname = 'public'
    AND relname NOT IN ('alembic_version','uae_cash_allocations','agent_configs','agent_executions','agent_execution_tools','agent_findings','agent_approvals','agent_triggers')
)
SELECT 'Journal lines' AS item, ledger.n::text AS value FROM ledger
UNION ALL SELECT 'Total debits', dr::text FROM ledger UNION ALL SELECT 'Total credits', cr::text FROM ledger
UNION ALL SELECT 'Journal lines checksum', sum FROM ledger
UNION ALL SELECT 'Journal entries', entries.n::text FROM entries UNION ALL SELECT 'Journal entries checksum', sum FROM entries
UNION ALL SELECT 'Existing tables', count(*)::text FROM finance
UNION ALL SELECT 'Rows in existing tables', sum(n::bigint)::text FROM finance
UNION ALL SELECT 'Rows per table checksum', md5(string_agg(relname || ':' || n, ',' ORDER BY relname)) FROM finance
UNION ALL SELECT 'Writes since statistics began', sum(writes)::text FROM finance;
