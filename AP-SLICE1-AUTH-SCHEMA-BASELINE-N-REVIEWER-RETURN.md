# AUTH-SCHEMA-BASELINE-N — Independent Reviewer Return Package

**Programme:** GNANOVA Finance Intelligence OS  
**Milestone:** M1 — AP Operational Acceptance (prerequisite only — not the product)  
**Architecture:** Option B — Baseline N  
**Git:** Frozen at `a0a320a`  
**Phase A design:** `docs/phase-0-5/AP-SLICE1-PHASE-A-BASELINE-N-ENGINEERING-DESIGN.md`  
**Operator UUID approval:** `docs/phase-0-5/AP-SLICE1-IDENTITY-UUID-OPERATOR-APPROVED.md`  

## Document status

| State | Meaning |
|-------|---------|
| **DRAFT FOR REVIEWER ATTESTATION** | Technical content pre-filled from Phase A; operator review 2026-12-16 added four sign-off conditions (§0) |
| Independent reviewer signed | [ ] **No** — until §8 completed |
| Phase B authorised | **No** — requires this return **signed** + separate operator Phase B auth |
| Database work | **None authorised / none executed under this document alone** |

**Standing control:** Operator UUID approval ≠ this reviewer return ≠ Phase B DDL permission.

---

## 0. Four conditions that must be resolved before §8 is signed

Operator review 2026-12-16: the package is actionable, but §8 is **not signable** until the reviewer records a decision on each item below.

| # | Area | Operator observation | Reviewer must record |
|---|------|----------------------|----------------------|
| 1 | Target database | Fresh disposable build is preferred over modifying existing staging | Select **Target A** (or justify B) in §3.1 / §3.4 |
| 2 | Membership constraints | DDL is specific; existing rows and orphans are unchecked | Accept mandatory **preflight orphan and duplicate checks** in §2.0 |
| 3 | Alembic policy | Three marker policies were offered | **Select and justify one** policy in §5.3 |
| 4 | Snapshot | Schema-only dump was specified | Define handling of **reference data and seed records** in §5.1a |

**Further operator point:** creating valid FKs is not sufficient if ORM types and the authentication workflow still fail membership at application level. Reviewer must confirm §2.5.

**Operator-recommended reviewer decisions** (recommendations only — reviewer must still mark them):

- Identity: confirm UUID  
- Target: **A** — fresh disposable PostgreSQL 16 baseline build  
- ORM: include listed membership model and join changes, subject to code review  
- `auth.py`: include fail-visible membership creation **if** reviewer confirms scope (§2.3)  
- Backup: full dump + schema-only dump before any change to an **existing** staging database (if Target B is ever chosen)  
- Rebuild: verify using **only** the approved Baseline N snapshot  
- Alembic: explicitly document the Baseline N starting policy and additive migration procedure

---

## Programme position (locked vs pending)

| Item | Status |
|------|--------|
| Option B — Baseline N | Approved |
| RBAC UUID identity | Operator approved |
| Domain identifiers VARCHAR(36) | Retain |
| Workspace membership direction | Operator-approved direction; **reviewer must validate** |
| Independent reviewer package | **This document — pending signature** |
| Phase B implementation | Not authorised |
| Production / Supabase writes | Not authorised |
| Git | Frozen at `a0a320a` |

**After Baseline N:** AP operational acceptance → AR → Working Capital → CFO — without reopening architecture.

---

## 1. UUID identity confirmation

**Operator decision (locked):** UUID for RBAC PKs and all FKs to `rbac_users.id`; domain entity keys remain VARCHAR(36).

**Independent reviewer — confirm or condition:**

| Choice | Mark |
|--------|------|
| Confirm UUID identity strategy as operator-approved | [ ] |
| Confirm with conditions (state below) | [ ] |
| Reject / alternative (state below) | [ ] |

**Reviewer conditions / notes:**

_

**Engineering meaning if confirmed (unchanged from Phase A):**

