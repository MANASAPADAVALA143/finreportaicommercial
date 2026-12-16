# GNANOVA FinReportAI — Complete Finance OS Product Audit (Read-Only)

**Date:** 2026-12-15  
**Git HEAD:** `a0a320a` (unchanged)  
**Objective:** Establish what exists toward one customer-ready Finance Intelligence OS (AP → AR → WC → CFO), without building a new app or demo-only product.  
**Governance:** Read-only — no code, SQL, migrations, Supabase writes, commits, pushes, or deployments.

### Classification key
| Code | Meaning |
|------|---------|
| **1** | Fully implemented and tested |
| **2** | Implemented but not integration-tested / staging-accepted |
| **3** | Partially implemented |
| **4** | UI only / mock or sample data |
| **5** | Missing |
| **6** | Security or accounting blocker |

---

## Executive summary

FinReportAI is already a **large multi-module finance platform**, not an empty shell. The strongest production-shaped foundation is **UAE GL + AP InvoiceFlow + AR UAE routes**, with **dual stores**: Postgres (ledgers/JEs) and Supabase (ops invoices/auth).

| Layer | Reality today | Customer-ready? |
|-------|---------------|-----------------|
| **AP Intelligence** | Core lifecycle + Slice 1 settlement **pushed**; staging/controls incomplete | **Foundation yes; ops acceptance no** |
| **AR Intelligence** | Substantial UAE AR (invoice, post, receipt JE, aging, dunning, CN) | **Strong code; needs Slice-style acceptance** |
| **Working Capital** | Fragmented: FPA sample 13-week; AI Close 30/60/90; group WC KPI | **Not a unified WC product yet** |
| **CFO / AI CFO** | Mix of live group/GL paths and explicit demo/upload paths | **Partial — must not claim single ledger AI** |
| **One source of truth** | Designed as GL-in-Postgres + ops-in-Supabase | **Architecturally coherent; dual-write risks remain** |

**Strategic recommendation (unchanged roadmap):** Finish **AP operational acceptance** (staging + H1/H2 gates) → **AR Slice acceptance** (receipts/cash app parity with AP controls) → **Working Capital bridge** (AP+AR+bank → real 13-week) → **CFO layer** fed only by verified ledger/group snapshots.

---

## A. AP Intelligence

| Feature | Class | Evidence / notes |
|---------|-------|------------------|
| Invoice dashboard & list | **2** | `/ap-invoices`, `/list` — live Supabase InvoiceFlow UI |
| Create / upload / documents | **2** | `/upload`, detail modal |
| Validation / matching (PO/GRN) | **2–3** | Match UI in `InvoiceDetailModal`; depth varies by data |
| Approval workflow | **2** | Approve paths + `/approvals`; Supabase status writes |
| Recognition / post to GL (Dr expense / Cr 3001) | **2** | `ap_invoice_post_service` + supporting PI; Slice 1 depends on this |
| Mark Paid + bank leaves 1001–1004 | **2** | `a0a320a` UI Select + `settle-invoice`; **staging not accepted** |
| Full / partial settlement + outstanding | **2** | `ap_settlement_service`; unit + prior PG tests; staging schema pending |
| Idempotency / concurrency | **2** | FOR UPDATE + PG evidence historically; re-prove on staging |
| Payment runs | **3** | UI + execute backend; UI weak on `executed_sync_pending` / retry-sync |
| Bank export / remittance | **3** | Backend blocks aborted; UI download paths exist |
| AP control reconciliation | **3** | API `GET /api/uae/ap/control-reconciliation` — **no dedicated AP UI** |
| Multi-workspace security | **3 / 6** | Payment-run sync fail-closed; Mark Paid ops update still id-only (**H1**) |
| Unique JE safeguard | **6** (until H2) | App lock only; no DB unique yet |

**Preserve:** InvoiceFlow UX; recognition post; Slice 1 settle service; do **not** replace AP workflow.

**AP critical path to “module done”:** staging env exception → migrate staging PG → H1 → H2 → F01–F20 → ops runbook — then freeze AP as foundation.

---

## B. AR Intelligence

