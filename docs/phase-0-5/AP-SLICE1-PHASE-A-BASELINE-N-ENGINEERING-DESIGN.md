# AP Slice 1 — Phase A: Baseline N Engineering Design

**Gate:** AUTH-SCHEMA-BASELINE-N — Phase A (read-only)  
**Authorised:** Operator direction 2026-12-15 (Phase A only)  
**Architecture:** Option B — Reviewed Schema Snapshot Baseline (`AP-SLICE1-OPTION-B-APPROVED.md`)  
**Git reference at assessment:** `a0a320a` (`a0a320a9dde5fad900d0d21a57b1fa2b4fbc187e`)  
**Staging inspected (read-only):** `ap-slice1-staging-pg` → `127.0.0.1:55433` / `ap_slice1_staging`  
**Status:** Engineering design for independent reviewer — **not** reviewer approval; **not** Phase B authorisation  

---

## 1. Executive recommendation

1. **Identity strategy (G1 recommendation): UUID** for `rbac_users.id`, `rbac_companies.id`, and **all foreign keys that reference `rbac_users.id`** (including `workspace_members.user_id` and `workspace_user_roles.user_id`).  
   - Do **not** convert RBAC identity to `VARCHAR(36)`. Staging already stores RBAC PKs as native `uuid`; `rbac_audit_log.user_id` already FKs as `uuid`.  
   - Domain entity keys that are not RBAC identity (workspaces, AP/GL, payment runs) remain **`VARCHAR(36)`** storing UUID-as-text where the app already does so (e.g. `workspaces.id = company.id`).  

2. **Membership (G2):** Create missing `workspace_members` with enforced FKs; add missing FKs on `workspace_user_roles`. Align ORM `user_id` columns that reference RBAC to `_uuid_col` / UUID (Phase B code+DDL — not executed here).  

3. **Baseline N (G3–G7):** Freeze a reviewed schema-only snapshot **after** identity + membership remediation on disposable staging; rebuild only from dump + checksum; additive Alembic thereafter. Ban ad-hoc `create_all` and stamp-as-fix on the rebuild path.  

4. **Do not** start H1/H2/F-tests/CoA seed/production until Baseline N is independently accepted.

---

## 2. Evidence and inspected source paths

| Area | Paths / sources |
|------|-----------------|
| RBAC / `_uuid_col` | `backend/app/models/users.py` |
| Workspace membership model | `backend/app/models/workspace.py` |
| Module roles model | `backend/app/models/company_setup.py` |
| Cast joins (known mismatch) | `backend/app/routers/workspaces.py`, `backend/app/services/company_setup_service.py` |
| Membership runtime | `backend/app/middleware/workspace.py`, `backend/app/services/workspace_service.py`, `backend/app/core/company_access.py`, `backend/app/core/tenant.py` |
| Register → workspace member | `backend/app/routers/auth.py` (swallows create errors) |
| JWT `sub` | `backend/app/services/auth_service.py` (`sub`: user_id as passed; often UUID/str) |
| Lenient create without FK | `backend/app/main.py` (`_create_table_lenient`) |
| Legacy RDS patch DDL | `backend/scripts/_rds_patch_schema.py` (`workspace_members` as VARCHAR FK — **incompatible** with live uuid `rbac_users.id`) |
| Alembic 012/013 | `backend/alembic/versions/012_workspaces.py`, `013_company_setup.py` (String(36) FK to `rbac_users.id`) |
| Payment-run models / migrations | `backend/app/models/ap_payment_run.py`, `029_*.py`, `030_*.py` |
| Prior integrity | `AP-SLICE1-POST-MIGRATE-SCHEMA-INTEGRITY-REVIEW.md` |
| Live staging | `information_schema` / `pg_indexes` via `docker exec … psql` (SELECT only) |

**Unavailable / limited evidence**

