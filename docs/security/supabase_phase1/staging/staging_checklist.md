# Phase 1 / 1b staging runbook and checklists

**Status: DRAFT FOR REVIEW. Nothing here has been run on any Supabase project.**
Production changes: **not authorised.** Phase 1c: **on hold.** The reviewed Phase 1 and 1b
apply and rollback scripts stay frozen. Staging success shows behaviour in the
test environment only. It is not production approval.

Rules for every step: synthetic data only; no production rows, emails or
customer or financial records in staging; never paste keys, tokens or personal data
into evidence files; run SQL only in the staging project (check the project name and
that the URL ref is not `ftlycgfgbboxapxhlpad`).

## 0. Order of work

| # | Step | Tool | Gate it feeds |
|---|---|---|---|
| 1 | Create staging project, restore schema | dashboard, `pg_dump`, `psql` | Staging schema restore and error review |
| 2 | Match auth and storage configuration | dashboard, SQL | Staging authentication tests, `invoice-files` tests |
| 3 | Create test accounts A and B, seed, baseline | `staging_seed.sql`, `staging_baseline.sql` | Synthetic data and pre-revocation baseline |
| 4 | "before" run: anonymous API, app flows, storage | `staging_anon_tests.ps1 -Label before`, sections 4-6 | Functional checks, before results |
| 5 | Cleanup, recount | `staging_cleanup.sql`, baseline Block 1 | Baseline restored |
| 6 | Phase 1: precheck, apply, verify, then tests | frozen `phase1_*.sql`, `-Label after_phase1` | Phase 1 staging apply and verify |
| 7 | Cleanup, recount | as step 5 | |
| 8 | Phase 1b: precheck, apply, verify, then tests | frozen `phase1b_*.sql`, `-Label after_phase1b` | Phase 1b staging apply and verify |
| 9 | Rollback rehearsal (optional, recommended) | frozen `*_rollback.sql` | Rollback proven on staging |

## 1. Schema restore (step 1)

1. Create a new Supabase project named like `finreport-staging-<date>`. Note its ref.
2. Dump only the schema (no data) from production with a read-only connection, keeping
   privileges (do **not** pass `--no-privileges`; the grants are what is under test):

   ```
   pg_dump "<production connection string>" --schema-only --schema=public --no-owner -f staging_schema.sql
   ```

   Review `staging_schema.sql` for `COPY` or `INSERT` lines. There must be none.
3. Restore it into staging with errors kept:

   ```
   psql "<staging connection string>" -v ON_ERROR_STOP=0 -f staging_schema.sql 2> restore_errors.txt
   ```

4. Evidence: the complete `restore_errors.txt` and the psql output, unedited. Classify each
   error and warning (benign: already exists, role owned by supabase_admin; blocking:
   missing function, table or policy). Do not start the tests until no blocking
   error remains.
5. Confirm the restore is complete: run `phase1_precheck.sql` Block 1 on staging. All
   16 tables must exist and `matches_manifest` should be true. Any difference between
   staging and production grants is itself a finding.

## 2. Authentication and storage configuration (step 2)

Production values are read from the production dashboard and are not copied
into evidence if they hold secrets. Record the setting only.

| Item | Production value | Staging value | Match |
|---|---|---|---|
| Enable sign-ups | | | |
| Confirm email | | | |
| Auth providers enabled | | | |
| JWT expiry | | | |
| Anonymous sign-ins | | | |

Storage. The bucket and policy live in the `storage` schema, which the `public` dump
does not include. Apply the repo migration to staging (safe to re-run):
`supabase/migrations/065_invoice_files_bucket.sql`. Then compare the real production
policy set with staging. Run in **both** projects (read-only) and diff the two outputs:

```sql
BEGIN READ ONLY;
SELECT policyname, cmd, roles::text, qual, with_check
FROM pg_policies WHERE schemaname = 'storage' AND tablename = 'objects'
ORDER BY policyname;
ROLLBACK;
```
```sql
BEGIN READ ONLY;
SELECT id, public, file_size_limit, allowed_mime_types FROM storage.buckets WHERE id = 'invoice-files';
ROLLBACK;
```

