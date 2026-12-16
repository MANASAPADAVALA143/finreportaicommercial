# AP Slice 1 — Controlled Staging Readiness Phase

**Status:** Plan only — awaiting approval before any code/schema work  
**Git:** Frozen at `a0a320a` on `origin/master` (baseline `dc947df`)  
**Production:** NO-GO  
**Governance:** No production changes, deploy, prod migrations, AR/WC/A1, commit, or push in this phase

---

## Executive summary

AP Slice 1 implementation is accepted in Git. Production readiness is not. This document proposes:

1. Fail-closed Mark Paid Supabase ownership (H1) — **design for approval**
2. Database uniqueness for settlement JE references (H2) — **design + pre-check**
3. Ops runbook for `executed_sync_pending` / `execute_aborted` (H3)
4. Staging environment & schema verification checklist (B1/B2)
5. Full staging functional test matrix (B3)

**No code or migrations are applied until each item is explicitly authorised.**

---

## Priority 1 — Mark Paid fail-closed workspace ownership (H1)

### Problem
Payment-run sync (`_mark_invoice_payment_status`) filters by `id + company_id + workspace_id`, requires exactly one row, and refuses company-only fallback when the workspace filter returns zero rows.

Direct Mark Paid (after successful settle) updates Supabase with **`.eq('id', …)` only**:

- `frontend/src/components/ap-invoice/InvoiceDetailModal.tsx` (~1267–1282)
- `frontend/src/lib/ap-invoice/paymentService.ts` `markAsPaid` (~138–156)

### Proposed design (for approval)

**Preferred approach: reuse the same fail-closed backend helper**

1. Expose a small authenticated API (or reuse payment-run sync helper via a dedicated route), e.g.  
   `POST /api/uae/ap/mark-ops-paid` that calls the same `_mark_invoice_payment_status` used by payment runs.
2. Mark Paid UI / `markAsPaid`:
   - Keep: settle JE first via `/api/uae/ap/settle-invoice` (unchanged).
   - Replace: direct Supabase `.update().eq('id')` with the backend sync call, passing `company_id` + `workspace_id`.
3. Behaviour parity with payment-run:
   - Prefer `id + company_id + workspace_id`.
   - Exactly 1 row → OK.
   - 0 rows → fail closed (`SYNC_ZERO_ROWS`); **do not** company-only fallback.
   - >1 rows → fail (`SYNC_MULTIPLE_ROWS`).
   - Missing `workspace_id` column → ownership-checked company-only only (existing helper path).
4. If settle succeeded but ops sync fails → surface error; leave invoice unset/partial in ops; ops use recon (`OPS_PAID_NO_SETTLE_JE` inverted case / control recon) — optionally set a client flag “JE posted, ops sync pending” (same mental model as payment-run).

**Impact**
- Files likely touched (only if authorised): `paymentService.ts`, `InvoiceDetailModal.tsx`, possibly `uae_accounting.py` + thin wrapper in `ap_payment_run_service.py` or `ap_settlement_service.py`.
- **Does not** change AP invoice recognition/posting.
- Tests to add: frontend/backend cases for zero-row / mismatch fail-closed Mark Paid sync.

**Approval required before implementation:** Yes — label **AUTH-H1**.

---

## Priority 2 — Database uniqueness for settlement JE references (H2)

### Current safeguard
Application-level: `SELECT … FOR UPDATE` on supporting `UAEPurchaseInvoice`, then `_find_settlement_je` by `reference` + sources `AP_SETTLEMENT` | `ap_payment_run`. Reference format: `{invoice_id}|{idempotency_key}` (max 100 chars).

Harness already expects: `UNIQUE (reference, source)` as `uq_je_reference_source` in `backend/scripts/verify_ap_gl_harness.py`.

### Pre-migration duplicate check (staging first; read-only)

```sql
-- Staging only — do not run on production without separate authorisation
SELECT tenant_id, company_id, source, reference, COUNT(*) AS n, array_agg(id) AS je_ids
FROM uae_journal_entries
WHERE status = 'posted'
  AND source IN ('AP_SETTLEMENT', 'ap_payment_run')
  AND reference IS NOT NULL
  AND reference <> ''
GROUP BY tenant_id, company_id, source, reference
HAVING COUNT(*) > 1
ORDER BY n DESC;
```

Also check blank/null references among settlement sources (should be rare).

### Proposed constraint design (for approval)

