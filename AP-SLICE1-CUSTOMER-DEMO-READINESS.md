# GNANOVA PRO — AP Slice 1 Customer Demo Readiness (Read-Only Audit)

**Date:** 2026-12-15  
**Git:** `a0a320a` (pushed, unchanged)  
**Mode:** Read-only — no code changes, migrations, Supabase writes, deploy, or AR/WC/A1  
**Live UI:** Frontend/API were **not running** on localhost (5173/3006/8000 timed out) → **no live screenshots captured**

---

## Executive verdict

| Goal | Result |
|------|--------|
| Credible **customer demo** of AP InvoiceFlow screens | **YES — strong** (dashboard, list, upload, approvals, detail modal) |
| Live demo of **Mark Paid → settlement JE → bank leaf → recon** | **CONDITIONAL** — needs staging/API + reviewer exception or isolated writes |
| Claim **production-ready** | **NO** |

**Demo readiness score (customer presentation, not production):** **7.5 / 10**

You can show a polished AP product journey today with **read-mostly / pre-seeded** demo data. Full live settlement accounting should be scripted carefully or deferred until the Supabase exception / staging Postgres schema is cleared.

---

## 1. Customer demo scorecard

| # | Customer-facing capability | UI route / entry | Code status | Demo safely now? | Needs writes? |
|---|----------------------------|------------------|-------------|------------------|---------------|
| 1 | AP invoice dashboard | `/ap-invoices` | Present (`Dashboard.tsx` + widgets) | **Yes** (view) | Read Supabase |
| 2 | Invoice listing (number, vendor, amount, due, status) | `/ap-invoices/list` | Present (`InvoiceList` + table) | **Yes** (view) | Read |
| 3 | Invoice create / upload / docs | `/ap-invoices/upload` + detail modal | Present | **Partial** — upload writes | Upload = write |
| 4 | Invoice detail / edit | `InvoiceDetailModal` | Present | **Yes** (view) | Edit = write |
| 5 | Approval workflow | Approvals tab + `/ap-invoices/approvals` | Present (`MyApprovals`, approve handlers) | **Partial** | Approve = Supabase write |
| 6 | Post / recognition to GL | Backend `ap_invoice_post_service` + UAE flows | Backend intact; UI paths via approve/post | **Partial** | Writes Postgres + often ops |
| 7 | Mark Paid + bank 1001–1004 | Detail modal Select + `settleApInvoice` | Present on `a0a320a` | **No live until exception/API** | Settle = Postgres JE + Supabase Paid |
| 8 | Full / partial settlement | Settle API + outstanding | Backend + UI gate | Same as 7 | Writes |
| 9 | Settlement JE visibility | JE id returned; journals at `/uae-full/journals` | API returns `journal_entry_id` / `je_reference` | **Yes if pre-posted JEs exist** | View journals = read |
| 10 | AP outstanding / aging | `/ap-invoices/aging`, UAE suite KPIs | Present | **Yes** (view) | Read |
| 11 | Control reconciliation | API `GET /api/uae/ap/control-reconciliation` | **Backend only — no dedicated AP UI page found** | **API/demo slide only** | Read API |
| 12 | Payment runs | `/ap-invoices/payment-run*` | Present | **Partial** (list/detail UI) | Execute = heavy writes |
| 13 | Payment-run Slice 1 statuses | `executed_sync_pending`, `execute_aborted`, retry-sync | **Backend yes; UI badges omit new statuses; no Retry Sync button found** | **Show as roadmap / API** | — |
| 14 | Payment log | `/ap-invoices/payment-log` | Present | **Yes** (view) | Read |

---

## 2. What you can demonstrate **without** Supabase settlement writes

Safe “customer theatre” path (read / light navigation):

1. Login → **Dashboard** KPIs and pipeline.  
2. **Invoice List** — filter by status; open an existing **Approved** demo invoice.  
3. Walk **Approval** history / tabs on the detail modal (do not click Approve if you must avoid writes).  
4. Show **AP Aging**, **Payment Calendar**, **Payment Log**, **Vendors**.  
5. Open **Payment Runs** list (do not Execute).  
6. Optionally open **Journal Entries** (`/uae-full/journals`) if demo GL already has recognition/settlement samples.  
7. Narrate Mark Paid bank Select (1001–1004) on the dialog **without confirming** — or use screenshots/pre-recorded clip.

**Avoid clicking in a live prospect session until exception approved:** Confirm payment, Execute payment run, Post to GL, Approve (if it updates live demo you care about).

