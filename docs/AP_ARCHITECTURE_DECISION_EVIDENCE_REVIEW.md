# AP Architecture Decision Evidence Review

**Date:** 10 December 2026  
**Scope:** Documentation-only review of D-AP-01 to D-AP-04  
**Implementation:** Not authorised  
**Account selection:** None. `3001` and `2100` are not declared correct or incorrect.

This review inspects account definitions, journal construction, posting intent, and store relationships. Code paths show current behaviour; they are not accounting approval. Live opening and closing balances were not queried.

## D-AP-01 — Ownership matrix

The proposed split of operational workflow, payment-run processing, and posted accounting records is a review draft, not an approved matrix.

| Object | Evidence of current owner | Identifier used | Review conclusion |
| --- | --- | --- | --- |
| Invoice intake / workflow | InvoiceFlow UI reads and writes Supabase `invoices` | Supabase `invoices.id`; `invoice_number` | Supports proposed operational owner, pending approval |
| Payment-run invoice set | Payment Run Center selects RDS `ap_invoices` | RDS `ap_invoices.id`; unique on tenant + company + invoice_number | RDS IDs are not proven equal to Supabase invoice IDs |
| Invoice accounting entry | Approve-and-post writes UAE JE `source=AP_INVOICE` | JE reference = invoice_id or invoice_number; `UAEPurchaseInvoice` keyed by tenant + invoice_number | Posted JE is the accounting record; invoice_number matching is weaker than a stable invoice ID |
| Vendor operational profile | Supabase `vendors` with bank-change history | Vendor UUID; invoices store `vendor_name` text | Operational master exists; invoice linkage is name-based |
| Accounting vendor | `UAEVendor` created/matched on post | Name match: `UAEVendor.name ILIKE` first 20 characters of vendor_name | Not a stable vendor ID |
| Payment execution | `payment_log` on Mark Paid, and `ApPaymentRun.journal_entry_id` on execute | UTR / run_number / JE id | Owner cannot be confirmed from current behaviour |
| Bank settlement actual | Payment run can export a bank-file CSV | vendor_name, IBAN, amount, invoice reference | CSV is a payment instruction, not bank-statement evidence |
| AP outstanding | `UAEPurchaseInvoice.outstanding` set to invoice total at post | Purchase invoice row | No evidence that Mark Paid or payment-run execute reduces this field |

Still required:

- Confirm whether RDS `ap_invoices` is a mirror, a second workflow store, or a payment projection.
- Confirm how RDS invoices are populated from InvoiceFlow, and what happens if the row is missing.
- Confirm payment-execution owner: `payment_log`, payment run, bank file, or a future execution record.
- Confirm bank reconciliation source and matching keys.

## D-AP-02 — Mark Paid policy

Mark Paid is operational recording. It does not create a settlement journal, confirm bank settlement, or reduce `UAEPurchaseInvoice.outstanding`.

| Action | What is recorded | Accounting effect | Lifecycle gap |
| --- | --- | --- | --- |
| Invoice detail Mark Paid | status Paid, payment_status paid, UTR, method, bank, proof, paid_at; `payment_log`; `audit_logs` | None | Looks like settlement to operations while AP remains on the ledger |
| Payment calendar `markAsPaid` | payment_status paid, payment_reference, paid_at, status Paid | None | Thinner than detail Mark Paid; still labelled paid |
| Schedule payment | payment_status scheduled and scheduled_payment_date | None | Matches proposed Scheduled meaning |
| Payment run execute | RDS invoice marked Paid; run status executed; JE auto-posted; `journal_entry_id` stored | Dr `2100` / Cr `1000` for run gross total | Execution, accounting settlement, and bank confirmation currently collapse into one step |

Whether Mark Paid becomes a restricted status-correction function, or is replaced by controlled payment confirmation, remains a business decision.

