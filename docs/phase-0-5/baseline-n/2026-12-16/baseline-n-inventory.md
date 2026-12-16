# Baseline N inventory (AP-critical)

Verified on `ap-slice1-baseline-n-verify` after schema-only rebuild.

| Object | Status |
|--------|--------|
| `rbac_users.id` / `rbac_companies.id` | uuid |
| `workspace_members` | present; `user_id` uuid; FKs to `workspaces` and `rbac_users`; unique `(workspace_id, user_id)`; role `workspacerole` |
| `workspace_user_roles` | FKs `fk_wur_workspace`, `fk_wur_user`; unique `uq_ws_user_module` |
| `workspaces.id` | varchar |
| `ap_payment_runs` | 030 columns present |
| `ap_payment_run_items` | FK to runs |
| `uae_journal_entries` / lines / PI / accounts | present in dump |
| Public tables | 204 |
| `alembic_version` | `036_baseline_n` |
| Users on verify DB | 0 |
