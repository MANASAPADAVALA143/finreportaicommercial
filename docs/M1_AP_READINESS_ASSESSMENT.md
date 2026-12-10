# M1 AP Readiness Assessment

**Date:** 10 December 2026  
**Mode:** Read-only repository assessment  
**Implementation:** Not authorised  
**Status:** M1 is not ready for implementation authorisation

This assessment maps existing Accounts Payable modules, data stores, Mark Paid versus payment execution, AP-to-GL reconciliation, and remaining hold dependencies. No code, SQL, schema, configuration, staging, or production changes were made as part of the assessment itself.

## Verdict

InvoiceFlow is strong on intake, matching, approval, and UAE GL/tax posting. Procure-to-Pay is not closed for M1.

Critical gaps:

1. Three concurrent AP stores without an approved ownership contract.
2. Mark Paid updates operational status and `payment_log` without a settlement journal.
3. Invoice posting credits `3001`; payment-run execution debits `2100`.
4. AP-to-GL payables control reconciliation is not performed.

A1 / A1-MIG / AP-08 / P2-SEC / dual-store cutover / staging / production / commits remain gated. A1 and AP-08 are not named artefacts in this repository; they stay gated by programme rule.

## Existing AP inventory

| Capability | Status | Evidence |
| --- | --- | --- |
| Invoice capture (upload / email / WhatsApp / OCR) | Strong | `ap-invoices` UI; SES + WhatsApp intake routers |
| PO / GRN + three-way match | Partial | Supabase tables + match services; not a full procurement workflow |
| Approvals + post to UAE GL/tax | Present | approve-and-post → JE credit `3001` + GulfTax sync |
| Vendor master + bank-change controls | Present (Supabase) | `vendors` / `vendor_history`; vendor risk UI |
| Payment schedule + Mark Paid | Operational only | `paymentService` + `payment_log`; no settlement JE |
| Payment Run execute + bank file | Present (RDS) | `ap_payment_run_service.execute_run` → Dr `2100` / Cr `1000` |
| AP subledger ↔ GL control recon | Missing | AI Close AP agent: recon not performed |
| Single authoritative AP store | Missing | Supabase `invoices` + RDS `ap_invoices` + `uae_purchase_invoices` |

## Three-store AP architecture

| Store | Role |
| --- | --- |
| Supabase `invoices`, POs, GRNs, vendors, `payment_log` | Primary InvoiceFlow operational path. Mark Paid and scheduling write here. |
| RDS `ap_invoices`, `vendors`, `ap_payment_runs` | Partial mirror / API path. Payment Run Center reads `ApInvoice`. |
| UAE GL `uae_journal_entries`, `uae_purchase_invoices` | Accounting records after approval. |

Optional secondary representations: GulfTax dual-write after approve; Zoho/QBO bill push.

### De facto ownership today

| Financial object | De facto owner today | Gap |
| --- | --- | --- |
| AP invoice workflow | Supabase `invoices` | RDS `ap_invoices` also used for payment runs |
| Vendor master | Supabase `vendors` (+ `UAEVendor` on post) | No single stable ID across stores |
| Payment status / Mark Paid | Supabase `invoices` + `payment_log` | Does not create ledger settlement |
| Payment execution + settle JE | RDS `ApPaymentRun` → UAE JE | Disconnected from Mark Paid / Supabase operational status |
| Posted AP balance | UAE GL (`3001` on invoice post) | Settle JE uses `2100`, not `3001` |

## Mark Paid vs payment execution

| Flow | Location | Behaviour | GL impact |
| --- | --- | --- | --- |
| Mark Paid (detail) | `InvoiceDetailModal.confirmMarkPaid` | Updates Supabase status/payment fields; inserts `payment_log` | None |
| Mark Paid (calendar) | `paymentService.markAsPaid` | Sets `payment_status=paid`, `status=Paid` | None |
| Schedule | `schedulePayments` | Sets `payment_status=scheduled` | None |
| Payment Run Execute | `ap_payment_run_service.execute_run` | Marks RDS `ApInvoice` paid; posts Dr `2100` / Cr `1000`; stores `journal_entry_id` | Yes |

## AP-to-GL reconciliation

Approve/post creates deterministic JEs (expense + VAT `1110` + AP `3001`) and mirrors `UAEPurchaseInvoice`. That is posting, not control reconciliation.

The AI Close AP agent states that payables control reconciliation is not performed because invoices reach ledger `3001` only after approve/post. No dedicated AP subledger ↔ trial-balance recon API or report was found.

## Findings

| ID | Severity | Finding |
| --- | --- | --- |
| F1 | Critical | Three concurrent invoice stores without explicit ownership contract |
| F2 | Critical | Mark Paid bypasses controlled payment execution and settle JE |
| F3 | Critical | Invoice post credits `3001`; payment run debits `2100` |
| F4 | Critical | No AP↔GL payables control reconciliation |
| F5 | High | Vendor identity not stable across Supabase / RDS / `UAEVendor` |
| F6 | High | Payment Run eligible set reads RDS; calendar Mark Paid writes Supabase |
| F7 | Medium | Three-way match present but PO lifecycle incomplete |
| F8 | Medium | GulfTax dual-write after approve; secondary-store failure contract undocumented |
| F9 | Low | India purchase path parallel to UAE InvoiceFlow |

## Recommended next authorisation at assessment time

Do not authorise M1 coding from this assessment alone. First complete documentation of ownership, Mark Paid policy, AP control-account evidence, and secondary-store failure contracts.

See also: `docs/AP_ARCHITECTURE_DECISION_EVIDENCE_REVIEW.md`.
