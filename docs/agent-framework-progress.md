# Core finance completion and finance agents: progress

Last updated 28 December 2026. Branch `feature/agent-framework`, based on `31c393d`. Committed locally: `1823bce` and `309b4ad`. The release preparation followed in the next commit. The branch is pushed to GitHub; nothing is merged or deployed.

**Current status: [release readiness report](release-readiness.md).** The sections below describe the state at `309b4ad`, except where noted.

| Phase | Status |
|---|---|
| 1. Core finance acceptance | Staging checks pass. Production checks remain (see Outstanding). |
| 2. Agent framework | Built and tested. |
| 3. Six finance agents | Built and tested with a stand-in for the AI model. **Never run with a live AI model.** |
| 4. Agent Management Centre | Built at `/agent-center` and checked in a browser on synthetic data. |
| 5. Integrated testing | Passes, with the limits listed below. |

## Final acceptance, 28 December 2026

| # | Task | Result |
|---|---|---|
| 1 | Reminders | **Done.** Invoices covered by the customer's unallocated receipts are not chased |
| 2 | Ambiguous receipts | **Done.** An equal amount alone is never treated as proof; it goes to a person |
| 3 | Separation of duties | **Done.** On by default. For agent requests it cannot be switched off |
| 4 | Six agents on one framework | **Verified** by tests for every agent |
| 5 | Claude API for staging | **Prepared.** Checked against a local stand-in, not the real API |
| 6 | Live AI test | **Not run: needs your key.** The suite is ready and was rehearsed with mocked answers |
| 7 | Supabase invoices | **Partly verified.** Real client and real data API on a local copy. Not a hosted project |
| 8 | TypeScript errors | **Reviewed.** 223 down to 182; the ones that broke finance screens are fixed |
| 9 | Plan for 038 and 039 | **Prepared and rehearsed** on a throwaway copy. Not run in production |
| 10 | Regression | **Passes** (below) |

Guides: [live test setup](live-test-setup.md), [production plan](production-plan-038-039.md).

| Suite | Result |
|---|---|
| Backend tests, without month-end close | 2139 passed, 0 failed |
| Month-end close tests | 62 passed, 0 failed |
| Staging PostgreSQL tests, including 6 on the local Supabase copy | 196 passed, 0 failed |
| Frontend tests | 76 passed, 0 failed |
| Frontend production build | Succeeds |
| TypeScript check | 182 errors, none in the Agent Management Centre |

The 54 live AI checks are skipped in this run.

### Rules now in force

- **Who paid** is taken from the invoice number on the receipt or the customer recorded with it. If a customer's cash could pay some of their invoices but not all, those are held for review. A receipt too small to pay an invoice in full does not stop its reminder.
- `run_dunning` runs when someone calls it from the app or an outside scheduler. The backend has no built-in schedule for it.
- **Bank lines** are matched on amount and date only when exactly one bank line and one ledger line fit. Automatic receipt matching needs the invoice number or the customer's name.
- **Separation of duties for the month-end close** can still be switched off by an owner. Companies that already saved it as off stay off; the production plan lists how to find them. Super admins can no longer approve a close they started.

### Defects found and fixed in this round

| Area | Defect |
|---|---|
| Payment runs | Asked the invoice store for four columns that no SQL file in this repository creates, so eligibility failed on a store built from it. **Check whether production has them** |
| Payment runs | Read at most 1,000 invoices per company |
| Payment status update | Did not check the workspace when the invoice store has no workspace column |
| Reminders and forecast | Only the first 20 unallocated receipts were considered |
| AP invoice detail screen | Tax and file details showed labels without values |
| AR invoice extraction screen | Never found the workspace, so an invoice could not be saved |
| Secrets | `.env.staging` was not ignored by git, although its template said so |
| Claude SDK | The version was open-ended; the next install would have broken older modules that send `temperature`. Now kept below 1.0 |

### TypeScript errors that remain

| Area | Count | Note |
|---|---|---|
| GulfTax | 85 | Not part of this work |
| `ap-invoices/ca-firm` | 38 | Unused files with wrong import paths |
| AP screens and helpers | 26 | Type definitions only, as far as reviewed |
| Other modules | 29 | Three FP&A pages used an undefined `workspaceId`. Fixed since |