---

## 3. What **requires** isolated staging / writes

| Action | Systems touched | Blocker today |
|--------|-----------------|---------------|
| Mark Paid confirm | Staging Postgres JE + existing Supabase Paid | Reviewer Supabase exception + staging API/`DATABASE_URL` + schema |
| Partial settle | Same | Same |
| Payment-run Execute | Postgres run + settle + Supabase sync | Same + UI gaps for sync-pending |
| Control recon live | Postgres + Supabase scan | Same; **no first-class UI** |
| Concurrent/idempotency story | Postgres | Staging PG schema |

---

## 4. Missing UI / workflow gaps (demo honesty)

| Gap | Impact on customer demo |
|-----|-------------------------|
| **No AP Control Reconciliation screen** | Finance-control story is API/backend only — use a prepared recon JSON screenshot or Journals + Aging narrative |
| **Payment Run UI** missing `executed_sync_pending` / `execute_aborted` badge styles and **Retry Sync** | Do not deep-dive failure recovery in UI; mention backend safeguards |
| **Payment Run New** bank field is free text, not 1001–1004 Select | Prefer Mark Paid bank Select for the bank-leaf story |
| **Live screenshots** | App not running this audit — start local demo env before the meeting for capture |
| **Anon key empty** in `frontend/.env` | May block login until local env filled (operator task; no secrets in this report) |

---

## 5. Recommended **15-minute** customer demonstration sequence

| Min | Screen | What you say | Click? |
|-----|--------|--------------|--------|
| 0–1 | Login / home | “AP InvoiceFlow inside FinReportAI — UAE-ready AP” | Login |
| 1–3 | `/ap-invoices` Dashboard | Pipeline, spend, approvals at a glance | Navigate only |
| 3–6 | `/ap-invoices/list` | Invoice #, supplier, amount, due, status | Open one prepared invoice |
| 6–9 | Invoice detail | OCR/fields, PO/GRN match, documents, approval trail | Tabs only |
| 9–11 | Approvals / status story | Draft → Processing → Approved → Posted → Paid | Prefer pre-staged statuses |
| 11–13 | Mark Paid dialog (**don’t confirm** unless cleared) | Bank leaves ENBD/FAB/ADCB map to GL 1002–1004; settle posts Dr 3001 / Cr bank | Open dialog |
| 13–14 | Journals / Aging | Recognition Cr 3001; settlement clears payable; aging drops | View |
| 14–15 | Payment Runs (list) | Batch payables with approval → execute | No Execute |
| Close | One slide | “Production deploy not claimed; accounting Slice 1 shipped in Git (`a0a320a`)” | — |

**Backup if live settle is authorised later:** one `STAGING-APS1` invoice, blank bank → 1002, show JE ref toast + journal line.

---

## 6. Safe demo data requirements

| Need | Recommendation |
|------|----------------|
| Companies | 1–2 demo companies; label clearly |
| Vendors | 3–5 suppliers with realistic names |
| Invoices | Mix of Draft, Processing, Approved, Paid — **prefix** `DEMO-` / `STAGING-APS1-` |
| Supporting docs | 1 PDF/image on an Approved invoice |
| Optional GL | Pre-seeded recognition JE for one Approved invoice (if Postgres available) |
| Do not use | Real customer TRNs, real bank UTRs, production RDS |

---

## 7. Screenshots

**Not captured** — no local frontend/API responded during this audit.

**To capture before the demo (operator):**

```text
http://127.0.0.1:5173/ap-invoices
http://127.0.0.1:5173/ap-invoices/list
http://127.0.0.1:5173/ap-invoices/approvals
http://127.0.0.1:5173/ap-invoices/payment-run
http://127.0.0.1:5173/ap-invoices/aging
http://127.0.0.1:5173/uae-full/journals
```

Store under Desktop `AP-SLICE1-DEMO-SCREENSHOTS/` (optional; do not commit secrets).

---

## 8. Governance reminder

| Item | Status |
|------|--------|
| This audit | Read-only complete |
| Existing Supabase exception | Still **pending reviewer** for settle/Paid writes |
| Migrations / H1 / H2 / F01–F20 | Held |
| Production | NO-GO |
| Git | Unchanged at `a0a320a` |

---

## Stop

Customer demo readiness report delivered.  
**Next for you:** start the app locally, seed/label demo invoices, rehearse the 15-minute script **without** Confirm payment until reviewer exception (if you need live settle).