| Feature | Class | Evidence / notes |
|---------|-------|------------------|
| Customer / sales invoices UI | **2** | `frontend/src/pages/uae-full/ARInvoices.tsx` |
| Create / classify / PDF extract | **2–3** | `uae_ar_routes` create, classify, extract-pdf |
| Approve & post to GL + VAT | **2** | `ar_invoice_post_service`, `/approve-and-post` |
| Send invoice | **2–3** | `/send-invoice` |
| Record payment / receipt JE | **2** | `ar_receipt_service` — atomic JE `AR_RECEIPT` + invoice update, FOR UPDATE style |
| Auto-match / cash application | **3** | `/auto-match-payment`, `/record-payment` — needs E2E acceptance like AP |
| Credit notes | **2–3** | Routes list/void; full CN lifecycle depth TBD in UAT |
| Aging | **2** | `ar_aging_service`, `/aging` |
| Dunning / collections | **2–3** | `/run-dunning`, `ARDunning.tsx`, CFO `ARCollectionsLive` |
| Customer risk | **2–3** | `ar_customer_risk_service`, `ARCustomerRisk.tsx` |
| Recurring invoices | **3** | Templates generate-due |
| AR control recon (ops vs GL) | **5–3** | No AP-equivalent recon productization found |
| Slice-level PG concurrency suite for receipts | **5** | Receipt service has locking; dedicated PG suite like AP Slice 1 not seen |

**Preserve:** UAE AR post + receipt atomicity patterns; reuse period controls / cash leaf discipline from AP.

**AR next after AP:** “AR Slice 1” acceptance — receipts, allocation, idempotency, tenancy, recon, staging matrix.

---

## C. Working Capital Intelligence

| Feature | Class | Evidence / notes |
|---------|-------|------------------|
| Entity AP/AR outstanding views | **2–3** | AP aging, AR aging, UAE finance suite KPIs |
| Bank balances | **3** | Group intelligence bank vs GL cash; bank recon pages |
| Consolidated cash position | **3** | Group Command Centre KPIs; architecture canvas notes gaps |
| 13-week cash forecast (transaction-driven) | **4** | `ForecastingEngine.tsx` explicitly: “sample figures, not live” |
| AI Close cash forecast 30/60/90 | **3** | `ai_close/agents.py` — limited by missing ageing inputs |
| AP+AR+bank unified WC module | **5** | No single WC product surface wiring all three as SoT |
| DSO/DPO/CCC as group WC bridge | **3–5** | Partial entity metrics; group bridge called out as missing in architecture docs |

**Preserve:** Do not invent a second cash ledger; extend group/GL cash + AP/AR schedules into one forecast.

---

## D. CFO Intelligence / AI CFO

| Feature | Class | Evidence / notes |
|---------|-------|------------------|
| Group / entity performance | **2–3** | `/cfo/group`, `group_intelligence_service` |
| Consolidation | **2–3** | `/consolidation`, Phase 97 integrity work in repo history |
| P&L / BS / CF (three-statement) | **4–3** | `ThreeStatement.tsx` banner: DEMO DATA / scenario assumptions |
| Budget vs actual | **3–4** | FPA budget pages + group budget reasons; mixed sources |
| Variance analysis | **3** | `/fpa/variance*` — depends on loaded/upload data |
| FP&A suite | **3–4** | Strong UI; cashflow tab sample; M02.1 scoped storage isolation shipped |
| CFO Services assistant | **4→2** | Explicit demo/upload/ledger modes; `cfoServicesIntegrity` prevents silent demo substitution |
| AI CFO Command Centre | **3** | `/ai-cfo` routes; workforce/investments; live vs illustrative varies |
| Anomaly / insights | **3–4** | AP anomaly + CFO insights; verify per source label |
| Autonomous posting | **5 / 6** | Must remain approval-controlled — do not add autonomous JE posting |

**Preserve:** Source labelling (demo vs upload vs ledger); group intelligence from GL; never silently substitute mock for ledger.

---

## E. Architecture

| Area | Class | Notes |
|------|-------|-------|
| Financial SoT (posted JEs in Postgres) | **2** | `uae_journal_entries` / lines — authoritative for GL |
| Ops subledger (Supabase invoices) | **2** | InvoiceFlow / AR ops statuses — must reconcile to GL |
| Competing sources of truth risk | **6** if ignored | Dual-write without recon → AP Slice 1 recon + H1 exist to mitigate |
| Accounting periods | **2** | `assert_period_open`, `AccountingPeriod`, system sources include AP/AR |
| Workspace / company isolation | **3 / 6** | Mostly present; AP Mark Paid H1 gap; AR tenancy must be audited similarly |
| Audit trails | **2–3** | AP audit log, payment_log, JE source/reference |
| Approval controls | **2–3** | Invoice/payment-run approvals; JE approval for manuals |
| ERP / external integrations | **3** | Integrations pages, GulfTax, Tally-related CA firm pages — uneven maturity |
| Data lineage | **3** | JE `source`/`reference`; FP&A upload lineage weaker |

**Approved architecture to preserve:** Domain ownership, authoritative periods, controlled ledger posting, one GL — no duplicate ledgers.

---