| Proposed status | Exists today? | Current nearest equivalent |
| --- | --- | --- |
| Approved | Yes | Invoice approval / posted flags |
| Scheduled | Yes | payment_status scheduled |
| Initiated | No | Bank-file download after execute, not a status |
| Processing | No | Not modelled |
| Executed | Partial | Payment run status executed; Mark Paid uses Paid |
| Bank reconciled | No | No AP payment-to-bank match status |
| Accounting settled | Partial | Payment-run JE posted; Mark Paid has no JE |

## D-AP-03 — Control account evidence

No account is selected.

### Account master descriptions

| Chart / source | Code | Name in that source | Notes |
| --- | --- | --- | --- |
| UAE seeded chart (`uae_coa_service.UAE_COA`) | `3001` | Trade Payables | Liability / Current Liability; VAT applicable |
| UAE seeded chart | `2100` | Not present | Seeded UAE accounts jump from 2000-series assets to 3000 Current Liabilities |
| UAE seeded chart | `3020` | Accrued Expenses | Used by AI Close GRNI proposals |
| UAE seeded chart | `1000` | CURRENT ASSETS | Header. Payment-run settlement credits `1000` Cash/Bank |
| UAE seeded chart | `1002` | Cash at Bank - ENBD | Leaf cash account used by UAE demo seeds |
| InvoiceFlow `default_coa_mapping` | `2100` | Accounts Payable | Labelled AP control |
| InvoiceFlow COA template | `2100` | Accounts Payable | Liability, IAS 1 |
| IFRS seed migration 032 | `2100` | Accounts Payable | Liability |
| India Ind AS seed 033 | `2100` | Sundry Creditors | Different market chart |
| India accounting seed | `2100` | Advance from Customers | Same code, different meaning |
| IFRS sample statements | `2100` | Short-term Loans | Same code, different meaning |
| IFRS statement generator mapping | `2100` | Treated as accrued expenses in mapping heuristics | Reporting remap, not UAE AP control |
| Pipeline demo chart | `2001` | Trade Payables | Third AP naming convention |
| UAE classification prompt | `2100-2199` | Described as Trade Payables | Generic range text; does not match seeded UAE `3001` naming |

### Journal construction examples

These are code and seed examples, not live trial-balance extracts.

| Example | Debit | Credit | Intent visible in source |
| --- | --- | --- | --- |
| AP invoice post, recoverable VAT (unit test INV-1) | `7140` Professional Fees 1,000.00; `1110` VAT Recoverable 50.00 | `3001` Trade Payables 1,050.00 | Recognise expense, recover input VAT, credit trade payables |
| AP invoice post, blocked VAT (unit test INV-2) | `7140` 1,050.00 | `3001` 1,050.00 | Gross expense including irrecoverable VAT; still credits `3001` |
| Legacy InvoiceFlow GL remap | Invoice `gl_code` `2100` maps to `3001` | Payable credit remains `AP_PAYABLE_CODE` `3001` | Fix 3 treats InvoiceFlow `2100` as a legacy alias onto UAE `3001` when used as an invoice GL code |
| UAE demo opening balances (`seed_prabu_demo`) | Cash / inventory / PPE | `3001` Trade Payables 95,000 and 25,000 | Opening AP is seeded on `3001`, not `2100` |
| Payment-run execute | `2100` Accounts Payable, run gross total | `1000` Cash/Bank, run gross total | Settle AP and credit cash; names come from payment-run constants |
| AI Close AP agent | Reads InvoiceFlow invoices | Notes ledger `3001` after approve/post | States payables control reconciliation is not performed |

### Is `2100` a payment clearing account?

No repository evidence supports treating `2100` as a payment clearing account. In InvoiceFlow it is named Accounts Payable and labelled AP control. In payment-run execution it is debited as Accounts Payable, which is settlement behaviour, not clearing. The UAE seeded chart has no `2100` account and no dedicated AP payment-clearing account in the inspected CoA list.

### Partial payments, credit notes, reversals, failed payments