1. `rbac_users.id` / `rbac_companies.id` = **UUID** on Postgres.
2. `workspace_members.user_id` / `workspace_user_roles.user_id` (and other FKs to `rbac_users.id`) = **UUID**.
3. `workspaces`, AP/GL, payment-run PKs remain **VARCHAR(36)**.
4. Do not migrate RBAC identity to VARCHAR(36) for Baseline N.

---

## 2. Exact membership tables, constraints, and ORM changes

### 2.0 Mandatory preflight (read-only) before any membership DDL

Run on the **chosen Phase B target** after it exists and **before** CREATE/ALTER. Any non-zero result **aborts** DDL (restore from backup if Target B; discard disposable Target A). Do not “repair” by deleting rows in Phase B unless a later auth explicitly allows data cleanup.

```sql
-- A. Parent tables must exist
SELECT table_name FROM information_schema.tables
 WHERE table_schema='public'
   AND table_name IN ('workspaces','rbac_users','workspace_user_roles');
-- EXPECT: 3 rows

-- B. Type alignment
SELECT table_name, column_name, udt_name
 FROM information_schema.columns
 WHERE table_schema='public'
   AND ((table_name='rbac_users' AND column_name='id')
     OR (table_name='workspaces' AND column_name='id')
     OR (table_name='workspace_user_roles' AND column_name IN ('workspace_id','user_id')))
 ORDER BY 1,2;
-- EXPECT: rbac_users.id = uuid ; workspaces.id = varchar ;
--         workspace_user_roles.workspace_id = varchar ; workspace_user_roles.user_id = uuid

-- C. workspace_user_roles orphans vs workspaces (FK fk_wur_workspace)
SELECT COUNT(*) AS wur_orphan_workspace
 FROM workspace_user_roles wur
 WHERE wur.workspace_id IS NULL
    OR NOT EXISTS (SELECT 1 FROM workspaces w WHERE w.id = wur.workspace_id);
-- EXPECT: 0

-- D. workspace_user_roles orphans vs rbac_users (FK fk_wur_user)
SELECT COUNT(*) AS wur_orphan_user
 FROM workspace_user_roles wur
 WHERE wur.user_id IS NULL
    OR NOT EXISTS (SELECT 1 FROM rbac_users u WHERE u.id = wur.user_id);
-- EXPECT: 0

-- E. Duplicate (workspace_id, user_id, module) vs uq_ws_user_module
SELECT workspace_id, user_id, module, COUNT(*) AS n
 FROM workspace_user_roles
 GROUP BY workspace_id, user_id, module
 HAVING COUNT(*) > 1;
-- EXPECT: 0 rows

-- F. If workspace_members already exists (should be absent on current staging)
SELECT EXISTS (
  SELECT 1 FROM information_schema.tables
  WHERE table_schema='public' AND table_name='workspace_members'
) AS workspace_members_already_present;
-- EXPECT on current staging: false
-- If true: also run duplicate check on (workspace_id, user_id) and orphan checks
-- vs workspaces / rbac_users; abort if any fail.

-- G. Row counts (context only)
SELECT 'rbac_users' AS t, COUNT(*) FROM rbac_users
UNION ALL SELECT 'workspaces', COUNT(*) FROM workspaces
UNION ALL SELECT 'workspace_user_roles', COUNT(*) FROM workspace_user_roles;
```

Reviewer accepts preflight as mandatory: [ ] Yes [ ] No / edits: ________

### 2.1 DDL — create `workspace_members`

```sql
-- Phase B only when authorised — listed here for reviewer confirmation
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

### 2.2 DDL — constrain `workspace_user_roles`

```sql
-- Preconditions: user_id already uuid; abort if orphans exist
ALTER TABLE workspace_user_roles
  ADD CONSTRAINT fk_wur_workspace
  FOREIGN KEY (workspace_id) REFERENCES workspaces(id);