## Critical defects & dependencies (cross-module)

1. **AP staging / exception gates still open** — blocks honest “AP complete” claim.  
2. **H1 Mark Paid tenancy** — accounting+security blocker for production AP.  
3. **H2 settlement uniqueness** — accounting integrity for concurrent settle.  
4. **No AP recon UI** — controllers need a screen, not only API.  
5. **WC 13-week is sample in FPA** — cannot sell as transaction-driven WC yet.  
6. **CFO surfaces mix demo and ledger** — customer messaging must follow source badges.  
7. **AR lacks AP-equivalent acceptance pack** — code ahead of governance.  
8. **Dual store** — every module must define Postgres vs Supabase ownership explicitly.

---

## What must be preserved

- AP InvoiceFlow screens and lifecycle (do not replace).  
- `ap_settlement_service` / payment-run Slice 1 behaviour on `a0a320a`.  
- UAE AR post + `ar_receipt_service` atomic receipt pattern.  
- Period control service + system JE sources.  
- CFO integrity helpers (no silent demo figures).  
- Group intelligence / consolidation paths tied to GL.  
- Frozen architecture decisions (domain SoT, periods, approvals).

---

## AP → AR → WC → CFO completion roadmap

### Phase 0 — AP operational acceptance (current)
- Staging exception + AUTH-MIGRATE-STAGING + H1 + H2 + F01–F20 + recon UI lite  
- **Exit:** AP Slice 1 signed for staging/ops; production still separate gate  

### Phase 1 — AR Intelligence Slice 1
- Customer-to-cash: invoice → post → receipt/cash app → aging → dunning  
- Tenancy, idempotency, recon (mirror AP lessons)  
- **Exit:** AR acceptance pack green  

### Phase 2 — Working Capital Intelligence
- Wire AP schedules + AR schedules + bank/GL cash into **one** 13-week forecast  
- Replace FPA sample cashflow for “live company” mode  
- Group WC bridge (DSO/DPO/CCC)  
- **Exit:** WC forecast cites real open items + cash  

### Phase 3 — CFO Intelligence / AI CFO
- Feed dashboards from verified GL/group snapshots only  
- Budget/variance on same SoT  
- AI answers require source=ledger|upload|demo labels; no autonomous posting  

---

## Prioritised implementation backlog (high level)

| Priority | Item | Depends on |
|----------|------|------------|
| P0 | AP staging schema + exception + H1/H2 + matrix | Reviewer gates |
| P0 | AP control recon UI (thin) | AP API |
| P1 | AR receipt/cash-app acceptance + tenancy audit | AP lessons |
| P1 | AR ops↔GL recon | AR receipts |
| P2 | Transaction-driven 13-week WC | AP+AR open items + bank |
| P2 | Group WC / cash runway cards | Group intelligence |
| P3 | CFO three-statement from live GL (retire demo default) | Stable close/GL |
| P3 | AI CFO ledger-only mode hardening | Group snapshots |
| P4 | Payment-run UI for sync-pending / retry | AP backend |

---

## Estimated completion effort (indicative, 1 senior full-stack + reviewer gates)

| Phase | Effort | Calendar (serial) |
|-------|--------|-------------------|
| AP ops acceptance (P0) | 1–2 weeks | 2–4 weeks with approvals |
| AR Slice 1 acceptance | 3–5 weeks | After AP P0 |
| WC intelligence | 3–4 weeks | After AR open-item feeds |
| CFO live statements + AI hardening | 4–6 weeks | After WC/GL trust |
| **Total to “credible Finance OS”** | **~11–17 engineering weeks** | **~3–5 months** with governance |

*(Estimates exclude ERP connectors, multi-country tax edge cases, and net-new AI models.)*

---

## Customer-readiness assessment

| Claim | Verdict |
|-------|---------|
| “We have a real AP product with settlement in Git” | **Yes** (`a0a320a`) |
| “AP is operationally accepted / prod-ready” | **No** |
| “AR customer-to-cash works in code” | **Largely yes** — needs acceptance |
| “Working capital 13-week is live from AP+AR+bank” | **No** (sample/partial) |
| “CFO dashboards are always live ledger” | **No** — mixed demo/upload/ledger |
| “One integrated Finance OS, customer-ready end-to-end” | **Not yet** — strong foundations, finish sequence |

---

## Governance / stop

- Read-only audit complete.  
- No code or data changes.  
- Do not start AR/WC implementation until AP foundation validation gates progress (per agreed sequence).  
- Architecture decisions preserved.

**Next product move:** clear AP staging/H1/H2 gates, then open an **AR Slice 1** plan mirroring AP acceptance — not a new application.