- No production/RDS inspection (forbidden).  
- Supabase schema not inspected for writes; ops invoices remain dual-store (documented).  
- Full 203-table column dump not reproduced in this file; AP-critical set inventoried below.  
- SQLite dialect behaviour of `_uuid_col` inferred from code, not re-tested in this session.

---

## 3. G1 — Identity assessment

### 3.1 Live staging types

| Column | Live `udt_name` |
|--------|-----------------|
| `rbac_users.id` | **uuid** |
| `rbac_users.company_id` | **uuid** |
| `rbac_companies.id` | **uuid** |
| `rbac_audit_log.user_id` | **uuid** (FK present → `rbac_users.id`) |
| `workspace_user_roles.user_id` | **uuid** (no FK) |
| `workspaces.id` | **varchar** (values often = `rbac_companies.id` text form) |

### 3.2 ORM

```text
_uuid_col → PostgreSQL: UUID(as_uuid=False); SQLite: String(36)
RbacUser.id, Company.id, AuditLog.user_id → _uuid_col
WorkspaceMember.user_id → String(36) + FK(rbac_users.id)  # CONFLICT on Postgres
WorkspaceUserRole.user_id → String(36) + FK(rbac_users.id) # CONFLICT; live col coerced to uuid without FK
```

### 3.3 Application behaviour

- Registration sets `Workspace.id = company.id` and `WorkspaceMember.user_id = user.id` (`auth.py`). Failures are **swallowed** (`except Exception: pass`) — contributes to missing membership rows/tables.  
- List-members queries already use `cast(User.id, String)` acknowledging uuid vs varchar mismatch.  
- Access checks often compare `user_id=user.id` directly (`workspace.py` middleware) — fragile across types.  
- Tokens use string form of user id (`str(user.id)` / pass-through).  

### 3.4 UUID vs VARCHAR(36)

| Strategy | Fit to staging RBAC | Blast radius | SQLite note |
|----------|---------------------|--------------|-------------|
| **UUID (recommended)** | Aligns children to existing parent | Membership ORM + DDL; remove cast hacks; add FKs | Keep `_uuid_col` dual dialect |
| VARCHAR(36) for all identity | Requires migrating `rbac_users` / `rbac_companies` / audit FKs off uuid | **Higher** — fights current `_uuid_col` Postgres path | Matches String-only simplicity |

### 3.5 Recommendation (engineering)

**Adopt UUID as the identity strategy for RBAC primary keys and all FKs to `rbac_users.id`.**

Rationale: evidence shows identity **already is** uuid on the staging Postgres RBAC tables; converting them to varchar would be a larger, riskier migration than correcting membership columns and models to match the parent. Easier is not the criterion — **type consistency with the system-of-record identity table** is.

**Operator approval (2026-12-15):** UUID identity strategy **approved** by operator — see `AP-SLICE1-IDENTITY-UUID-OPERATOR-APPROVED.md`.  
**Independent reviewer confirmation:** still **required** before Phase B. Operator approval ≠ reviewer approval ≠ DDL authorisation.

**Migration implications (Phase B — not authorised here)**

1. ORM: change `WorkspaceMember.user_id`, `WorkspaceUserRole.user_id`, and other `String(36)` FKs to `rbac_users.id` to `_uuid_col(ForeignKey("rbac_users.id"), …)`.  
2. DDL: create `workspace_members.user_id` as `UUID`; ensure `workspace_user_roles.user_id` remains `UUID` and add FKs.  
3. Remove or narrow `cast(User.id, String)` joins once types align.  
4. Do **not** change payment-run / JE / PI PK strategy (`VARCHAR(36)`).  
5. Document that `workspaces.id` remains `VARCHAR(36)` holding company uuid text (existing product behaviour).

---

## 4. G2 — Workspace membership design

### 4.1 Current state

| Object | Status |
|--------|--------|
| `workspace_members` | **MISSING** on staging |
| `workspace_user_roles` | Present; `user_id uuid`; PK + `uq_ws_user_module`; **no FKs** |
| `workspaces` | Present; `id varchar` |
| `rbac_users` | Present; `id uuid` |