Expected from the migration: private bucket, 26214400-byte limit, four policies, all
`TO authenticated`, gated by `can_access_invoice_file(name)`. Any other production policy
must be reproduced on staging before the storage tests mean anything.

## 3. Accounts, seed, baseline (step 3)

1. Create two staging-only accounts with synthetic, non-personal addresses
   (for example on a mailbox domain you control for testing). Create them with the same
   sign-up method production uses. Keep the credentials in a password manager, not in files.
2. Copy their `auth.users` ids (Authentication > Users in the **staging** project).
3. Edit the three marked lines of `staging_seed.sql` and run it. Evidence: the final
   `SELECT` (slug, name, id) and the `Seed OK` notice.
4. Run `staging_baseline.sql` Block 1, then Blocks 2a, 2b, 2c. Expected:
   - Block 1: `anon_insert/update/delete` all `true`; `auth_*` all `true`; row counts 0.
   - 2a: anonymous resolves to the `my-company` id.
   - 2b: account A resolves to `stg-tenant-b`.
   - 2c: account B (no membership) resolves to `my-company`. This is the fallback that a later phase removes.

## 4. Anonymous API tests (steps 4, 6, 8)

```
$env:STAGING_ANON_KEY = '<staging anon key>'
.\staging_anon_tests.ps1 -StagingUrl https://<staging-ref>.supabase.co -Label before        -IConfirmThisIsStaging
.\staging_anon_tests.ps1 -StagingUrl ... -Label after_phase1  -CompareWith .\results\before_<stamp>.csv       -IConfirmThisIsStaging
.\staging_anon_tests.ps1 -StagingUrl ... -Label after_phase1b -CompareWith .\results\after_phase1_<stamp>.csv -IConfirmThisIsStaging
```

Self-test without network: `.\staging_anon_tests.ps1 -SelfTest`.

| Run | INSERT (15 tables) | INSERT `invoices` | UPDATE and DELETE (16) |
|---|---|---|---|
| before | not `GRANT_DENIED` | not `GRANT_DENIED` | `ALLOWED_ZERO_ROWS` |
| after Phase 1 | unchanged vs before | unchanged | `GRANT_DENIED` |
| after Phase 1b | `GRANT_DENIED` | unchanged, not `GRANT_DENIED` | `GRANT_DENIED` |

`POLICY_PASSED_CONSTRAINT` or `INSERTED` before the change is the "anonymous INSERT policy
was open" evidence. `RLS_DENIED` before the change means no policy allowed it. That is
fine, the table just wasn't exposed by policy. Keep the three result CSVs and the
verdict CSVs as evidence. After each run, run `staging_cleanup.sql` and baseline Block 1.
Counts must return to the earlier baseline.

## 5. Authentication and application checks

Point a **local** frontend at staging (`VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY` in an
untracked `frontend/.env.local`, plus a backend configured for the staging project if
the flows below use it). Do the whole list **before** Phase 1, and repeat it after
Phase 1 and after Phase 1b. Record the HTTP status of each request from the browser
network tab. Any difference between runs is a finding.

| ID | Check | Expected, and what a difference means |
|---|---|---|
| A1 | Sign up a brand-new account with the production sign-up flow | Same result in all three runs. The client auto-link (`company_members` insert as owner of `my-company`) uses **authenticated** grants, which are untouched. |
| A2 | Log in as account A. Inspect a PostgREST request. `Authorization` bearer is a user JWT (decode: `role=authenticated`, `sub` = A), not the anon key | If the bearer is the anon key, the Supabase session mirror failed. That session is anonymous. See A6. |
| A3 | Log out and repeat any PostgREST call | Role is `anon` again (script already checks `is_super_admin` is false and `/auth/v1/user` rejects the anon key). |
| A4 | Authenticated writes as A (member of tenant B): create, edit and delete a vendor, purchase order, goods receipt, invoice, GL account, company settings; log an audit action | Same in all three runs, scoped to tenant B. |
| A5 | Authenticated writes as B (no membership) | Lands in `my-company` through the fallback (existing behaviour). Must be identical in all three runs. |
| A6 | Backend-only login (force the Supabase mirror to fail, for example by blocking `/auth/v1/token` in dev tools). Then try the A4 writes | **Expected to break after Phase 1b**, because the browser is anonymous and relies on the open anon policies (migrations 017 and 020). List each flow that breaks. This is the known dependency, and each hit needs an owner and a fix before production. |
| A7 | Public vendor portal (`VendorUploadPortal`) with no login: submit an invoice | Invoice row is inserted in all three runs. If it fails after 1b, `invoices` anon INSERT was affected, which is a blocker. |