| Option | Constraint | Pros | Cons |
|--------|------------|------|------|
| **A (recommended)** | Unique index on `(tenant_id, company_id, source, reference)` WHERE `status = 'posted'` AND `reference <> ''` AND `source IN ('AP_SETTLEMENT','ap_payment_run')` | Matches settle lookup; allows drafts/reversals | Partial unique index (Postgres) |
| **B** | Unique `(reference, source)` as in harness | Simple | Ignores tenant/company; weaker multi-tenant isolation |
| **C** | Unique on full table `(reference, source)` without filter | Hard fail on any dup | May block legitimate non-settlement reuse of reference strings |

**Recommended:** Option **A**, via a **new Alembic revision** (not 029/030), applied to **staging only** after duplicate report is empty (or duplicates remediated).

**Impact**
- Concurrent double-insert races that bypass app lock would fail at DB with unique violation → map to idempotent response or `JE_FAILED`.
- Must not alter recognition JE (`AP_INVOICE`) uniqueness.
- Requires explicit migration authorisation (**AUTH-H2**).

**Approval required before implementation / staging migrate:** Yes — **AUTH-H2**.

---

## Priority 3 — Operational runbook (H3)

### A. `executed_sync_pending`

**Meaning:** All settlement JEs for the run posted in GL; one or more Supabase Paid updates failed.

| Step | Action |
|------|--------|
| 1 | Open payment run; confirm `status = executed_sync_pending` and inspect `extra.supabase_sync_failures`. |
| 2 | Call `POST …/payment-runs/{run_id}/retry-sync` (or UI equivalent). |
| 3 | Success → status becomes `executed`; verify Supabase `payment_status` / `Paid`. |
| 4 | Persistent failure → check workspace_id on invoice, company match, RLS/service-role key. |
| 5 | Run `GET /api/uae/ap/control-reconciliation?company_id=…` — expect no `OPS_PAID_NO_SETTLE_JE` once synced; if JE exists and ops still unpaid, fix ops only (no second settle). |
| 6 | **Do not** re-execute the run (would attempt settle again; idempotent keys should no-op, but status gates block). |

### B. `execute_aborted`

**Meaning:** One or more invoices settled, then a later item failed; run stopped; bank export blocked.

| Step | Action |
|------|--------|
| 1 | Read `extra.execute_aborted` and `extra.settlements` for which invoices have JEs. |
| 2 | For settled items: confirm JE + outstanding; sync Paid via retry path or Mark Paid sync (once H1 fixed) if ops lag. |
| 3 | For failed item: fix root cause (recognition missing, bank invalid, overpay, period lock, supporting AP missing). |
| 4 | Remaining invoices: create a **new** payment run or settle individually — do not assume re-execute of aborted run works without status repair. |
| 5 | Bank file / remittance: only after run is `executed` or `executed_sync_pending` resolved to executed (aborted stays blocked). |
| 6 | Recon: confirm control diff and no duplicate settlement JEs. |

### C. Escalation
- Accounting: unexpected control diff or duplicate JE references.  
- Eng: unique violation after H2, persistent `SYNC_ZERO_ROWS`, period lock.

**Deliverable:** This section is the v0 runbook; promote to ops wiki when staging-signed.  
**Approval:** Informational — **AUTH-H3** = accept runbook wording (no code).

---

## Priority 4 — Staging environment & schema checklist (B1 / B2)

### Environment (staging only)

| # | Check | Pass criteria |
|---|--------|----------------|
| E1 | Postgres (not SQLite) `DATABASE_URL` | Connect; `SELECT version()` ≥ 14 recommended (16 preferred) |
| E2 | `SUPABASE_URL` + `SUPABASE_SERVICE_ROLE_KEY` | Backend can read `invoices` / `companies` |
| E3 | Non-default `SECRET_KEY` | Not the repo `dev-local-secret-key-…` string |
| E4 | `VITE_API_URL` → staging API | Mark Paid settle hits staging |
| E5 | CORS / auth cookies / workspace headers | Settle returns 401/403 correctly when unauthenticated |
| E6 | CoA leaves 1001–1004 exist (or JE accepts code/name) | Settle with each leaf succeeds |

### Schema (verify only — no new migration without AUTH-H2)

| # | Check | Pass criteria |
|---|--------|----------------|
| S1 | `uae_journal_entries` / `uae_journal_lines` | Present |
| S2 | `uae_purchase_invoices.outstanding` | Present |
| S3 | Alembic revision includes **029** and **030** | `alembic current` / `alembic_version` shows ≥ 030 |
| S4 | `ap_payment_runs` / items tables | Present; status column VARCHAR |
| S5 | Duplicate settlement query (§ Priority 2) | **0 rows** before unique index |
| S6 | Do **not** apply unauthorised migrations | 029/030 only if missing and **separately** authorised for staging |

### Staging data hygiene
- Use dedicated workspace / company / vendors / invoices labelled `STAGING-APS1-*`.
- No production data copies with PII unless approved.
- Tear down or mark test entities after sign-off.

