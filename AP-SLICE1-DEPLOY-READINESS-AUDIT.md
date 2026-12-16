# AP Slice 1 — Integration & Deployment-Readiness Audit

**Date:** 2026-12-15  
**Scope:** Audit only — no code changes, migrations, deploy, or production data mutation  
**Branch:** `master` = `origin/master` = `a0a320a`  
**Approved commits:** `d5ff377` (settlement), `a0a320a` (Mark Paid bank-leaf)  
**Baseline:** `dc947df`

---

## 1. Code integration (verified)

| Check | Result |
|-------|--------|
| Both commits on `origin/master` | Yes (`git merge-base --is-ancestor` exit 0) |
| Diff vs baseline | 14 files, +3914 / −172 |
| Original AP recognition/post (`ap_invoice_post_service`) | Intact — no settlement imports; still posts `AP_INVOICE` Cr 3001 and creates supporting PI |
| Settlement gate | Requires approved/posted-like ops status + posted recognition JE |
| Mark Paid bank leaf | UI Select 1001–1004 → `bank_account_code` on settle API |
| Payment-run | `amount=None`, bank pass-through, `executed_sync_pending`, `execute_aborted`, retry-sync without second JE |
| Control recon | `GET /api/uae/ap/control-reconciliation` |

**Primary files**
- `backend/app/services/ap_settlement_service.py`
- `backend/app/services/ap_payment_run_service.py`
- `backend/app/api/routes/uae_accounting.py` (`/ap/settle-invoice`, control-recon)
- `backend/app/api/routes/ap_payment_run_routes.py`
- `frontend/src/lib/ap-invoice/paymentBankGl.ts`
- `frontend/src/lib/ap-invoice/paymentService.ts`
- `frontend/src/components/ap-invoice/InvoiceDetailModal.tsx`

---

## 2. Reproducible test evidence (this audit run)

### Backend unit / service suite
```
cd backend
python -m pytest tests/test_ap_slice1_settlement.py -q --tb=line
```
**Result this run:** **42 passed** (settlement file alone; no PG required)

Full prior acceptance (with PostgreSQL 16 Docker): **45 passed** including 3 PG concurrency tests.

### PostgreSQL concurrency (this run)
```
$env:AP_SLICE1_PG_URL = "postgresql+psycopg2://apslice1:apslice1@127.0.0.1:55432/apslice1"
python -m pytest tests/test_ap_slice1_pg_concurrency.py -q
```
**Result this run:** **3 ERRORS** — Docker Desktop daemon not running; connection refused on `127.0.0.1:55432`.  
**Not a product regression** — environment unavailable. Prior accepted evidence: FOR UPDATE wait + real persisted JE exactly-one under concurrency.

### Frontend bank mapping
```
cd frontend
npx vitest run src/lib/ap-invoice/paymentBankMapping.test.ts
```
**Result this run:** **6 passed**

Artifacts: `AP-SLICE1-DEPLOY-READINESS-SUITE.txt`, `AP-SLICE1-DEPLOY-READINESS-FE.txt`

---

## 3. Findings by severity

### BLOCKER (must clear before production)

| ID | Finding | Evidence |
|----|---------|----------|
| B1 | Production requires real Postgres `DATABASE_URL` and Supabase credentials. Defaults are empty / SQLite. Settlement, tenancy checks, and payment-run sync will fail or run without real locking if misconfigured. | `backend/app/core/config.py` (`DATABASE_URL` sqlite default; empty `SUPABASE_*`); `backend/app/core/supabase.py` |
| B2 | Target environment must already have GL/AP tables and payment-run schema (`uae_journal_entries`, `uae_journal_lines`, `uae_purchase_invoices.outstanding`, `ap_payment_runs` / items through migration **029/030**). Slice 1 added **no new Alembic migration**; relying only on runtime `ensure_payment_runs_table()` is insufficient for controlled prod. | `backend/alembic/versions/029_ap_payment_runs.py`, `030_ap_payment_run_items.py`; `ensure_payment_runs_table` in `ap_payment_run_service.py` |
| B3 | Staging functional sign-off not completed in this audit (invoice recognition → approve → settle full/partial → duplicate key → bank 1003/1004 → payment-run execute/abort/retry → recon). Unit/PG evidence ≠ live staging. | Process gap |

### HIGH