## 6. `invoice-files` storage checks

Storage policies are `TO authenticated` only and are in the `storage` schema, so
Phase 1 and 1b do not target them. These tests prove that. Record the **before** result
first. The anonymous portal's file upload may already fail today (storage policy is
authenticated-only and the backend upload route requires a signed-in user). A failure
that exists before the change is not a regression.

| ID | Check | Expected |
|---|---|---|
| S1 | Bucket config and policies equal production (section 2 queries) | Identical to the production output |
| S2 | Anonymous upload through the storage API (below) to `<my-company id>/phase-test.txt` | Rejected (RLS), identical in all three runs |
| S3 | Account A uploads, downloads (signed URL) and deletes a file under `<tenant-b id>/` | Succeeds in all three runs |
| S4 | Account A uploads under `<my-company id>/` or another tenant's folder | Rejected unless A is a member of that tenant, identical in all runs |
| S5 | Account B (no membership) uploads under `<my-company id>/` | Allowed through the fallback (existing behaviour), identical in all runs |
| S6 | Vendor portal anonymous file upload | Record the baseline result, then confirm it is identical after Phase 1 and after 1b |
| S7 | Backend fallback `/api/ap/invoice-files/upload` while logged in | Succeeds in all three runs |
| S8 | An invoice created in the app keeps a working `file_url` and the viewer resolves it | Same in all three runs |

S2 command (PowerShell, key from the environment, nothing is written to a file):

```
curl.exe -i -X POST "https://<staging-ref>.supabase.co/storage/v1/object/invoice-files/<my-company id>/phase-test.txt" `
  -H "apikey: $env:STAGING_ANON_KEY" -H "Authorization: Bearer $env:STAGING_ANON_KEY" `
  -H "Content-Type: text/plain" --data "synthetic"
```

## 7. Phase steps on staging (steps 6 and 8)

For each phase, in order, with the frozen files unchanged:
`phaseN_precheck.sql` Block 1 (all rows pass) -> `phaseN_apply.sql` -> `phaseN_verify.sql`
(Block 1 all PASS, Block 2 summary 0 failing) -> sections 4, 5, 6 -> cleanup -> baseline.
Keep the unedited output of every file. Phase 1b is applied only after Phase 1 has passed all
checks. Do not combine either with Phase 1c.

## 8. Evidence to hand over

| Item | File or output |
|---|---|
| Schema restore output, all errors and warnings | `restore_errors.txt` plus the psql output |
| Seed script as run (ids redacted) and baseline results | `staging_seed.sql` result, baseline Block 1, 2a, 2b, 2c |
| Phase 1 and 1b precheck, apply and verify output | one file per script |
| Before and after anonymous INSERT results | `results\before_*.csv`, `after_phase1_*.csv`, `after_phase1b_*.csv` and the verdict CSVs |
| Authenticated-write and sign-up results | section 5 table, filled in with HTTP statuses |
| `invoice-files` results | section 6 table, filled in |
| Auth and storage configuration comparison | section 2 tables, diff output |
| Production API-log retention and per-table anonymous POST counts | **Production-side, not testable in staging.** Collected separately. If retention is under seven days, no logs does not mean no anonymous requests. |

## 9. Not covered by staging, still open

Seven-day API-log retention, per-table anonymous POST counts, and explicit production
approval are separate gates. Anonymous SELECT, the `my-company` fallback, open
authenticated writes, open sign-up, and default privileges (Phase 1c) are unchanged by
Phase 1 and 1b and stay on the later-phase list.