**Approval to configure staging env:** **AUTH-STAGING-ENV** (ops/infra — not a code change).

---

## Priority 5 — Staging functional test matrix (B3)

Use dedicated staging records. Record: invoice id, JE id, run id, screenshots/API responses, recon JSON.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| F01 | Create AP invoice | Create draft invoice in staging company | Draft exists |
| F02 | Post / recognition | Approve + post to GL | Posted `AP_INVOICE` JE; supporting PI with outstanding = total |
| F03 | Reject settle before recognition | Try Mark Paid / settle without recognition JE | `RECOGNITION_JE_MISSING` / not approved — no JE |
| F04 | Full settle Mark Paid | Settle full outstanding; bank blank | Cr **1002**; outstanding 0; ops Paid (after H1: workspace-safe) |
| F05 | Partial settle | Settle amount &lt; outstanding | Outstanding reduced; ops partial |
| F06 | Duplicate same key | Repeat settle same idempotency key | `duplicate: true`; **one** JE; outstanding unchanged |
| F07 | Second partial different key | New key for remainder | Second JE; outstanding → 0 |
| F08 | Bank 1001 | Explicit leaf | Cr 1001 |
| F09 | Bank 1002 | Explicit | Cr 1002 |
| F10 | Bank 1003 | Explicit | Cr 1003 |
| F11 | Bank 1004 | Explicit | Cr 1004 |
| F12 | Invalid bank | 1000 or unknown | Reject; no JE |
| F13 | Payment run happy path | Approve + execute run with valid bank leaf | Settlements + ops Paid; status `executed` |
| F14 | Payment run sync fail simulation | Force sync failure (bad workspace) | `executed_sync_pending`; JE exists; retry-sync recovers |
| F15 | Payment run partial abort | Mid-run settle failure | `execute_aborted`; bank export blocked; prior JEs retained |
| F16 | Control reconciliation | After F04–F15 | No unexpected CONTROL_DIFF / DUPLICATE / OPS_PAID_NO_SETTLE_JE |
| F17 | Concurrent same-key (staging PG) | Two settle requests same key | One JE; one duplicate (re-run PG suite against staging DB) |
| F18 | Cross-workspace Mark Paid | Invoice of other workspace, same company_id if possible | Settle/ops update **rejected** (depends on H1) |
| F19 | Overpay | amount &gt; outstanding | Rejected |
| F20 | Period locked | Settle into locked period | Period error; no JE / rolled back |

**Automated regression (staging CI or local against staging URL):**
```
pytest tests/test_ap_slice1_settlement.py tests/test_ap_slice1_pg_concurrency.py
npx vitest run src/lib/ap-invoice/paymentBankMapping.test.ts
```
(with `AP_SLICE1_PG_URL` / `DATABASE_URL` pointing at **staging** Postgres only)

---

## Required approvals (gate list)

| ID | Decision | Blocks |
|----|----------|--------|
| **AUTH-STAGING-ENV** | Configure/verify staging Postgres, Supabase, secrets, frontend URL | Env checklist |
| **AUTH-H1** | Implement Mark Paid fail-closed ops sync (design above) | F18 / prod tenancy |
| **AUTH-H2** | Authorise staging duplicate scan + Alembic unique index (Option A) | H2 closure |
| **AUTH-H3** | Accept ops runbook v0 | Ops readiness |
| **AUTH-STAGING-TEST** | Execute matrix F01–F20; collect evidence pack | Staging sign-off |
| **AUTH-STAGING-SIGNOFF** | Independent review of staging evidence + balances | Prerequisite for any future prod request |
| **AUTH-PROD** | Explicit production deploy authorisation | **Not requested now** |

---

## Explicit non-goals (frozen)

- No production deploy or production migrations  
- No changes to AP invoice recognition / posting logic  
- No AR, Working Capital, or A1 work  
- No commit/push until a later authorised implementation phase  
- No expanding product scope until staging acceptance  

---

## Suggested sequence after approvals

1. **AUTH-STAGING-ENV** → complete E1–E6, S1–S5  
2. **AUTH-H3** → publish runbook to ops  
3. **AUTH-H1** → implement + test Mark Paid ownership (separate commit when authorised)  
4. **AUTH-H2** → duplicate scan → staging migration if clean  
5. **AUTH-STAGING-TEST** → matrix + PG suite on staging  
6. **AUTH-STAGING-SIGNOFF** → then, and only then, discuss production  

---

## Stop

This document is the deliverable for the Controlled Staging Readiness Phase.  
**Awaiting your approvals (especially AUTH-H1 / AUTH-H2 / AUTH-STAGING-ENV) before any remediation code or schema work.**
