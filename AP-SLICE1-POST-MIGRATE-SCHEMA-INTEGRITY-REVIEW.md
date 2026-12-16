# AP Slice 1 — Post-Migration Schema Integrity Review

**Mode:** READ-ONLY  
**Date:** 2026-12-15  
**Target:** `127.0.0.1:55433` / `ap_slice1_staging` / `ap-slice1-staging-pg` only  
**Git foundation (frozen):** `a0a320a`  
**Alembic marker:** `030_ap_payment_run_items`  
**Scope exclusions observed:** no DDL/DML, no H1/H2, no F-tests, no production, no commit/push

---

## Verdict

**Schema integrity is NOT established.**  
Revision `030` confirms that migrations **029** and **030** ran after a stamp; it does **not** prove that the database matches a clean Alembic history through 030.

**Recommendation:** Do **not** start H1/H2 or payment/settlement functional acceptance until BLOCKER items below are resolved (or explicitly accepted with a written risk waiver).

---

## Executive summary

| Claim | Assessment |
|-------|------------|
| Payment-run tables exist | **Pass** (029/030 surface) |
| 030 columns / indexes for payment runs | **Pass** vs migration DDL |
| AP/GL core tables exist | **Pass** (ORM-created) |
| Alembic says 030 | **Pass** (marker only) |
| Clean migration-history parity | **Fail** |
| Workspace membership schema ready for H1 | **Fail** (`workspace_members` missing) |
| varchar vs uuid FK integrity | **Fail** (systemic) |

---

## Findings by severity

### BLOCKER

| ID | Finding | Evidence |
|----|---------|----------|
| **B1** | **Alembic `030` is not proof of schema integrity.** 27 ancestor revisions on the path to 030 were **stamped, not executed**. Only **029** and **030** actually ran. | `alembic stamp 027` then `upgrade 030`; revision path length to 030 = 29; executed DDL migrations = 2 |
| **B2** | **Most of the 203 public tables come from ORM `create_all` / `_run_critical_migrations`, not Alembic.** Historical chain cannot be applied cleanly: upgrade from `base` fails at **003** (`trial_balances` FK / missing ancestor objects). | AUTH-MIGRATE evidence; reproduce: `alembic upgrade 030` from empty fails at 003 |
| **B3** | **`workspace_members` table is absent** on staging. ORM model exists (`app.models.workspace.WorkspaceMember`) and declares FKs to `workspaces` / `rbac_users`. Create path logged DatatypeMismatch then lenient/skip; table never present. | `EXISTS(workspace_members)=false`; workspace-named tables present: `workspaces`, `workspace_user_roles`, `workspace_vat_settings`, … — **not** `workspace_members` |
| **B4** | **Cannot assert “intended schema from a clean 001→030 migration sequence.”** Staging schema is a hybrid: ORM bootstrap + stamp + two payment-run migrations. | Method in AUTH-MIGRATE evidence |

### HIGH

| ID | Finding | Evidence |
|----|---------|----------|
| **H1** | **varchar vs uuid foreign-key conflict is real and systemic.** `rbac_users.id` is native **uuid**. Several models declare `String(36)` FKs to that column. Postgres rejects the FK (`DatatypeMismatch`); startup retries **without FKs** and may retype columns. | Live: `rbac_users.id` → `uuid`; `workspace_user_roles.user_id` → `uuid` (retyped) with **zero** FKs on that table; create warnings for `workspace_members`, `workspace_user_roles`, `consolidation_eliminations` |
| **H2** | **Referential integrity for workspace↔user membership is incomplete.** Even where role rows exist (`workspace_user_roles`), there is **no FK** to `rbac_users` / `workspaces` in the constraint catalog. | `WM_CONSTRAINTS` / `WUR_FK`: no FOREIGN KEY rows for `workspace_user_roles` |
| **H3** | **Bank CoA leaves 1001–1004 are empty** (0 rows). Settlement paths that require those leaves will fail until seeded (separate auth — not done here). | `COUNT(*) … code IN ('1001'..'1004')` = 0 |
| **H4** | **No unique index on `uae_journal_entries.reference`** (H2 product control still held). Integrity review notes this as a settlement-duplication risk, not as implemented. | `JE_REF_UNIQUE` = none |
| **H5** | **ORM↔Alembic drift examples beyond payment runs.** e.g. early-migration intent `bank_reconciliations` **MISSING** while other early objects (`trial_balances`, `disclosure_notes`) are PRESENT via ORM. | Presence matrix in integrity SQL |

### MEDIUM

| ID | Finding | Evidence |
|----|---------|----------|
| **M1** | `ap_payment_run_items.invoice_id` has **no FK** to `uae_purchase_invoices`. Matches 029/030 DDL (intentional for dual-store / Supabase ops invoices), but DB will not enforce invoice existence. | 030 DDL; constraint catalog |
| **M2** | `ap_payment_runs.journal_entry_id` has **no FK** to `uae_journal_entries`. Matches 029 DDL. | Constraint catalog |
| **M3** | **Heterogeneous `user_id` types** across public tables (`int4` / `uuid` / `varchar`) — legacy vs RBAC vs lenient create. Raises join/cast risk outside payment-run core. | `USER_ID_TYPES` inventory |
| **M4** | Payment-run ↔ purchase-invoice relationship is **logical only** (JSON `invoice_ids` + item `invoice_id` strings), not relational. Acceptable per Slice 1 design if documented; weak for integrity testing. | Models + 029/030 |

### LOW

