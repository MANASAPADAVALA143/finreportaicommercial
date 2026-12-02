-- ============================================================================
-- STAGING ONLY. READ ONLY. staging_probe_verify.sql
-- Shows what the anonymous UPDATE / DELETE probes actually did to this run's
-- probe rows. Run it AFTER staging_anon_tests.ps1 for the same run id.
--
-- Status: DRAFT FOR REVIEW. Not executed anywhere.
--
-- HOW IT DECIDES
--   update row: xmin differs from seed -> UPDATED (an UPDATE really happened;
--               the PATCH sets pk = pk, so values do not change, only xmin)
--               xmin unchanged          -> NOT_UPDATED
--   delete row: row gone                -> DELETED
--               row present             -> INTACT
--   content_changed: the row's content hash differs from the seed hash.
--
-- EXPECTED
--   label 'before'        : verdict RECORDED. The outcomes ARE the evidence of the
--                           pre-revocation policy behaviour (UPDATED / DELETED where an
--                           anonymous policy allowed it, NOT_UPDATED / INTACT where not).
--   label 'after_phase1'  : every update row NOT_UPDATED, every delete row INTACT,
--   label 'after_phase1b'   content unchanged -> PASS.
--
-- Edit the two literals in "params", then run each block separately.
-- ============================================================================


-- ============================================================================
-- BLOCK 1 - outcome per probe row
-- ============================================================================
BEGIN READ ONLY;

WITH params AS (
  SELECT 'REPLACE_RUN_ID'::text AS run_id,      -- the run id used in staging_probe_seed.sql
         'before'::text         AS label        -- before | after_phase1 | after_phase1b
),
p AS (
  SELECT r.*, params.label
    FROM stg_probe.rows r JOIN params USING (run_id)
   WHERE r.purpose IN ('update', 'delete')
),
x AS (
  SELECT p.*,
         query_to_xml(format(
           'SELECT t.xmin::text AS cur_xmin, md5(to_jsonb(t)::text) AS cur_hash, '
           'EXISTS (SELECT 1 FROM jsonb_each_text(to_jsonb(t)) e WHERE e.value = %L) AS marker_ok '
           'FROM public.%I t WHERE t.%I::text = %L',
           p.marker, p.table_name, p.pk_column, p.pk_value), false, true, '') AS doc
    FROM p
),
v AS (
  SELECT x.*,
         (xpath('/row/cur_xmin/text()',  doc))[1]::text AS cur_xmin,
         (xpath('/row/cur_hash/text()',  doc))[1]::text AS cur_hash,
         (xpath('/row/marker_ok/text()', doc))[1]::text AS marker_ok
    FROM x
)
SELECT v.run_id, v.table_name, v.purpose, v.company_ref, v.pk_value,
       CASE
         WHEN v.cur_xmin IS NULL AND v.purpose = 'update' THEN 'MISSING'
         WHEN v.cur_xmin IS NULL                          THEN 'DELETED'
         WHEN v.purpose = 'update' AND v.cur_xmin <> v.seed_xmin THEN 'UPDATED'
         WHEN v.purpose = 'update'                        THEN 'NOT_UPDATED'
         ELSE 'INTACT'
       END AS outcome,
       (v.cur_hash IS NOT NULL AND v.cur_hash <> v.seed_hash) AS content_changed,
       v.marker_ok,
       CASE
         WHEN v.label = 'before' THEN 'RECORDED'
         WHEN v.cur_xmin IS NOT NULL AND v.cur_xmin = v.seed_xmin AND v.cur_hash = v.seed_hash THEN 'PASS'
         ELSE 'FAIL'
       END AS verdict,
       CASE
         WHEN v.company_ref = 'probe-parent-company'
           THEN 'row is not on my-company; anonymous policies only resolve to my-company, so a before-result here does not show anon policy behaviour'
         WHEN v.table_name = 'companies' AND v.purpose = 'delete'
           THEN 'probe company is not my-company; anonymous DELETE on my-company itself is not tested (destructive)'
       END AS note
  FROM v
 ORDER BY v.table_name, v.purpose;

ROLLBACK;


-- ============================================================================
-- BLOCK 2 - tables this run could not probe, and trigger side effects
-- A table listed here has no row-based evidence for this run. The anonymous test
-- falls back to a grant-only check for it, which does not show policy behaviour.
-- ============================================================================
BEGIN READ ONLY;

WITH params AS (SELECT 'REPLACE_RUN_ID'::text AS run_id)
SELECT 'seed_failure' AS kind, f.table_name, f.purpose, f.error AS detail
  FROM stg_probe.failures f JOIN params USING (run_id)
UNION ALL
SELECT 'side_effect_rows', s.table_name, NULL,
       (s.rows_after - s.rows_before - s.probe_rows)::text
  FROM stg_probe.side_effects s JOIN params USING (run_id)
 WHERE s.rows_after - s.rows_before - s.probe_rows <> 0
ORDER BY 1, 2, 3;

ROLLBACK;
