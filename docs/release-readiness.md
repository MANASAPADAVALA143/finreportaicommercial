# Release readiness: finance agents and migrations 038/039

28 December 2026. Branch `feature/agent-framework`.

## Verdict: not ready for production

The code passes its tests, and the release has been rehearsed on a throwaway copy. Four things are missing, and each needs the owner:

1. **The state of the production database is unknown.** It may have no migration history, which would block 038 and 039.
2. **There is no confirmed production backup**, and none has been restored.
3. **The agents have never run on a real AI model.**
4. **Invoices have never been tested against a hosted Supabase project.**

## The ten tasks

| # | Task | Result |
|---|---|---|
| 1 | Real infrastructure in the plan | **Done.** Render, Supabase and Vercel. AWS steps removed and old guides marked retired |
| 2 | Backup and restore procedure | **Prepared.** Proven on local Supabase PostgreSQL, not on the production project |
| 3 | Writes stopped during verification | **Done in rehearsal.** Nothing could write, including browsers that use Supabase directly |
| 4 | 038 succeeds but 039 fails | **Verified.** The release script undoes both |
| 5 | Kill switch | **Done** for the six agents, however they are started. See the limit below |
| 6 | `workspaceId` errors | **Fixed and tested** on all three pages |
| 7 | AP TypeScript errors | **Reviewed.** None affects payments or postings. One display fault remains |
| 8 | AP payment concurrency | **Done.** 13 tests; no double payment or overpayment, and no table is dropped |
| 9 | Staging for the 54 live AI checks | **Ready.** Needs only your key |
| 10 | Data sent to Claude | **Done** for the six agents |

## Tests

| Suite | Result |
|---|---|
| Backend, without month-end close | 2,143 passed. 54 live AI checks skipped |
| Month-end close | 62 passed |
| Staging PostgreSQL, including 6 on a local Supabase copy | 234 passed |
| Frontend | 80 passed; production build succeeds |
| Release rehearsal | 25 of 25 checks passed |
| TypeScript | 178 errors (182 before); none in the three FP&A pages or the Agent Centre |

The older AP concurrency test, which drops tables, was run on a throwaway database: 3 passed. PPKG tests were left out as instructed.

## Found and fixed in this round

- **Made-up budgets.** When Variance Analysis loaded ledger data, it invented the budget as 95% or 105% of actual. KPI Dashboard invented its revenue target the same way and rated every KPI "good". The crash had been hiding this. Variance Analysis now uses the uploaded budget, or says there is none; KPI Dashboard shows no target.
- **Made-up figures sent to AI.** The KPI insights prompt always included fixed sample figures, such as revenue of ₹33Cr. It now uses only the KPIs on screen.
- **New tables open to browsers.** In Supabase, the 038 and 039 tables would have been readable with the public key. Both migrations now close them.
- **Staging templates pointed at the live Supabase project.** They now ask for a separate test project.

## Limits to know before approving

- **The kill switch and the data filter cover the six agents only.** Older AI features (month-end close, CFO command centre, invoice reading, FP&A commentary and others) send data to Claude by their own routes and were not reviewed here. To stop those as well, remove the API key or suspend the Render service.
- **What the six agents send:** customer and supplier names, invoice numbers, dates, amounts, bank descriptions and account names. **Removed:** emails, phone numbers, bank account and IBAN numbers, tax numbers and staff identities. Names inside free text are not removed.
- **Test accounts.** Remove test accounts from production, or change their passwords, before release.
- **AP Payment Calendar** no longer marks due dates with dots. The payment data is correct.
- `scikit-learn` was replaced by a stand-in in these tests, because Windows blocked it on this computer.

## What is needed from the owner, in order

| | Action | Changes production? |
|---|---|---|
| 1 | Run `backend/release/038_039/1_check.sql` in the Supabase SQL Editor and share the result | No |
| 2 | Check **Database > Backups** in Supabase: which plan, and the date of the latest backup | No |
| 3 | Run the live AI test with a staging key (spending limit $4) | No |
| 4 | Create an empty Supabase test project and run the invoice test | No |
| 5 | Approve, or not, the [production plan](production-plan-038-039.md) after reviewing 1 to 4 | Yes, after approval |

Steps 3 and 4 are explained in [live test setup](live-test-setup.md).
