# AUTH-SCHEMA-BASELINE-N — Implementation Authorisation Request

**Programme:** GNANOVA Finance Intelligence OS  
**Milestone:** M1 — AP Operational Acceptance  
**Architecture decision:** Option B — Reviewed Schema Snapshot Baseline  
**Architecture approval record:** `AP-SLICE1-OPTION-B-APPROVED.md`  
**Current Git reference:** `a0a320a`  
**Status:** Proposed authorisation — pending independent review and explicit operator approval  
**Prepared:** 2026-12-15  

**Purpose of this gate:** Establish a reviewed, reproducible staging baseline — **not** AP settlement testing or production change.

**No implied authority:** Reviewer approval, architecture approval, and implementation approval are separate decisions. No operation is permitted solely because this request has been prepared.

---

## 1. Objective

Establish a reproducible, independently reviewed PostgreSQL staging baseline (**Baseline N**) for AP Slice 1.

The baseline must resolve the identity and workspace-membership design before being frozen. It must have documented provenance, a schema inventory, checksum, and ORM/Alembic drift register.

This authorisation does **not** approve production changes or AP settlement acceptance testing.

---

## 2. Required reviewer gates (G1–G7)

G1–G7 are **review and validation** gates. Approval to proceed through them does **not** automatically authorise every database modification.

| Gate | Required evidence | Exit condition |
|------|-------------------|----------------|
| **G1 — Identity** | ORM models, DB types, FK usage, application code dependencies | One documented identity strategy (UUID **or** VARCHAR(36)) |
| **G2 — Membership** | `workspace_members`, `workspace_user_roles`, RBAC relationships | Required membership tables and enforced FKs |
| **G3 — Baseline procedure** | Exact schema-generation and snapshot procedure | Reproducible, documented procedure |
| **G4 — Schema inventory** | Tables, columns, types, indexes, constraints, defaults, FKs | AP-critical objects reviewed |
| **G5 — Drift register** | ORM/Alembic differences, including missing objects | Every difference classified: **accept**, **add**, or **defer** |
| **G6 — Baseline provenance** | Schema dump, Git SHA, checksum, review record | Baseline N independently signed off |
| **G7 — Rebuild test** | Fresh disposable staging environment | Rebuilt **without** ad-hoc `create_all` or stamp-as-fix |

---

## 3. Proposed scope

### Phase A — Read-only engineering assessment

*(May proceed only when operator authorises Phase A explicitly; still no DDL/DML.)*

1. Inspect ORM models and PostgreSQL schema definitions.  
2. Trace `rbac_users.id` and all dependent user/membership foreign keys.  
3. Compare UUID and VARCHAR(36) identity implications.  
4. Identify the required `workspace_members` and `workspace_user_roles` structure.  
5. Produce a dependency map and recommend **one** identity strategy.  
6. Inventory AP-critical schema objects and ORM/Alembic drift.  

**Deliverable:** Identity and Baseline N implementation design.

### Phase B — Controlled staging remediation

**Only after separate written implementation approval:**

1. Apply the approved identity strategy to the dedicated staging environment.  
2. Restore workspace membership with enforced foreign keys.  
3. Validate relevant RBAC and workspace relationships.  
4. Build the reviewed Baseline N schema snapshot.  
5. Generate schema-only dump, inventory, and SHA-256 checksum.  
6. Record Git provenance and exact creation procedure.  

**Target (when authorised):** dedicated staging only — `127.0.0.1:55433` / `ap_slice1_staging` / `ap-slice1-staging-pg` (or a fresh disposable clone of that class).  
**No production or customer database access.**

### Phase C — Independent validation

1. Independently review the baseline artefacts.  
2. Rebuild a fresh disposable staging database from the approved baseline.  
3. Verify schema reproducibility and critical constraints.  
4. Verify payment-run 029/030 compatibility.  
5. Publish the ORM/Alembic drift register.  
6. Obtain explicit Baseline N acceptance.  

---

## 4. Explicit exclusions

This request does **not** authorise:

- Production or RDS changes  
- Supabase writes  
- CoA seed for accounts 1001–1004  
- H1 membership-path implementation beyond the specifically approved baseline work  
- H2 settlement JE unique index  
- F01–F20 settlement tests  
- AP settlement or reconciliation acceptance  
- AR, Working Capital, or CFO implementation  
- Git commits, pushes, or deployment  
- Unreviewed `create_all`, Alembic stamping, or destructive schema operations  

---

## 5. Approval requirements

### Independent reviewer must approve

- Identity strategy and migration implications  
- Workspace membership schema and FK design  
- Baseline creation procedure  
- Baseline provenance and checksum requirements  
- Drift register and acceptance criteria  
- Fresh staging rebuild test plan  

**Reviewer return package (required before operator implementation approval):**

1. Approved identity strategy (UUID **or** VARCHAR(36))  
2. Exact tables and constraints to change  
3. Exact staging target and operation list  
4. Backup and rollback approach  
5. Validation commands and expected results  
6. Explicit exclusions confirmed  

### Operator must then explicitly authorise

- Exact staging changes  
- Target database  
- Permitted operations  
- Phase B (and later Phase C) start  

---

## 6. Completion criteria

AUTH-SCHEMA-BASELINE-N is complete **only** when:

- [ ] Identity strategy is documented and approved  
- [ ] Workspace membership has enforced, valid foreign keys  
- [ ] Baseline N schema artefacts are captured and independently reviewed  
- [ ] Fresh staging rebuild succeeds from approved artefacts  
- [ ] Payment-run 029/030 contract is preserved  
- [ ] Drift register has no unexplained critical AP-path gaps  
- [ ] Baseline N acceptance is recorded  

---

## 7. After this gate (programme sequence — not authorised here)

1. **Baseline N accepted** — reliable staging foundation  
2. **CoA and AP integrity gates** — separately authorise CoA seed, H1, H2, settlement validation  
3. **AP operational acceptance** — invoice → payment → reconciliation  
4. **AR acceptance** — invoices, receipts, cash application, GL reconciliation  
5. **Working Capital and CFO** — verified AP/AR/bank into forecast and ledger-backed CFO  

---

## 8. Decision boxes

```
Architecture (Option B):     APPROVED (see AP-SLICE1-OPTION-B-APPROVED.md)
Identity (UUID):             OPERATOR-APPROVED 2026-12-15 (not independent reviewer sign-off)
                             Evidence: docs/phase-0-5/AP-SLICE1-IDENTITY-UUID-OPERATOR-APPROVED.md
                             Phase A design: docs/phase-0-5/AP-SLICE1-PHASE-A-BASELINE-N-ENGINEERING-DESIGN.md
Independent reviewer G1–G7:  [ ] Pending   [ ] Approved with conditions: ________
Phase A (read-only design):  [x] Authorised and completed 2026-12-15
Phase B (staging DDL):       [ ] Not authorised   [ ] Authorised: ________ date
Phase C (rebuild/sign-off):  [ ] Not authorised   [ ] Authorised: ________ date
Baseline N acceptance:       [ ] Not accepted     [ ] Accepted: ________ date
```

---

## 9. Control reminder

Do **not** start remediation (Phase B) until the independent reviewer **signs** `AP-SLICE1-AUTH-SCHEMA-BASELINE-N-REVIEWER-RETURN.md` (§8) and the operator issues a separate, explicit Phase B implementation approval naming target database and allowed operations.

**Reviewer return deliverable:** `AP-SLICE1-AUTH-SCHEMA-BASELINE-N-REVIEWER-RETURN.md` (draft for attestation; invalid for DDL until signed).
