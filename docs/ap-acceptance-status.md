# AP Intelligence: acceptance status (22 December 2026)

**Staging: accepted by the product owner.** 367 AP tests pass (the destructive concurrency test is excluded).
Invoice posting, settlement, duplicate and overpayment protection, and control reconciliation were checked
through the API on staging with a simulated invoice record.

**Production:** the settlement guard index `uq_je_ap_settlement_ref` was added on 22 December 2026.
Production acceptance is pending.

## Remaining items
1. Genuine production invoice: upload, approval, posting.
2. Genuine payment confirmation and AP control reconciliation. No fictitious payments.
3. Payment-run testing.
4. Bank statement matching.