### 4.2 Dependent services / queries (must keep working after Phase B)

- `middleware/workspace.py` — resolve/create membership  
- `services/workspace_service.py` — list/add members  
- `routers/workspaces.py` — member listing  
- `services/company_setup_service.py` — roles + member join  
- `services/notification_service.py` — join `WorkspaceUserRole` to `User`  
- `core/company_access.py`, `core/tenant.py`  
- `routers/auth.py` — post-register owner membership  
- Scripts: `create_client.py`, `seed_prabu_demo.py`  

### 4.3 Proposed schema (documentation only — DO NOT EXECUTE)

**`workspace_members` (create)**

```sql
-- DOCUMENTATION ONLY — not executed in Phase A
CREATE TABLE workspace_members (
    id            VARCHAR(36) PRIMARY KEY,
    workspace_id  VARCHAR(36) NOT NULL REFERENCES workspaces(id),
    user_id       UUID NOT NULL REFERENCES rbac_users(id),
    role          VARCHAR(32) NOT NULL DEFAULT 'accountant',
    created_at    TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT (NOW() AT TIME ZONE 'utc'),
    CONSTRAINT uq_workspace_user UNIQUE (workspace_id, user_id)
);
CREATE INDEX ix_workspace_members_workspace_id ON workspace_members (workspace_id);
CREATE INDEX ix_workspace_members_user_id ON workspace_members (user_id);
```

**`workspace_user_roles` (constrain)**

```sql
-- DOCUMENTATION ONLY — not executed in Phase A
-- Preconditions: user_id already uuid; no orphan rows (staging empty of critical orphans expected)
ALTER TABLE workspace_user_roles
  ADD CONSTRAINT fk_wur_workspace
  FOREIGN KEY (workspace_id) REFERENCES workspaces(id);
ALTER TABLE workspace_user_roles
  ADD CONSTRAINT fk_wur_user
  FOREIGN KEY (user_id) REFERENCES rbac_users(id);
-- Indexes if missing (verify first):
-- CREATE INDEX IF NOT EXISTS ix_workspace_user_roles_workspace_id ON workspace_user_roles (workspace_id);
-- CREATE INDEX IF NOT EXISTS ix_workspace_user_roles_user_id ON workspace_user_roles (user_id);
```

**ORM (Phase B code change — not done in Phase A)**

- `WorkspaceMember.user_id` → `_uuid_col(ForeignKey("rbac_users.id"), …)`  
- `WorkspaceUserRole.user_id` → `_uuid_col(ForeignKey("rbac_users.id"), …)`  
- Prefer storing enum/role consistently with DB (`VARCHAR` vs SAEnum) — flag for Phase B review.

---

## 5. G3 — Baseline N procedure (ordered, reproducible)

**Principle:** Baseline N is a **reviewed artefact**, not “whatever create_all left behind.”

### Phase B sequence (proposed; requires separate auth)

1. **Backup** staging volume/DB (`pg_dump` full + schema-only) to dated artefact dir.  
2. **Apply identity + membership remediation** on disposable staging only (exact op list from reviewer package).  
3. **Stop** runtime schema mutation paths for the freeze window (or use a throwaway container with bootstrap disabled) so snapshot is stable.  
4. **Validate** membership FKs, AP-critical inventory, payment-run 029/030 contract.  
5. **Generate artefacts:**  
   - `baseline-n-schema.sql` — `pg_dump --schema-only --no-owner --no-acl`  
   - `baseline-n-inventory.json` (or `.md`) — tables/columns/constraints for AP-critical + full table list  
   - `baseline-n.sha256` — SHA-256 of schema dump  
   - `BASELINE-N-PROVENANCE.md` — Git SHA, DB identity, procedure, reviewers  
6. **Independent review** (G6).  
7. **G7 rebuild** on a **new** disposable DB from dump only.  
8. Record Baseline N acceptance.  