| Case | Evidence | Implication |
| --- | --- | --- |
| Partial payments | Payment-run items use invoice `total_amount`; Mark Paid writes the invoice total | No partial-settlement accounting path found for AP |
| AP credit notes | AR credit-note services exist; no equivalent AP vendor credit-note settlement path found | Control-account treatment for vendor credits is undefined |
| Reversals | Generic `reverse_journal_entry` exists | Payment-run execute has no reversal or unpay path after posted settlement |
| Failed payments | Execute marks invoices paid and auto-posts the JE in the same service call | Bank rejection after execute is not modelled |

### Balances

Opening and closing balances for `3001` and `2100` were not read from a live ledger. Demo seeds show opening Trade Payables on `3001`. Live balance comparison remains an acceptance item before finance-owner approval.

### Finance-owner confirmation required

- Which account is the AP control account for UAE companies.
- Whether InvoiceFlow `2100` remains an operational mapping only.
- Whether payment settlement must debit the same account credited at invoice recognition.
- Whether `1000` Cash/Bank is acceptable for payment settlement.
- Treatment of partial payments, vendor credits, reversals, and failed payments.
- Company and currency applicability, because India and IFRS charts reuse `2100` with different meanings.

## D-AP-04 — Synchronisation contracts

Current integrations use local idempotency checks and logs. They do not implement the proposed event contract (event ID, idempotency key, retry count, correlation reference, durable failure queue).

| Flow | Current behaviour | Failure handling observed | Contract gap |
| --- | --- | --- | --- |
| Invoice approve to UAE GL | Idempotent if an `AP_INVOICE` journal already exists for the invoice | GL exception rolls back JE and records `gl_error`; `je_posted` is not trusted alone | No durable event record or retry queue |
| GL posted flag back to Supabase | `mark_invoice_je_posted` after JE exists | Failure is logged; posting can still be considered successful | Partial completion is not raised as an owned exception |
| Orphan `je_posted` flag | Cleared when no matching UAE journal exists | Repair is opportunistic on next post attempt | Not a monitored reconciliation queue |
| GulfTax dual write | Sync after approve; classifier mirror on failure | Returns ok false and logs; AP post can continue | Secondary-store failure can be non-blocking |
| VAT return entry insert | Attempted during invoice post | Exception logged and swallowed | Silent secondary failure relative to the invoice post result |
| Frontend GL post failure cache | Failed posts stored in browser localStorage | Capped list, client-local | Not an operational exception register |
| Company identity sync | Workspace to AP company linking | Lookup/update failures logged as warnings | No idempotency or owner for unresolved company mismatches |
| Payment run execute | Blocked unless status is approved; stores `journal_entry_id` | Same-run double execute is status-gated | Does not prevent Mark Paid and payment-run settlement both occurring |

## Reconciliation readiness

| Layer | Can it be evidenced today? | Blocker |
| --- | --- | --- |
| Invoice operational to accounting | Partial | JE reference exists after post; orphan flags have occurred historically |
| Invoice to payment run | Partial | Payment-run items store RDS invoice_id; cross-store ID equality is unproven |
| Payment run to execution | Partial | Execute uses run totals; bank file is generated after execute |
| Payment execution to bank | No | No bank-actual match status for AP payments |
| AP subledger to GL | No | Control reconciliation is not performed; control-account identity is unresolved |
| Secondary stores | Partial | No exception ageing, owner, or mismatch register |

## Decision status after evidence review

| Decision | Status |
| --- | --- |
| D-AP-01 Ownership | Evidence gathered; payment execution, bank settlement, and vendor identity remain unconfirmed |
| D-AP-02 Mark Paid | Evidence supports separating operational paid status from accounting settlement; restrict versus replace remains open |
| D-AP-03 Control account | Unresolved. Live balances and finance-owner sign-off still required |
| D-AP-04 Sync contracts | Design only. Current failure handling includes logged, swallowed, and client-local failures |

Documentation-stage acceptance is not complete. M1 implementation remains unauthorised.

## Handoff

Next Claude Code session should continue from this evidence review and the M1 readiness assessment. Do not start M1 coding, dual-store cutover, A1/AP-08, staging UAT, or production deployment without separate explicit approval.
