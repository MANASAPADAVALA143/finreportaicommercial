# Core finance completion and finance agents: progress

Last updated 28 December 2026. Branch `feature/agent-framework`, based on `31c393d`. Nothing is committed, pushed or deployed.

| Phase | Status |
|---|---|
| 1. Core finance acceptance | Staging checks pass. Production checks remain (see Outstanding). |
| 2. Agent framework | Built and tested. |
| 3. Six finance agents | Built and tested with a stand-in for the AI model. **Never run with a live AI model.** |
| 4. Agent Management Centre | Built at `/agent-center` and checked in a browser on synthetic data. |
| 5. Integrated testing | Passes, with the limits listed below. |

## Test results

Final run, 28 December 2026:

| Suite | Result |
|---|---|
| Backend tests | 2,186 passed, 0 failed |
| Staging PostgreSQL tests (port 55434, synthetic companies) | 167 passed, 0 failed |
| Frontend tests | 75 passed, 0 failed |
| Frontend production build | Succeeds |
| TypeScript check | 223 errors, all there before this work; none in the new files |

New tests: 55 for the framework and agents on staging, 15 for the API, 20 for Phase 1.
Six scheduler tests that failed before this work were out of date and are repaired.
Migration 039 was applied, rolled back and re-applied on staging only.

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
- The separation-of-duties and manager-limit settings from AI month-end close also apply here. **Separation of duties is off unless a company turns it on.**
- Figures and references the tools did not return are sent back once for correction, then marked as unconfirmed.
- Agents are off until an owner or finance manager enables them for a company. Limits apply per run and per day, for cost and number of runs.
- A reminder is refused if an unallocated receipt names the invoice or equals its balance, because the customer may have paid.
- Customer email addresses and bank account numbers are not sent to the model. Names, invoice numbers, amounts and bank descriptions are.
- The mock model is labelled on every result and refused in production.

## Limits of the testing

- No AI key was available. Tool choice, wording, speed and real cost with a live model are untested.
- The invoice store (Supabase) was simulated.
- Windows blocked a scikit-learn file on the test computer, so a stand-in was used. Features that depend on it were not exercised.
- `test_ap_slice1_pg_concurrency.py` was not run because it drops tables. PPKG tests were left out as instructed.
- The automatic reminder job (`run_dunning`) does not yet have the "may already have paid" check. Only the agent's emails do.

## Outstanding

1. A live AI test on staging, with a low cost limit.
2. A genuine production invoice, payment and AP control reconciliation. No fictitious payments.
3. Migration 038 in production. Migration 039 needs it first.

## To deploy (needs the founder's approval)

1. Back up the production database, then apply 038 and 039. `deploy/ec2/setup-ec2.sh` runs `alembic upgrade head`, **which applies both without asking**.
2. Set `ANTHROPIC_API_KEY` on the server only. Optional: `ANTHROPIC_MODEL`, `AR_PAYMENT_LINK_BASE`, `ENABLE_AGENT_SCHEDULER`.
3. Deploy backend, then frontend. Without migration 039 the centre answers "not installed" and the rest of the app is unaffected.
4. Turn on separation of duties for each company, then enable one agent for one company.
5. To undo: disable the agents or set `ENABLE_AGENT_SCHEDULER=false`. Downgrading 039 deletes the agent history.

Screenshots: [agents](evidence/agent-centre/agents.jpg), [run](evidence/agent-centre/run.jpg), [approvals](evidence/agent-centre/approvals.jpg), [configuration](evidence/agent-centre/configure.jpg).