ALTER TABLE workspace_user_roles
  ADD CONSTRAINT fk_wur_user
  FOREIGN KEY (user_id) REFERENCES rbac_users(id);
```

Optional (if missing after inspect):

```sql
CREATE INDEX IF NOT EXISTS ix_workspace_user_roles_workspace_id ON workspace_user_roles (workspace_id);
CREATE INDEX IF NOT EXISTS ix_workspace_user_roles_user_id ON workspace_user_roles (user_id);
```

### 2.3 ORM (same Phase B window only if operator lists these files)

| File | Change |
|------|--------|
| `backend/app/models/workspace.py` | `WorkspaceMember.user_id` → `_uuid_col(ForeignKey("rbac_users.id"), …)` |
| `backend/app/models/company_setup.py` | `WorkspaceUserRole.user_id` → `_uuid_col(ForeignKey("rbac_users.id"), …)` |
| `backend/app/routers/workspaces.py` | Remove `cast(User.id, String)` join once types align |
| `backend/app/services/company_setup_service.py` | Same cast cleanup |

**Companion (operator recommends include if scope confirmed):**  
`backend/app/routers/auth.py` — stop swallowing workspace-member create failures (`except Exception: pass`). Failures must be visible (log + error or explicit skip with reason).  
Reviewer: [ ] Include in Phase B   [ ] Defer post-baseline  
If include: Phase B auth must list this file explicitly.

### 2.5 ORM + authentication workflow check (mandatory before sign)

Reviewer confirms proposed FKs match **runtime** membership, not only catalog constraints.

| Path | What must remain true after Phase B |
|------|--------------------------------------|
| Register (`routers/auth.py`) | `workspaces.id` set to `company.id` (UUID **text**, VARCHAR(36)); `WorkspaceMember.user_id` written from `user.id` (UUID) |
| Request gate (`middleware/workspace.py`) | Lookup `WorkspaceMember` by `workspace_id` + `user_id` succeeds for the registered owner |
| Member list (`routers/workspaces.py`, `company_setup_service.py`) | Join to `rbac_users` works **without** `cast(User.id, String)` after ORM UUID alignment |
| Access (`core/company_access.py`, `core/tenant.py`) | `filter_by(..., user_id=ctx.user.id)` matches stored UUID |
| Module roles (`workspace_user_roles`) | `user_id` UUID FK to `rbac_users.id`; unique `(workspace_id, user_id, module)` preserved |
| Role column | ORM `WorkspaceMember.role` is SQLAlchemy Enum; proposed DDL uses `VARCHAR(32)` — reviewer notes ACCEPT (compat) or requires enum type name match |

**Application check (after rebuild, still not settlement tests):** register or seed one RBAC user + workspace + owner membership; confirm middleware does not 403 the owner. No CoA, Mark Paid, or F-suite.

Reviewer: [ ] ORM + auth workflow check accepted [ ] Conditions: ________

### 2.4 Reviewer acceptance of §2

[ ] Accept as written [ ] Accept with edits (attach delta) [ ] Reject  
(Requires §2.0 preflight accepted and §2.5 marked.)

---

## 3. Staging target and permitted operations

### 3.1 Recommended target (reviewer select one)

| Option | Target | Mark |
|--------|--------|------|
| **A (operator-recommended)** | Fresh disposable PostgreSQL 16: e.g. container `ap-slice1-baseline-n-build`, DB `ap_slice1_baseline_n`, bind `127.0.0.1` only; membership DDL on this build; freeze snapshot; G7 verify on a **second** disposable | [ ] **Target A** |
| **B** | Existing `ap-slice1-staging-pg` / `ap_slice1_staging` @ `127.0.0.1:55433` only after full backup **and** schema-only backup | [ ] Target B |

**Operator position:** Target A. Reviewer must select one; unsigned §3.1 blocks §8.

### 3.2 Permitted operations (Phase B — after operator auth only)

1. Backup (`pg_dump` full + schema-only; optional volume snapshot).
2. DDL in §2.1–§2.2 only (plus optional indexes).
3. ORM edits in §2.3 only if listed in operator Phase B auth.
4. `pg_dump --schema-only` for Baseline N artefacts.
5. SHA-256 checksum generation.
6. Read-only validation queries (§6).
7. Fresh rebuild from dump on disposable verify DB (§5).

### 3.3 Forbidden operations

Production/RDS; Supabase writes; CoA seed; H2 unique index; F01–F20; AR/WC/CFO work; commit/push/deploy (unless separately authorised); `alembic stamp` as fix; unrestricted `create_all` / `_run_critical_migrations` as Baseline N source; destructive drops outside rollback restore.

### 3.4 Reviewer acceptance of §3

[ ] Accept [ ] Accept with edits [ ] Reject  
**Selected target:** [ ] A [ ] B [ ] Other: ________  
**Justification (required):** ________

---

## 4. Backup and rollback plan

### Before any Phase B DDL

**If Target A (fresh disposable):** record that the build DB is empty/new; still take schema-only dump of the **source** used to populate it (if any) and of the build DB after bootstrap, before membership DDL. Destroying the disposable build is an acceptable rollback if no source DB was mutated.

**If Target B (existing staging):** both backups are **mandatory** before any change:

1. `pg_dump -Fc` full backup → `backup/<stamp>/ap_slice1_staging.dump`.
2. `pg_dump --schema-only` → `backup/<stamp>/pre-phase-b-schema.sql`.

Always:

3. Record Docker container/image/volume IDs and Postgres version.
4. If ORM files change: copy patch or note paths for revert (Git remains frozen — no commit unless separately authorised).

### Rollback triggers

- Any FK creation fails (orphans / type error).  
- Validation §6 fails.  
- Unexpected table loss.

### Rollback steps

1. Stop app processes pointed at the target DB.
2. Restore from `pg_dump -Fc` (or recreate DB + restore).
3. Revert local ORM file changes if applied.
4. Re-run existence checks; escalate — do **not** “fix” by dropping FKs or re-stamping Alembic.

### Reviewer acceptance of §4

[ ] Accept [ ] Accept with edits [ ] Reject

---

## 5. Baseline snapshot, checksum, and rebuild procedure

### 5.1 After successful membership remediation + validation

Artefact directory: `docs/phase-0-5/baseline-n/<YYYY-MM-DD>/`

| Artefact | Method |
|----------|--------|
| `baseline-n-schema.sql` | `pg_dump --schema-only --no-owner --no-acl -d <target_db>` |
| `baseline-n.sha256` | SHA-256 of `baseline-n-schema.sql` |
| `baseline-n-inventory.md` | AP-critical + full table list, constraints, FKs |
| `BASELINE-N-PROVENANCE.md` | Git SHA (`a0a320a` until unfrozen), DB identity, procedure, operator/reviewer names, Alembic policy, data-handling policy |

### 5.1a Reference data and seed records (required — schema-only is not enough to define)

Baseline N freeze is **schema**. Data is classified so rebuild does not silently invent CoA or customer rows.

| Class | Examples | Baseline N handling |
|-------|----------|---------------------|
| Schema objects | tables, indexes, FKs, defaults | In `baseline-n-schema.sql` only |
| Alembic marker | `alembic_version` | Per §5.3 policy; if retained, include that **row** in a documented data adjunct or accept empty marker and record policy |
| Required reference for **schema integrity tests** | none beyond empty parent tables | Rebuild from schema-only is sufficient for §6 catalog checks |
| Required reference for **later AP acceptance** (not this gate) | CoA leaves 1001–1004; demo company/workspace | **Out of Phase B.** Separate CoA seed auth. Do **not** bake production/customer data into Baseline N |
| Demo / customer / Supabase ops data | invoices, payments | **Not** in Baseline N dump. Supabase remains ops store; no writes |
| Optional data adjunct | `baseline-n-data-reference.sql` | Only if reviewer requires empty-DB login smoke: insert **staging-only** RBAC + workspace + `workspace_members` rows **after** schema rebuild, listed in provenance, checksummed separately. Default: **no data adjunct** until §2.5 smoke is authorised |

Reviewer data policy:  
[ ] Schema-only Baseline N; catalog validation only  
[ ] Schema-only + optional staging-only membership smoke data (separate checksum)  
[ ] Other: ________

### 5.2 Rebuild (G7) — disposable verify DB only

1. Create empty Postgres 16 DB (e.g. `ap-slice1-baseline-n-verify`).
2. Apply **only** the approved Baseline N snapshot (`psql -f baseline-n-schema.sql`).
3. Confirm file SHA-256 matches `baseline-n.sha256`.
4. Run §6 validations.
5. Attest: **no** `create_all`, **no** `alembic stamp`, **no** other dump used on rebuild path.
6. If §5.1a selected a data adjunct: apply only that file after schema restore; verify its checksum.

### 5.3 Alembic marker policy (reviewer **must** select and justify one)

| Policy | Mark |
|--------|------|
| **P1** Retain `alembic_version = 030_ap_payment_run_items` in snapshot; after Baseline N, **additive Alembic only** (no stamp-as-fix) | [ ] |
| **P2** Introduce explicit Baseline N revision (new additive revision documenting Baseline N as start); document in provenance | [ ] |
| **P3** Clear marker + Baseline N as sole greenfield start (document carefully; additive revisions start from a defined next id) | [ ] |

**Operator note:** architecture decision is additive migrations after Baseline N. Reviewer must pick P1, P2, or P3 — leaving all three open blocks §8.

**Justification (required):** ________

**Additive procedure after acceptance (reviewer confirm):** new DDL lands as new Alembic revisions applied to Baseline N environments; never `stamp` to hide missing objects.

### 5.4 Reviewer acceptance of §5

[ ] Accept [ ] Accept with edits [ ] Reject  
(Requires §5.1a data policy and §5.3 policy + justification.)

---

## 6. Validation commands and expected results

```sql
-- Identity
SELECT udt_name FROM information_schema.columns
 WHERE table_schema='public' AND table_name='rbac_users' AND column_name='id';
