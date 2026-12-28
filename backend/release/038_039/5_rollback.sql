-- Undoes 4_apply.sql in one transaction. Refuses if anything has been stored in the new tables.
BEGIN;
SET TRANSACTION READ WRITE;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';
DO $$
DECLARE t text; found boolean;
BEGIN
  IF (SELECT string_agg(version_num, ',') FROM public.alembic_version) IS DISTINCT FROM '039_agent_framework' THEN
    RAISE EXCEPTION 'Stopped: this database is not at 039. Nothing was changed.';
  END IF;
  FOREACH t IN ARRAY ARRAY['uae_cash_allocations','agent_configs','agent_executions','agent_execution_tools','agent_findings','agent_approvals','agent_triggers'] LOOP
    EXECUTE format('SELECT EXISTS (SELECT 1 FROM public.%I)', t) INTO found;
    IF found THEN RAISE EXCEPTION 'Stopped: % holds records that would be lost. Nothing was changed.', t; END IF;
  END LOOP;
END $$;
DROP TABLE public.agent_triggers, public.agent_approvals, public.agent_findings, public.agent_execution_tools, public.agent_executions,
           public.agent_configs, public.uae_cash_allocations;
UPDATE public.alembic_version SET version_num = '037_ap_settlement_je_uniqueness';
COMMIT;
SELECT version_num AS now_at FROM public.alembic_version;
