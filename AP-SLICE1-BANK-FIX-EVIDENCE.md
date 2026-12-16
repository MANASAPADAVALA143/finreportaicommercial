AP Slice 1 — Mark Paid bank leaf correction (uncommitted)
Against candidate: d5ff377
Generated: 2026-12-14T18:50:03.8103027+05:30
PATCH_SHA256: 046F87884E743C0A1AACD28303BD8954FA7E420D0A1A1FF054C7D1570B53B4B6

## Issue
Mark Paid captured payment_bank but did not pass bank_account_code to settle-invoice; JE always credited default 1002.

## Fix (AP Slice 1 only)
- paymentBankGl.ts: explicit UI→GL mapping (1001–1004); unknown throws
- paymentService.ts: sends bank_account_code via buildSettleInvoicePayload
- InvoiceDetailModal: Select of approved leaves; passes bankAccountCode into settleApInvoice
- Blank selection omits code → backend default 1002 only
- Backend tests: settle with 1003/1004 credits selected leaf, not 1002
- Frontend vitest: mapping + payload include/omit/reject

## Tests
Backend full AP Slice 1: 45 passed (see AP-SLICE1-BANK-FIX-SUITE-OUTPUT.txt)
Frontend: 6 passed (see AP-SLICE1-BANK-FIX-FRONTEND-TEST-OUTPUT.txt)

## Governance
No commit, push, merge, deploy, or production migrations.
