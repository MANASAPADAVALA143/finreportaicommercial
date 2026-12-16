# AUTH-SCHEMA-BASELINE-N — Independent Reviewer Checklist

**Use with:** `AP-SLICE1-AUTH-SCHEMA-BASELINE-N-REQUEST.md`  
**Architecture:** Option B approved (`AP-SLICE1-OPTION-B-APPROVED.md`)  
**Git:** `a0a320a` (frozen)  
**Mode until operator Phase B auth:** review / design only — no DDL/DML

Return this package completed. Operator implementation approval depends on it.

---

## Reviewer identity

| Field | Value |
|-------|-------|
| Reviewer name | |
| Date | |
| Scope reviewed | G1–G7 + Phase A/B/C request |

---

## Gate assessments

### G1 — Identity

- [ ] ORM `rbac_users.id` and `_uuid_col` behaviour reviewed  
- [ ] Live staging types reviewed (read-only)  
- [ ] Dependent FKs mapped (`workspace_members`, `workspace_user_roles`, audit, eliminations, …)  
- [ ] App code assumptions reviewed (string UUID vs native UUID)  

**Recommended strategy:** [x] UUID (operator-approved 2026-12-15)    [ ] VARCHAR(36)  

**Independent reviewer confirms UUID:** [ ] Yes    [ ] No / conditions: ________  

**Rationale (required):**

**Migration implications (required):**

---

### G2 — Membership

- [ ] Target DDL for `workspace_members` (columns, PK, unique, FKs) specified  
- [ ] Target DDL for `workspace_user_roles` (columns, unique, FKs) specified  
- [ ] Alignment with `workspaces` / `rbac_users` confirmed  

**Exact tables/constraints to change (list):**

---

### G3 — Baseline procedure

- [ ] Schema generation steps documented (ordered, reproducible)  
- [ ] Explicit ban on ad-hoc `create_all` and stamp-as-fix for rebuild path  
- [ ] Snapshot artefact list defined (dump, inventory, checksum)  

**Procedure summary / reference path:**

---

### G4 — Schema inventory

- [ ] AP-critical object list defined (payment runs, JE, PI, accounts, RBAC, workspace)  
- [ ] Review method for columns/types/indexes/constraints/defaults/FKs agreed  

---

### G5 — Drift register

- [ ] Template accepted: difference → **accept** / **add** / **defer**  
- [ ] Known items included at minimum: `workspace_members` missing; `bank_reconciliations`; lenient FK drops; JE reference unique (H2 held/defer)  

---

### G6 — Provenance

- [ ] Require: schema-only dump, Git SHA, SHA-256 checksum, dual review record  
- [ ] Naming convention for Baseline N artefacts agreed  

---

### G7 — Rebuild test

- [ ] Fresh disposable staging target defined  
- [ ] Rebuild steps use **only** approved artefacts  
- [ ] Validation commands and expected results listed below  

---

## Mandatory return package

### 1. Approved identity strategy

`UUID` / `VARCHAR(36)`: ________

### 2. Exact tables and constraints to change

|

### 3. Exact staging target and operation list

- Host/DB/container:  
- Permitted operations (Phase B):  
- Forbidden operations:  

### 4. Backup and rollback approach

|

### 5. Validation commands and expected results

|

### 6. Explicit exclusions confirmed

- [ ] Production/RDS  
- [ ] Supabase writes  
- [ ] CoA 1001–1004 seed  
- [ ] H1 beyond approved baseline membership schema  
- [ ] H2 unique index  
- [ ] F01–F20 / settlement acceptance  
- [ ] AR / WC / CFO  
- [ ] Commit / push / deploy  
- [ ] Unreviewed create_all / stamp-as-fix / destructive ops outside approved list  

---

## Reviewer decision

| Decision | Mark |
|----------|------|
| Approve request for operator Phase A (read-only design) only | [ ] |
| Approve request structure; Phase B still blocked pending design artefacts | [ ] |
| Approve full Phase B scope **as written** (still needs separate operator auth) | [ ] |
| Reject / conditions | [ ] |

**Conditions / notes:**

**Signature / attestation:**
