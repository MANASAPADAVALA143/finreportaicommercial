# AP Slice 1 — Staging Environment Evidence Report

**Date:** 2026-12-15  
**Authorisations used:** AUTH-STAGING-ENV (approved), AUTH-H3 (approved — runbook v0 accepted)  
**Git:** Frozen at `a0a320a` — **no commit / push / code changes**  
**Production:** No access, no mutations  
**Migrations / unique index / H1:** Not performed (not authorised)

---

## Overall result

# **STAGING ENVIRONMENT: NOT READY**

A dedicated local staging PostgreSQL **was configured** under AUTH-STAGING-ENV.  
Supabase staging credentials, non-default secrets, staging API URL, schema (029/030), CoA leaves, and auth/CORS against a live staging API were **not verified** because they are missing or still point at non-staging targets.

**Do not authorise AUTH-STAGING-TEST (F01–F20) until the FAIL items below are cleared.**

---

## AUTH-H3 — Runbook

**Status: ACCEPTED for staging use** (no further action this phase).

Operational recovery for `executed_sync_pending` and `execute_aborted` remains as documented in  
`AP-SLICE1-STAGING-REMEDIATION-PLAN.md` § Priority 3.

---

## What was configured (AUTH-STAGING-ENV)

| Item | Detail |
|------|--------|
| Engine | Docker Desktop started for this verification |
| Container | `ap-slice1-staging-pg` |
| Image | `postgres:16-alpine` |
| Bind | `127.0.0.1:55433` → 5432 (local only; not production) |
| Database | `ap_slice1_staging` |
| Role | `apstaging` (local synthetic credentials; **not** production) |
| Version proven | PostgreSQL **16.16** |

Connection string shape (local staging only):  
`postgresql+psycopg2://apstaging:***@127.0.0.1:55433/ap_slice1_staging`

This is an **empty** database (no application schema yet).

---

## E1–E6 evidence

| ID | Check | Result | Evidence |
|----|-------|--------|----------|
| **E1** | Staging PostgreSQL | **PASS (infra only)** | Container up; `SELECT version()` → PostgreSQL 16.16 |
| **E2** | Supabase staging credentials | **FAIL** | Process env: `SUPABASE_URL` / `SUPABASE_SERVICE_ROLE_KEY` **UNSET**. `backend/.env` **MISSING**. Frontend `VITE_SUPABASE_URL` is set (class=`supabase-cloud`) but `VITE_SUPABASE_ANON_KEY` is **EMPTY** in `frontend/.env`. No dedicated staging Supabase project credentials available to this agent. **Did not call production Supabase.** |
| **E3** | Non-default `SECRET_KEY` | **FAIL** | `backend/.env` missing. Settings default `SECRET_KEY` starts with `dev-local-…` (`DEFAULT_SECRET_IS_DEV=True`). No staging override found. |
| **E4** | `VITE_API_URL` → staging API | **FAIL** | `frontend/.env`: `VITE_API_URL` class=`render` (shared Render host — **not** proven as dedicated staging). `frontend/.env.local`: loopback + proxy to Render. No dedicated staging API base URL configured. |
| **E5** | Auth / CORS / workspace headers | **PARTIAL / FAIL** | Code defaults CORS to prod domains + localhost (`finreportai.com`, Vercel, `localhost:5173/3000`). No live staging API probe performed (no staging API URL). Workspace header behaviour not exercised against staging. |
| **E6** | CoA leaves 1001–1004 | **FAIL** | Staging DB has no `uae_accounts` table yet. Cannot verify leaves. |

---

## S1–S5 evidence (read-only on `ap_slice1_staging`)

| ID | Check | Result | Evidence |
|----|-------|--------|----------|
| **S1** | `uae_journal_entries` / `uae_journal_lines` | **FAIL** | `has_je=f`, `has_jl=f` |
| **S2** | `uae_purchase_invoices.outstanding` | **FAIL** | `has_pi=f` |
| **S3** | Alembic ≥ 029/030 on staging DB | **FAIL** | `has_alembic_version=f`. Repo **contains** `029_ap_payment_runs.py` and `030_ap_payment_run_items.py` (code readiness), but staging DB has **no** `alembic_version` and no applied migrations. **Migrations not applied** (not authorised). |
| **S4** | `ap_payment_runs` / items | **FAIL** | `has_pr=f`, `has_pri=f` |
| **S5** | Duplicate settlement JE query | **BLOCKED** | Query error: `relation "uae_journal_entries" does not exist`. Duplicate scan **cannot** complete until schema exists. |

### Read-only duplicate query (intended; not executable yet)

```sql
SELECT tenant_id, company_id, source, reference, COUNT(*) AS n
FROM uae_journal_entries
WHERE status = 'posted'
  AND source IN ('AP_SETTLEMENT', 'ap_payment_run')
  AND reference IS NOT NULL
  AND reference <> ''
GROUP BY tenant_id, company_id, source, reference
HAVING COUNT(*) > 1
ORDER BY n DESC;
```

**Result:** N/A — tables absent.

---

## Restrictions compliance

| Restriction | Observed |
|-------------|----------|
| No production access/mutations | Yes |
| No migrations (incl. 029/030) | Yes |
| No unique index | Yes |
| No H1 implementation | Yes |
| No code commit/push | Yes (`master` still `a0a320a`) |
| No AR / WC / A1 | Yes |
| No F01–F20 | Yes |

Temporary helper `_tmp_classify_env.py` used for masked env classification; remove locally; **not** committed.

---

## Gaps to close before AUTH-STAGING-TEST

1. **Provide / configure staging Supabase** project (URL + service role) distinct from production; confirm project ref is not production.  
2. **Backend staging env file** (local/CI secret store): `DATABASE_URL` → `127.0.0.1:55433/ap_slice1_staging` (or remote staging Postgres), non-default `SECRET_KEY`, staging Supabase keys.  
3. **Frontend staging API URL** dedicated to staging backend (not unproven Render prod/shared).  
4. **Authorise separately** schema bootstrap for staging: either restore schema or **AUTH-MIGRATE-STAGING** for alembic through **030** (still not production).  
5. After schema exists: re-run **S5** duplicate scan; seed/verify CoA **1001–1004** (**E6**).  
6. Smoke auth + workspace headers against staging API (**E5**).

---

## Recommendation

| Gate | Status |
|------|--------|
| AUTH-STAGING-ENV | **Partially complete** — local staging Postgres 16 stands; secrets/Supabase/API/schema incomplete |
| AUTH-H3 | **Complete** (accepted) |
| AUTH-H1 / AUTH-H2 | Still **not approved** — hold |
| AUTH-STAGING-TEST | **Do not authorise yet** |
| Production | **NO-GO** |

**Next ask of the human/ops:** supply staging Supabase credentials and decide whether to authorise **staging-only** schema apply (029/030 or schema restore). Then re-run this evidence pack.

---

## Stop

Environment evidence recorded. No functional matrix. No H1/H2 work. No production changes.