**Forbidden on rebuild path:** ad-hoc `create_all`, `_run_critical_migrations` as source of truth, `alembic stamp` to fake history.

**Forward control:** additive Alembic only after Baseline N; legacy 001–035 marked archaeological.

---

## 6. G4 — AP-critical schema inventory (staging, read-only)

### 6.1 Existence

| Table | Present |
|-------|---------|
| `ap_payment_runs` | Yes |
| `ap_payment_run_items` | Yes |
| `uae_purchase_invoices` | Yes |
| `uae_purchase_invoice_lines` | Yes |
| `uae_journal_entries` | Yes |
| `uae_journal_lines` | Yes |
| `uae_accounts` | Yes |
| `ap_companies` | Yes |
| `rbac_users` / `rbac_companies` | Yes |
| `workspaces` | Yes |
| `workspace_user_roles` | Yes |
| `workspace_members` | **No** |
| `alembic_version` | `030_ap_payment_run_items` |

### 6.2 Payment runs (matches 029/030 contract)

- Columns include 030: `payment_date`, `notes`, `bank_account`.  
- Defaults: `status='draft'`, totals `0`, `invoice_ids='[]'`, `created_at=CURRENT_TIMESTAMP`.  
- Indexes: workspace/company/status/run_number; items run_id + invoice_id.  
- FK: `ap_payment_run_items.payment_run_id → ap_payment_runs.id` **ON DELETE CASCADE**.  
- No FK: `invoice_id`, `journal_entry_id` (by design / dual-store).  

### 6.3 AP/GL relationships present

- `uae_journal_lines` → `uae_journal_entries`, `uae_accounts`  
- `uae_purchase_invoices` → `uae_vendors`, `ap_companies`, `uae_journal_entries`  
- `uae_purchase_invoice_lines` → `uae_purchase_invoices`  

### 6.4 Types (summary)

- AP/GL/payment-run IDs: **varchar**  
- RBAC identity: **uuid**  
- Money: **numeric(15,2)** on inspected money columns  

Full column lists captured in Phase A SQL session (see §2); reproduce with inventory script at Phase B freeze.

---

## 7. G5 — ORM / Alembic drift register

| ID | Finding | Classification | Rationale | Owner |
|----|---------|----------------|-----------|-------|
| D1 | `workspace_members` missing | **ADD** | Required for tenancy / H1 foundation | Phase B baseline |
| D2 | `workspace_user_roles` missing FKs | **ADD** | Enforce RBAC/workspace integrity | Phase B baseline |
| D3 | UUID vs String(36) on FKs to `rbac_users` | **ADD** | Align to UUID identity strategy | Phase B + ORM |
| D4 | Lenient create drops FKs | **ADD** (policy) | Ban for Baseline N rebuild; gate bootstrap | Baseline procedure |
| D5 | Alembic 001–027 stamped not executed | **ACCEPT** (under Option B) | Legacy chain not greenfield source | Architecture |
| D6 | Alembic missing creates (`trial_balances`, `rbac_users`, `uae_journal_entries`, …) | **DEFER** repair of 001–035 | Option A deferred; drift noted | Programme |
| D7 | `bank_reconciliations` missing vs early migration naming | **DEFER** | Not on AP settle critical path for M1 Slice 1 | WC/recon track |
| D8 | Payment-run invoice/JE links logical only | **ACCEPT** | Matches 029/030; Supabase dual-store | AP design |
| D9 | JE `reference` uniqueness absent | **DEFER** | H2 separate gate | H2 auth |
| D10 | CoA 1001–1004 empty | **DEFER** | Separate CoA seed auth | CoA gate |
| D11 | `_rds_patch_schema.py` VARCHAR FK to `rbac_users` | **ADD** (doc/fix later) | Script unsafe vs uuid parent; do not use for Baseline N | Eng follow-up |
| D12 | `auth.py` swallows workspace member failures | **ADD** (app fix after/with baseline) | Hides membership creation errors | Eng (post-baseline or Phase B companion) |
| D13 | Mixed `user_id` types (int4/uuid/varchar) legacy tables | **DEFER** / **ACCEPT** non-AP | Outside AP critical path | Cleanup backlog |
| D14 | `workspaces.id` varchar holding company uuid | **ACCEPT** | Existing product behaviour | Document in Baseline N |

