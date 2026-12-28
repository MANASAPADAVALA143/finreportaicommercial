# Production plan: migrations 038 and 039

**Status: prepared, not executed.** Every step on production needs the owner's explicit approval first.

| Migration | What it does | Existing data |
|---|---|---|
| `038_ar_cash_allocations` | Adds one table, `uae_cash_allocations` | Not changed |
| `039_agent_framework` | Adds six `agent_*` tables | Not changed |

Both close the new tables to browsers. Without that, anyone with the public Supabase key could read them.

## Where production runs

Checked on 28 December 2026 from the public pages only.

| Part | Provider | Evidence |
|---|---|---|
| Backend | Render, `finreportaicommercial.onrender.com` | Response headers |
| Database | Supabase PostgreSQL | `/health` reports `database_provider: supabase` |
| Frontend | Vercel, `finreportaicommercial.vercel.app` | Its code calls the Render address |

AWS (EC2, RDS) is not used. `deploy/ec2/`, `docs/GO_LIVE_PRODUCTION.md` and `docs/RDS_MIGRATION_STATUS.md` describe the old setup; do not follow them. Never run `deploy/ec2/setup-ec2.sh`: it applies every pending migration without asking.

## 1. Check first (read only)

In the Supabase dashboard, open **SQL Editor**, paste `backend/release/038_039/1_check.sql` and run it. It changes nothing. Keep the result.

- **Every row OK, or REVIEW and understood:** continue.
- **Any row STOP:** do not continue.

**Row 1 may well say STOP.** The ledger tables were probably created by the app at start-up, not by Alembic, so production may have no migration history. In that case 001 to 037 must be compared with the real tables and reviewed separately. Do not stamp the database as 037 to get past this check.

## 2. Back up and prove the backup

Do both. Neither replaces the other.

| | Supabase backup | Our own copy |
|---|---|---|
| Covers | The whole database, including sign-in accounts | The `public` tables only |
| Not included | Uploaded files | Sign-in accounts, uploaded files |
| How | Dashboard > Database > Backups | `scripts/release_backup.py` |

1. In the dashboard, look at **Backups**. The Free plan has none, so upgrade first. Paid plans keep daily backups; point-in-time recovery is a paid extra and is worth having for this change.
2. On a computer with Docker Desktop, from `backend/`:

   ```powershell
   python scripts/release_backup.py C:\secure-folder
   ```

   It asks for the connection string without showing it, saves a copy, restores that copy into a throwaway local database and compares every table's row count and the ledger checksum. Continue only if it ends with `VERIFIED`. The file is real financial data: keep it encrypted and out of git.
3. Restore production into a **new** Supabase project (**Restore to a new project**, paid plans). Never test a restore over production: it takes the project offline and discards later entries.
4. Run steps 3 to 5 of this plan on that new project first. Delete it afterwards, as it holds real data.

## 3. Stop all writes

1. In Render, turn off **Auto-Deploy**. In Vercel, make sure a merge does not go live by itself. Otherwise merging the branch deploys it before the database is ready.
2. In Render, **suspend** the backend. This stops the API, scheduled jobs and webhooks.
3. Run `2_freeze.sql` in the SQL Editor.

Suspending Render is not enough, because the browser app also writes straight to Supabase. The freeze makes the database read-only, removes the data API's access and closes open connections. Users cannot sign in or work until step 5.

If anyone was working after the backup in step 2, run the backup again now.

## 4. Apply and compare

| Order | Script | Must show |
|---|---|---|
| 1 | `3_fingerprint.sql` | Save the result |
| 2 | `4_apply.sql` | `039_agent_framework`, 7 new tables, closed to browsers: true |
| 3 | `3_fingerprint.sql` | Exactly the same values as the first time |

`4_apply.sql` is one transaction. If 039 fails, 038 is undone too, and the database is still at 037. It refuses to run if the database is not at 037 or not frozen. If it reports a lock timeout, nothing changed; run it again.

If the values differ, leave the freeze on and go to step 7.

## 5. Allow writes again

1. Run `6_unfreeze.sql`. The access it prints must match row 11 of the check in step 1.
2. In Render, set `AGENTS_HALTED=true`, so that no agent can run during the release.
3. Merge the approved branch, resume the service and deploy the backend. When `/health` is good, deploy the frontend.

## 6. Smoke tests

| # | Check | Expected |
|---|---|---|
| 1 | `/health` | Database connected, provider `supabase` |
| 2 | Sign in; open AP, AR, Working Capital and CFO for one company | Same figures as before |
| 3 | AR and AP control reconciliation | Same differences as before |
| 4 | Agent Management Centre | Says that all agents are stopped; every agent is off |
| 5 | Sign in as a user of another workspace | The first company cannot be seen |
| 6 | Render logs | No new errors |
| 7 | Remove `AGENTS_HALTED`, redeploy, turn on one agent for one company with a $0.50 limit and run it | Completes; ledger totals unchanged |
| 8 | Approve your own agent request | Refused |

Checks 1 to 6 change nothing. Checks 7 and 8 store agent history only. A genuine invoice and payment comes after these and is done by the owner.

## 7. Undo

| Situation | Action |
|---|---|
| Agents misbehave | **Stop all agents** in the centre, or set `AGENTS_HALTED=true` in Render |
| New code has a fault | Roll back to the previous deploy in Render and Vercel. Leave the tables; the old code does not need them removed |
| Migrations must be removed | Freeze, then `5_rollback.sql`. It refuses if anything has been stored in the new tables |
| Ledger values differ | Keep the freeze on. Compare with the verified copy, then restore to a **new** project and switch over. The owner decides |

A Render rollback does not restore old settings, and leaves Auto-Deploy as it was.

## Rehearsal, 28 December 2026

`scripts/rehearse_release.py` ran these same scripts on a throwaway copy of the staging ledger in Supabase's own PostgreSQL 17 image, with its data API. All 25 checks passed, in under a minute.

| Question | Result |
|---|---|
| Can anything write during the freeze? | No: not a connection opened earlier, the backend's login or any data API role |
| 039 fails after 038, in one script or one command | Both are undone; the database stays at 037 |
| 039 fails after 038, run as two commands | Stops cleanly at 038; 039 can be run again |
| Did existing data change? | Ledger values are identical after applying and after undoing |
| Can browsers read the new tables? | No |
| Does unfreezing restore access? | Yes |
| Does our own backup restore? | Yes, with every row and checksum |

**Not proven:** anything on the real production project. Its size, version, permissions and extra tables may differ, which is why step 2 repeats the rehearsal on a restored copy.

Sources for the provider steps: [Supabase backups](https://supabase.com/docs/guides/platform/backups), [restore to a new project](https://supabase.com/docs/guides/platform/clone-project), [Render rollbacks](https://render.com/docs/rollbacks), [Render deploys](https://render.com/docs/deploys).
