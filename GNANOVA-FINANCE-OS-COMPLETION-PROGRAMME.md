# GNANOVA Finance Intelligence OS — Official Completion Programme

**Status:** Adopted as programme of record (2026-12-15)  
**Basis:** `AP-SLICE1-FINANCE-OS-PRODUCT-AUDIT.md` + agreed architecture  
**Git foundation (AP Slice 1):** `a0a320a` — frozen until M1 gates clear  
**Rule:** Preserve FinReportAI; extend modules — **do not rebuild**

---

## Product

**One** customer-ready Finance Intelligence OS:

| Module | Journey |
|--------|---------|
| **AP** | Invoice → Approval → Posting → Payment → Reconciliation |
| **AR** | Invoice → Posting → Receipt → Cash application → Collections |
| **WC** | AP + AR + Bank → Cash position → 13-week forecast |
| **CFO / AI CFO** | P&L → BS → CF → Budget → Variance → Insights |

---

## Source-of-truth architecture (non-negotiable)

| Layer | System | Owns |
|-------|--------|------|
| General Ledger | **PostgreSQL** | Posted JEs, periods, financial balances |
| AP / AR operations | **Supabase** | Invoices, approvals, receipts, statuses |
| Bank / cash | Bank + recon | Balances, cash transactions |
| Working Capital | Derived | Verified AP + AR + bank |
| CFO / AI CFO | Derived | Reporting from verified financials only |

**Forbidden:** competing ledgers, silent demo substitution, autonomous journal posting.

---

## Milestones

| ID | Milestone | Exit criteria (summary) |
|----|-----------|-------------------------|
| **M1** | AP operational acceptance | Staging gates + H1 + H2 + recon UI + F-matrix; AP foundation signed |
| **M2** | AR Slice 1 acceptance | Customer-to-cash + tenancy/idempotency + AR↔GL recon |
| **M3** | Unified Working Capital | Transaction-driven 13-week + DSO/DPO/CCC from real open items + cash |
| **M4** | Live CFO Intelligence | Statements/budget/variance/group from verified ledger sources |
| **M5** | Integrated Finance OS acceptance | End-to-end customer-ready sign-off |

**Current phase: M1.**

---

## M1 — Immediate (AP) — do not bypass

Still required before claiming AP complete:

1. Independent reviewer decision on **existing Supabase exception** (or separate staging project).  
2. Staging env verification (Postgres staging + configured secrets; no prod RDS).  
3. **AUTH-MIGRATE-STAGING** for 029/030 on staging PG only (when authorised).  
4. **AUTH-H1** Mark Paid workspace-safe ops update.  
5. **AUTH-H2** settlement JE uniqueness.  
6. AP control reconciliation UI (thin).  
7. **AUTH-STAGING-TEST** F01–F20 + concurrency.  
8. Staging sign-off → only then discuss production.

**Not authorised now:** AR/WC/CFO implementation starts, production deploy, commits for new work until M1 items are gated.

---

## Sequence after M1

`M1 AP` → `M2 AR` → `M3 WC` → `M4 CFO` → `M5 Integrated acceptance`

Effort guide from audit: ~11–17 eng weeks / ~3–5 months with review gates (**estimate only**).

---

## Preserve

- AP InvoiceFlow workflow (do not replace).  
- AP Slice 1 settlement + payment-run controls on `a0a320a`.  
- UAE AR post + receipt services.  
- Period controls, workspace model, CFO source labels, group/GL paths.

---

## Stop line for agents

Until M1 reviewer gates progress: no AR/WC/CFO build-out, no production changes, no architecture rewrites.
