# Production plan: migrations 038 and 039

**Status: prepared, not executed.** Every step on production needs the owner's explicit approval first.

| Migration | What it does | Existing data |
|---|---|---|
| `038_ar_cash_allocations` | Adds one table, `uae_cash_allocations`, with four indexes and a unique key | Not changed |
| `039_agent_framework` | Adds six `agent_*` tables | Not changed |

039 cannot be applied without 038. Receipt allocation in the current code already needs 038.

## Rehearsal, 28 December 2026

Done on a throwaway copy of the staging database (13,530 ledger lines), since deleted.

| Check | Result |
|---|---|
| 038, then 039 | About 1.3 seconds each, including start-up |
| Ledger line count, debit and credit totals, and checksum | Identical before, after and after rollback |
| Rollback to 037 | Succeeded |
| Upgrade while another session held the ledger table | Stopped after the 5-second lock limit; nothing was left behind |

Production has different data, versions and traffic, so repeat the rehearsal on a restored production snapshot (step 2).

## Do not use `setup-ec2.sh` for this

`deploy/ec2/setup-ec2.sh` runs `alembic upgrade head`, which applies both migrations without asking or backing up. It also upgrades system packages and restarts the service. Use the steps below.

## 1. Check first (read only)

On the EC2 server, in `backend/` with the virtual environment active. `$DB` is the production connection string; type it into the session, never into a file or chat.

```bash
alembic current
psql "$DB" -c "select to_regclass('uae_cash_allocations'), to_regclass('agent_configs')"
psql "$DB" -c "select workspace_id, company_id, updated_by from ai_close_controls where not require_segregation"
psql "$DB" -Atc "select count(*), sum(debit), sum(credit), md5(string_agg(id::text||debit||credit, ',' order by id)) from uae_journal_lines"
```

Continue only if:

- `alembic current` shows `037_ap_settlement_je_uniqueness`. If it shows anything older, stop: other migrations are pending and need their own review.
- Both table names come back empty. If one exists, stop: it was created outside the migrations.
- Debits equal credits. Keep this line; it is compared again later.

The third query lists companies where separation of duties for the month-end close was saved as off. The new default does not change saved settings, so an owner must decide on each one.

## 2. Back up and prove the backup

1. Take a manual RDS snapshot named `before-038-039-<date>` and wait until it is available.
2. Take a logical copy as well, and store it encrypted, outside the web server:
   `pg_dump "$DB" -Fc -f before-038-039.dump`
3. Restore the snapshot to a temporary RDS instance. Run steps 3 and 4 there first. Delete it afterwards.

## 3. Apply

Choose a quiet time. Stop imports and payment runs. Users can stay signed in; creating the tables briefly blocks new journal entries and sales invoices.

```bash
export PGOPTIONS="-c lock_timeout=5s -c statement_timeout=60s"
alembic upgrade 038_ar_cash_allocations
alembic upgrade 039_agent_framework
alembic current
unset PGOPTIONS
```

- Name each revision. Do not use `head`.
- If a step reports a lock timeout, nothing was applied. Wait and run it again.
- Repeat the ledger query from step 1. The line must be identical, unless users posted entries meanwhile.

Then deploy the backend, then the frontend. Migrate before deploying.

## 4. Smoke tests

| # | Check | Expected |
|---|---|---|
| 1 | `/health` | Database connected |
| 2 | Sign in; open AP, AR, Working Capital and CFO for one company | Same figures as before |
| 3 | AR and AP control reconciliation | Same differences as before |
| 4 | Agent Management Centre | Opens; every agent is off |
| 5 | Sign in as a user of another workspace | The first company cannot be seen |
| 6 | `journalctl -u finreportai` | No new errors |
| 7 | Turn on one agent for one company with a $0.50 limit and run it | Completes; ledger query unchanged |
| 8 | Approve your own agent request | Refused |

Checks 1 to 6 change nothing. Checks 7 and 8 store agent history only. The genuine transaction test (one real invoice and payment) comes after these and is done by the owner.

## 5. Undo

| Situation | Action |
|---|---|
| Agents misbehave | Turn them off in the centre, or set `ENABLE_AGENT_SCHEDULER=false` and restart. No database change |
| New code has a fault | Deploy the previous release. Leave the tables; the old code ignores the agent tables |
| 039 must be removed | `alembic downgrade 038_ar_cash_allocations`. **Deletes all agent history and approvals** |
| 038 must be removed | Only if `select count(*) from uae_cash_allocations` is 0: `alembic downgrade 037_ap_settlement_je_uniqueness` |
| Ledger line differs without an explanation | Stop using the app and restore the snapshot. Entries made after it are lost, so this is the owner's decision |

Once receipts have been allocated, do not remove 038: it holds the record of which receipt paid which invoice.
