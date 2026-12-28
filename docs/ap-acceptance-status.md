# AP Intelligence: acceptance status (22 December 2026)

**Staging: accepted by the product owner.** 367 AP tests pass (the destructive concurrency test is excluded).
Invoice posting, settlement, duplicate and overpayment protection, and control reconciliation were checked
through the API on staging with a simulated invoice record.

**Production:** the settlement guard index `uq_je_ap_settlement_ref` was added on 22 December 2026.
Production acceptance is pending.

## Remaining items
1. Genuine production invoice: upload, approval, posting.
2. Genuine payment confirmation and AP control reconciliation. No fictitious payments.

## Update, 28 December 2026
Payment runs and bank statement matching pass on staging with synthetic companies and a simulated invoice record,
after fixes that are not yet deployed. See [agent-framework-progress.md](agent-framework-progress.md).