| ID | Finding | Evidence |
|----|---------|----------|
| **L1** | **029/030 payment-run surface matches intended migration DDL** for columns, nullability, defaults, numeric(15,2), indexes (including `ix_ap_payment_run_items_run_id`), and `ON DELETE CASCADE` on items→runs. | Column/index/constraint dumps vs `029_*.py` / `030_*.py` |
| **L2** | **AP/GL core relationships that do exist look consistent:** `uae_journal_lines` → `uae_journal_entries` / `uae_accounts`; `uae_purchase_invoices` → `uae_vendors` / `ap_companies` / `uae_journal_entries`; invoice lines → invoices. Money columns numeric(15,2). | `APGL_FK`, `NUM_PREC` |
| **L3** | No tables without primary keys detected in public schema sample check. | `NO_PK` empty |
| **L4** | Live FK type-mismatch query on **existing** FK constraints returned **0 rows** — because failing FKs were never created, not because types agree everywhere. | `FK_TYPE_MISMATCH` empty ≠ healthy |

---

## Detailed comparisons

### 1) Staging vs migrations 029 / 030

| Object | Intended (029/030) | Staging | Result |
|--------|--------------------|---------|--------|
| `ap_payment_runs` | CREATE IF NOT EXISTS + 4 indexes | Present; columns + indexes match | **OK** |
| 030 columns `payment_date`, `notes`, `bank_account` | ADD IF NOT EXISTS | Present | **OK** |
| `ap_payment_run_items` | CREATE + FK CASCADE + 2 indexes | Present; FK CASCADE; indexes present | **OK** |
| Defaults (`status='draft'`, totals 0, `invoice_ids='[]'`, timestamps) | As in SQL | Present | **OK** |
| Numeric money | NUMERIC(15,2) | precision 15 scale 2 | **OK** |

**Conclusion:** For the **narrow payment-run contract**, staging matches 029/030. That is necessary but **not sufficient** for M1 operational acceptance.

### 2) Tables from ORM create_all vs Alembic

| Source | What it produced |
|--------|------------------|
| Alembic executed | `ap_payment_runs` (029), alters + `ap_payment_run_items` (030), `alembic_version` |
| Alembic stamped only | Marker implies 001–027 applied — **they were not** |
| ORM `_run_critical_migrations` / create_all | Vast majority of ~203 tables, including `uae_*` AP/GL |

### 3) Columns / types / indexes / FKs / uniques / defaults

- **Payment runs:** aligned with 029/030 (see L1).  
- **AP/GL:** present with expected key columns; FKs listed under L2.  
- **Uniques:** payment-run PKs only for runs/items; **no** settlement-reference unique (H4).  
- **Defaults:** payment-run defaults match migration SQL.

### 4) varchar vs UUID investigation

| Object | Type / constraint | Effect |
|--------|-------------------|--------|
| `rbac_users.id` | `uuid` (`_uuid_col` → Postgres UUID) | Source of mismatch |
| `WorkspaceMember.user_id` | Model `String(36)` FK → `rbac_users.id` | Create fails; **table missing** |
| `WorkspaceUserRole.user_id` | Model `String(36)` FK; live column **uuid**, **no FK** | Lenient create without FK |
| `main._create_table_lenient` | Retypes FK cols to referenced type; creates **without** FK constraints | By design masks integrity |

Root cause: **mixed identity strategy** (native UUID on RBAC vs varchar(36) elsewhere), not a one-off staging glitch.

### 5) AP / GL relationships

| Relationship | Status |
|--------------|--------|
| JE lines → JE header | FK present |
| JE lines → accounts | FK present |
| Purchase invoice → vendor / ap_companies / JE | FKs present |
| Purchase invoice lines → invoice | FK present |
| Purchase invoice `workspace_id` | Column present; **no FK** to `workspaces` (model also nullable without FK) |

### 6) Payment-run relationships

| Relationship | Status |
|--------------|--------|
| Items → runs | FK **ON DELETE CASCADE** — OK |
| Runs / items → invoices | **No DB FK** (per 029/030) |
| Runs → JE | **No DB FK** (per 029) |

### 7) Does Alembic 030 accurately represent the schema?

**No.**  
`alembic_version = 030_ap_payment_run_items` accurately means: “marker advanced to 030 after stamp 027 + upgrade 029/030.”  
It does **not** mean: “database equals clean application of revisions 001…030.”

### 8) Missing / inconsistent objects (non-exhaustive)

| Object | Issue |
|--------|-------|
| `workspace_members` | **Missing** (BLOCKER) |
| FK constraints on `workspace_user_roles` | **Missing** |
| `bank_reconciliations` | Missing vs early migration intent |
| CoA 1001–1004 | Empty |
| Unique on JE `reference` | Absent (H2 held) |
| Revisions 001–027 | Stamped, not applied |

---

## Updated M1 gate view (integrity lens)

| Gate | Status |
|------|--------|
| Staging PostgreSQL prepared | Yes |
| Migrations 029/030 applied (executed) | Yes (narrow) |
| Alembic marker 030 | Yes |
| **Schema parity vs clean Alembic history** | **Pending / Failed** |
| **Schema integrity for settlement tests** | **Not cleared** |
| H1 / H2 / F01–F20 / Production | Held / NO-GO (unchanged) |

---

## What would clear integrity (out of scope — not executed)

1. Repair or replace the broken Alembic chain (fail at 003), **or** adopt an explicit “ORM-baseline + additive migrations from N” policy with a written baseline dump.  
2. Unify `rbac_users.id` vs workspace FK types; recreate `workspace_members` **with** correct FKs.  
3. Re-verify payment-run 029/030 on a DB produced by the chosen baseline policy.  
4. Seed/verify CoA 1001–1004 under separate auth before Mark Paid settle tests.  
5. Only then authorise H1 / H2 / F-suite.

---

## Stop

No tables or data modified.  
No migrations applied in this review.  
No H1/H2 implementation.  
No production connection.  
No commit/push.