**Critical AP-path gaps that must not remain unexplained at Baseline N acceptance:** D1, D2, D3, D4.

---

## 8. G6 — Provenance specification

| Artefact | Requirement |
|----------|-------------|
| Schema dump | `baseline-n-schema.sql` from `pg_dump --schema-only --no-owner --no-acl` |
| Checksum | SHA-256 of dump file; recorded in `baseline-n.sha256` and provenance doc |
| Git SHA | Exact commit used to build freeze (today’s freeze target `a0a320a` until unfrozen) |
| DB identity | Host class, DB name, container name, Postgres version |
| Procedure | Copy of ordered steps from §5 with operator initials |
| Attestations | Reviewer sign-off + operator acceptance checkboxes |

Suggested directory (when authorised): `docs/phase-0-5/baseline-n/<date>/`

---

## 9. G7 — Fresh rebuild design

### Target

New disposable Postgres 16 container/DB (e.g. `ap-slice1-baseline-n-verify`), **not** production; preferably not the polluted long-lived staging until cutover plan exists.

### Steps

1. Create empty DB.  
2. `psql -f baseline-n-schema.sql`.  
3. Verify checksum of applied dump source.  
4. Run validation commands (§11).  
5. Confirm **no** `create_all` / stamp invoked.  

### Success

- `workspace_members` exists with FKs.  
- `workspace_user_roles` FKs present.  
- Payment-run 029/030 columns/indexes/CASCADE present.  
- AP/GL FKs present.  
- `alembic_version` policy as decided at freeze (document whether marker retained or Baseline N revision introduced — **reviewer chooses** with operator).  

---

## 10. Exact proposed Phase B tables and constraints

| # | Operation (proposed) | Object |
|---|----------------------|--------|
| B1 | CREATE TABLE + indexes + UNIQUE | `workspace_members` as §4.3 |
| B2 | ADD FK `fk_wur_workspace` | `workspace_user_roles.workspace_id → workspaces.id` |
| B3 | ADD FK `fk_wur_user` | `workspace_user_roles.user_id → rbac_users.id` |
| B4 | ORM alignment (code) | `_uuid_col` on membership `user_id` FKs |
| B5 | Optional indexes on WUR | if missing after inspect |
| B6 | Snapshot artefacts | dump, inventory, sha256, provenance |
| B7 | Disable/gate bootstrap for verify env | config/runbook only as authorised |

**Out of Phase B:** CoA seed, H2 unique index, F-tests, Supabase writes, production.

---

## 11. Staging target and permitted operations (proposal)

| Item | Proposal |
|------|----------|
| Target | `ap-slice1-staging-pg` / `ap_slice1_staging` **or** fresh clone `ap-slice1-baseline-n-build` on loopback only |
| Permitted (after Phase B auth) | DDL in §10; `pg_dump`; read-only validation; ORM file edits if explicitly listed in operator auth |
| Forbidden | Production/RDS; Supabase writes; truncate of non-staging; alembic stamp-as-fix; unrestricted `create_all` |

---

## 12. Backup and rollback design

1. **Before Phase B:** `pg_dump` (full) + schema-only + Docker volume snapshot if used.  
2. **Rollback:** restore dump to staging DB; or recreate container from volume backup.  
3. **ORM rollback:** revert code changes via Git (still frozen until commit authorised — keep Phase B code on a branch only when commit auth exists; until then local-only with documented patch).  
4. **Stop condition:** any FK add fails due to orphans → abort, restore backup, escalate (do not drop FKs silently).  

---

## 13. Validation commands and expected results