-- EXPECT: uuid

-- Membership table
SELECT EXISTS (
  SELECT 1 FROM information_schema.tables
  WHERE table_schema='public' AND table_name='workspace_members'
);
-- EXPECT: true

-- Membership FKs (workspace_members)
SELECT kcu.column_name, ccu.table_name AS ref_table, ccu.column_name AS ref_col
FROM information_schema.table_constraints tc
JOIN information_schema.key_column_usage kcu
  ON tc.constraint_name=kcu.constraint_name AND tc.table_schema=kcu.table_schema
JOIN information_schema.constraint_column_usage ccu
  ON ccu.constraint_name=tc.constraint_name AND ccu.table_schema=tc.table_schema
WHERE tc.table_schema='public' AND tc.table_name='workspace_members'
  AND tc.constraint_type='FOREIGN KEY'
ORDER BY 1;
-- EXPECT: workspace_id→workspaces.id ; user_id→rbac_users.id

-- workspace_user_roles FKs
SELECT kcu.column_name, ccu.table_name AS ref_table
FROM information_schema.table_constraints tc
JOIN information_schema.key_column_usage kcu
  ON tc.constraint_name=kcu.constraint_name AND tc.table_schema=kcu.table_schema
JOIN information_schema.constraint_column_usage ccu
  ON ccu.constraint_name=tc.constraint_name AND ccu.table_schema=tc.table_schema