## Phase 1: defects found on staging and fixed

Thirteen of the first 20 acceptance tests failed. All 20 pass now (`tests/test_staging_phase1_acceptance.py`).

| Area | Defect | Fix |
|---|---|---|
| Payment run | A partly paid invoice was paid in full again | Pays only what the subledger still owes |
| Payment run | One invoice could be in two open runs, or twice in one run | Refused, and run creation is locked per company |
| Bank matching | A date-only match could take the ledger line another bank line named by reference | Reference matches run first over the whole statement |
| Bank matching | An AI guess was recorded as a completed match | Recorded as a suggestion for a person to confirm |
| Receipt matching | A bank line was marked matched although no receipt was posted | Marked as a suggestion |
| Receipt matching | Another company's bank lines could be changed | Limited to the company |
| Receipt matching, reminders | Posted invoices were left out | Included |
| Reminders | Re-running sent the same reminder again | Same level at most once in 7 days; escalation still goes out |
| Reminders | Emails contained a placeholder link, `pay.example.com` | Uses `AR_PAYMENT_LINK_BASE` if set, otherwise refers to the bank details on the invoice |
| Receivables | Draft and cancelled invoices counted as receivable | Excluded from ageing, forecasts and reminders |

## How the agents work

- Code: `backend/app/services/agent_framework/`. API: `/api/agent-center`. Tables: migration `039_agent_framework` (six new tables, no change to existing ones).
- Instructions are versioned files in `instructions/`. Each run stores the version and hash it used.
- Finance figures come from the existing calculation services. The model chooses which tools to call and writes the explanation.

| Agent | Can ask a person to approve |
|---|---|
| Bank Reconciliation | Linking a bank line to a posted ledger line |
| AP Intelligence | Creating a **draft** payment run |
| AR Intelligence | Sending one reminder email; allocating a posted receipt to invoices |
| Working Capital | Nothing; it reports only |
| Financial Reporting and Variance | Nothing; it reports only |
| CFO Intelligence | Nothing; it can consult the other five agents if they are enabled |

## Controls

- No agent tool can post, pay, send or approve. Read tools run in a read-only PostgreSQL transaction.
- An approved action runs once, through the existing service, after the facts are checked again. If they changed, it fails and nothing happens.
- An approved payment run is still a draft. It needs the normal submit, approve and execute steps.
- The person who requested an action can never approve it. The manager limit from AI month-end close also applies here.
- Figures and references the tools did not return are sent back once for correction, then marked as unconfirmed.
- Agents are off until an owner or finance manager enables them for a company. Limits apply per run and per day, for cost and number of runs.
- A reminder is refused while an unallocated receipt covers the invoice or may do so.
- A platform admin can stop every agent at once, or set `AGENTS_HALTED=true` on the server.
- Contact details, bank account numbers, tax numbers and staff identities are not sent to the model. Names, invoice numbers, amounts and bank descriptions are.
- The mock model is labelled on every result and refused in production.

## Limits of the testing

- No AI key was available. Tool choice, wording, speed and real cost with a live model are untested.
- The invoice store was simulated in most tests. Six tests used the real client and data API on a local copy, never a hosted project.
- Windows blocked a scikit-learn file on the test computer, so a stand-in was used. Features that depend on it were not exercised.
- `test_ap_slice1_pg_concurrency.py` drops tables, so it was run only on a throwaway database. PPKG tests were left out as instructed.

## Outstanding

1. The live AI test, once a staging key is available.
2. The Supabase test on an isolated hosted project.
3. A genuine production invoice, payment and AP control reconciliation. No fictitious payments.
4. Migration 038 in production. Migration 039 needs it first.

## To deploy (needs the founder's approval)

Follow the [production plan](production-plan-038-039.md). Do not run `deploy/ec2/setup-ec2.sh`: it applies both migrations without asking.

Screenshots: [agents](evidence/agent-centre/agents.jpg), [run](evidence/agent-centre/run.jpg), [approvals](evidence/agent-centre/approvals.jpg), [configuration](evidence/agent-centre/configure.jpg).