| ID | Finding | Evidence |
|----|---------|----------|
| H1 | **Mark Paid ops update uses invoice `id` only** after successful settle — no `company_id` / `workspace_id` filter. Payment-run sync is fail-closed on workspace. Tenancy inconsistency on the direct Mark Paid path. | `InvoiceDetailModal.tsx` ~1267–1282 `.eq('id', invoice.id)`; `paymentService.ts` `markAsPaid` ~148–156 `.eq('id', id)`; contrast `_mark_invoice_payment_status` in `ap_payment_run_service.py` ~296–364 |
| H2 | **No DB UNIQUE** on settlement JE `(tenant/company, source, reference)`. Concurrency safety depends on `SELECT FOR UPDATE` on supporting PI + post-lock lookup. Strong under Postgres; weaker if locking unavailable or duplicate PI rows. | `UAEJournalEntry` model; `ap_settlement_service.py` `_lock_purchase_invoice` / `_find_settlement_je`; PG tests (when Docker up) |
| H3 | **`executed_sync_pending`**: GL can post while Supabase remains unpaid. Ops must use retry-sync. Bank export blocked for `execute_aborted` but not for sync-pending executed runs that look “done” in GL. | `ap_payment_run_service.py` ~907–981, ~990–1088; routes retry-sync |
| H4 | Default `SECRET_KEY` in settings if not overridden in prod env. | `backend/app/core/config.py` ~22–23 |

### MEDIUM

| ID | Finding | Evidence |
|----|---------|----------|
| M1 | Supporting `UAEPurchaseInvoice` must exist (normally created at GL recognition). Settle fails closed if missing. | `ap_invoice_post_service.py` PI create; settle `SUPPORTING_AP_MISSING` |
| M2 | Multiple PI rows for same invoice number → lock picks latest `created_at`. | `_lock_purchase_invoice` |
| M3 | `execute_aborted` runs cannot simply re-execute while status stays aborted — needs ops recovery procedure. | `execute_run` status gate |
| M4 | Idempotent settle calls `db.rollback()` to release FOR UPDATE — correct for single-call sessions; risky if a future multi-settle outer transaction is introduced. | `settle_ap_invoice` duplicate branch |
| M5 | Payment-run create may store free-text `bank_account`; execute passes it through — invalid explicit codes reject (good), but UI for payment-run may not force 1001–1004 like Mark Paid. | `PaymentRunNew.tsx` vs Mark Paid Select |

### LOW

| ID | Finding | Evidence |
|----|---------|----------|
| L1 | Recognition/post path preserved; Slice 1 adds settle gate after recognition. | No coupling breakage found |
| L2 | `AP_SETTLEMENT` registered in period-control system sources. | `uae_controls_service.py` |
| L3 | Deprecation warnings (`datetime.utcnow`) in tests — non-failing. | Suite warnings |
| L4 | Local evidence ZIPs/patches remain untracked (correct — not in push). | `git status` |

---

## 4. Database readiness (no migrations created)

**Required existing objects (verify on target, do not apply in this audit):**
- `uae_journal_entries` / `uae_journal_lines`
- `uae_purchase_invoices` including `outstanding`, `company_id`, `tenant_id` / `workspace_id`
- `ap_payment_runs`, `ap_payment_run_items` (Alembic 029/030)
- Approved cash leaves **1001–1004** present in CoA (or JE posts by code/name without account_id FK)

**Not required for Slice 1 code itself:** new migration in `d5ff377`/`a0a320a`.

**Recommended before prod (authorise separately):** unique index on settlement references; confirm alembic head includes 029/030 on the target DB; Postgres (not SQLite) for FOR UPDATE.

---

## 5. Environment / rollback checklist (readiness only)

| Item | Readiness need |
|------|----------------|
| `DATABASE_URL` | Postgres production/staging URL |
| `SUPABASE_URL` + `SUPABASE_SERVICE_ROLE_KEY` | Required for fetch + Paid sync |
| `SECRET_KEY` | Non-default |
| `VITE_API_URL` | Points at correct API |
| Rollback | Revert deploy to `dc947df` **does not** reverse posted JEs — need reverse-settlement / ops playbook for already-settled invoices |
| Audit | Settlement JE `source=AP_SETTLEMENT`; payment_log / run `extra.settlements` |

---

## 6. Recommendation

# **NO-GO for production deployment**

**Reasoning:** Code on `master` is the accepted AP Slice 1 implementation and is suitable to proceed to **controlled staging integration**, but this audit found:

1. Production env/schema prerequisites are not verified here (**B1–B2**).  
2. Mark Paid Supabase update tenancy gap vs payment-run (**H1**).  
3. No DB unique on settlement reference (**H2**).  
4. Sync-pending GL/ops drift needs an ops runbook (**H3**).  
5. Live staging functional matrix not executed in this audit (**B3**).  
6. PG concurrency could not be re-proven this session (Docker down); prior evidence stands but should be re-run in staging.

### Suggested next authorised steps (not performed)
1. Staging env checklist (Postgres + Supabase + secrets).  
2. Confirm alembic ≥ 030 on staging.  
3. Staging functional matrix (recognition, settle, bank leaves, payment-run, recon).  
4. Decide whether to remediate **H1** (Mark Paid workspace filter) before prod.  
5. Re-run PG concurrency suite against staging Postgres.  
6. Only then request **production deploy authorisation**.

**AP Slice 1 remains frozen** — AR / WC / A1 not started.  
**No deployment, migrations, or production changes were made by this audit.**