WHERE tc.table_name='workspace_user_roles' AND tc.constraint_type='FOREIGN KEY';
-- EXPECT: workspace_id→workspaces ; user_id→rbac_users

-- user_id type
SELECT udt_name FROM information_schema.columns
 WHERE table_name='workspace_members' AND column_name='user_id';
-- EXPECT: uuid

-- Payment-run 029/030
SELECT column_name FROM information_schema.columns
 WHERE table_name='ap_payment_runs'
   AND column_name IN ('payment_date','notes','bank_account')
ORDER BY 1;
-- EXPECT: bank_account, notes, payment_date

SELECT tc.constraint_name
FROM information_schema.table_constraints tc
JOIN information_schema.key_column_usage kcu
  ON tc.constraint_name=kcu.constraint_name
WHERE tc.table_name='ap_payment_run_items' AND tc.constraint_type='FOREIGN KEY'
  AND kcu.column_name='payment_run_id';
-- EXPECT: 1 row (CASCADE to ap_payment_runs)
```

Optional: staging API `GET /health` → `db_ok: true` (loopback only).

Preflight §2.0 must already have passed on the build DB before these post-DDL checks.

### Reviewer acceptance of §6

[ ] Accept [ ] Accept with edits [ ] Reject

---

## 7. Explicit exclusions

Independent reviewer confirms the following remain **out of scope** for Phase B / this return:

| Exclusion | Confirm |
|-----------|---------|
| Production / RDS | [ ] |
| Supabase writes | [ ] |
| CoA seed 1001–1004 | [ ] |
| H1 beyond membership schema in §2 | [ ] |
| H2 settlement JE unique index | [ ] |
| F01–F20 / settlement acceptance | [ ] |
| AR / Working Capital / CFO implementation | [ ] |
| Git commit / push / deploy | [ ] |
| Unreviewed `create_all` / Alembic stamp-as-fix | [ ] |
| Treating this draft as Phase B auth without §8 signature + operator Phase B auth | [ ] |

---

## 8. Independent reviewer attestation (mandatory)

This package is **invalid for Phase B** until completed.

| Field                                  | Value                                                    |
| -------------------------------------- | -------------------------------------------------------- |
| Reviewer name                          | manasa padavala                                          |
| Date                                   | 16/12/2026                                               |
| UUID identity (§1)                     | Confirmed / Conditions / Rejected                        |
| Target (§3.1)                          | A / B / Other                                            |
| Preflight orphans/duplicates (§2.0)    | Accepted / Conditions                                    |
| Alembic policy (§5.3)                  | P1 / P2 / P3 + justification recorded                    |
| Data / seed handling (§5.1a)           | Schema-only / smoke data / Other                         |
| ORM + auth workflow (§2.5)             | Accepted / Conditions                                    |
| `auth.py` fail-visible (§2.3)          | Include / Defer                                          |
| §§2–7                                  | All accepted / Accepted with attached edits / Rejected   |
| Recommended operator Phase B next step | Authorise / Authorise with conditions / Do not authorise |

**§8 is incomplete if any of §0 items 1–4 or §2.5 are blank.**

**Attestation statement (sign):**

> I have reviewed the Phase A design and this return package. I confirm or condition the UUID identity strategy and the exact Phase B implementation package above. This signature does **not** by itself authorise DDL; the operator must issue a separate Phase B authorisation naming target database and permitted operations.

**Signature / mark:** ___manasa padavala________

---

## 9. Operator Phase B gate (not this document)

After §8 is signed, operator issues a separate auth that must name at minimum:

- Target DB/container  
- Exact operations from §§2–5  
- Backup path  
- Validation §6 required before snapshot freeze  
- Exclusions §7 restated

Only then may Cursor (or ops) execute Phase B.

---

## 10. Next milestone (programme)

1. Independent reviewer completes §8.
2. Separate Phase B operator authorisation.
3. Baseline N implementation + validation + acceptance.
4. **AP operational acceptance** (separate gates: CoA, H1, H2, F-suite).
5. AR → Working Capital → CFO — without rebuilding architecture.

---

*Draft prepared from Phase A for reviewer completion; 2026-12-16 operator review added §0 sign-off conditions. No DDL/DML executed. This file is not reviewer approval until §8 is signed by the independent reviewer.*