```text
-- Identity
SELECT udt_name FROM information_schema.columns
 WHERE table_name='rbac_users' AND column_name='id';
-- expect: uuid

-- Membership exists + FKs
SELECT COUNT(*) FROM information_schema.tables
 WHERE table_name='workspace_members';  -- expect: 1

SELECT constraint_type, constraint_name
 FROM information_schema.table_constraints
 WHERE table_name IN ('workspace_members','workspace_user_roles')
   AND constraint_type='FOREIGN KEY';
-- expect: workspace_id→workspaces; user_id→rbac_users (both tables as applicable)

-- Payment-run 029/030
SELECT column_name FROM information_schema.columns
 WHERE table_name='ap_payment_runs'
   AND column_name IN ('payment_date','notes','bank_account');
-- expect: 3 rows

SELECT COUNT(*) FROM information_schema.referential_constraints rc
 JOIN information_schema.table_constraints tc ON tc.constraint_name=rc.constraint_name
 WHERE tc.table_name='ap_payment_run_items';
-- expect: >=1 (payment_run_id CASCADE)

-- Rebuild hygiene
-- Process/runbook attestation: create_all and alembic stamp NOT used
```

Expected API (optional after rebuild): `/health` → `db_ok` true on staging URL only.

---

## 14. Reviewer return package (filled for independent review)

### 1. Approved identity strategy

**UUID** for RBAC PKs and FKs to `rbac_users.id`.  
Domain non-RBAC keys remain `VARCHAR(36)`.  
**Operator:** approved 2026-12-15.  
**Pending:** independent reviewer confirmation (mandatory before Phase B).

### 2. Exact tables and constraints to change

- CREATE `workspace_members` (+ PK, UNIQUE `uq_workspace_user`, FKs, indexes)  
- ALTER `workspace_user_roles` ADD `fk_wur_workspace`, `fk_wur_user`  
- ORM: membership `user_id` → UUID/`_uuid_col`  

### 3. Exact staging target and operation list

- Proposed target: loopback staging Postgres class only (`ap_slice1_staging` or disposable twin).  
- Operations: §10 B1–B7 only after operator Phase B auth.  

### 4. Backup and rollback

- §12  

### 5. Validation commands and expected results

- §13  

### 6. Explicit exclusions confirmed

- Production/RDS; Supabase writes; CoA 1001–1004; H1 beyond membership schema; H2; F01–F20; AR/WC/CFO; commit/push/deploy; unreviewed create_all / stamp-as-fix / destructive ops outside list.  

---

## 15. Explicit exclusions and unresolved questions

### Exclusions (Phase A observed)

No DDL/DML executed; no Alembic; no create_all; no CoA seed; no H1/H2/F-suite; no production; no commit/push; no reviewer approval claimed.

### Unresolved questions for reviewer / operator

1. Confirm **UUID** identity recommendation or override to VARCHAR(36) with full RBAC migration plan.  
2. Freeze on existing `ap_slice1_staging` vs build on disposable twin then cut over.  
3. Baseline N Alembic marker policy: retain `030`, introduce `baseline_n` revision, or empty `alembic_version` + additive-only.  
4. Whether Phase B may include the `auth.py` silent-except fix in the same auth window.  
5. Timing of CoA seed auth relative to Baseline N acceptance.  

---

## 16. Phase A completion attestation (Cursor)

| Check | Result |
|-------|--------|
| Git HEAD | `a0a320a` / `a0a320a9dde5fad900d0d21a57b1fa2b4fbc187e` |
| Phase A DB writes | None (SELECT / `\d` metadata only) |
| Phase A code/migration edits | None |
| Deliverable added | `docs/phase-0-5/AP-SLICE1-PHASE-A-BASELINE-N-ENGINEERING-DESIGN.md` only (plus directory) |
| Reviewer approval | **Not claimed** |
| Phase B / C | **Not started** |

---

*End of Phase A engineering design.*
