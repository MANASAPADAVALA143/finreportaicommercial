# AP Slice 1 — Schema Baseline Remediation Decision (Read-Only)

**Status:** Decision document — **not authorised for execution**  
**Date:** 2026-12-15  
**Git (frozen):** `a0a320a`  
**Inputs:** `AP-SLICE1-POST-MIGRATE-SCHEMA-INTEGRITY-REVIEW.md`, AUTH-MIGRATE evidence, Alembic tree (34 revisions, head `035`), ORM models / `main._run_critical_migrations`  
**Governance:** M1 acceptance blocked. No DDL/DML, H1/H2, F01–F20, production, commit, or push until a remediation option is **approved** and separately authorised.

---

## 1. Problem statement

Staging PostgreSQL shows Alembic marker `030_ap_payment_run_items` and payment-run tables that match the narrow 029/030 contract. The wider database is a **hybrid**: ORM-created objects + stamped ancestors + two executed migrations.

That baseline **cannot yet be trusted** for AP operational acceptance. The issue is not only a missing `workspace_members` table; it is the absence of a **reproducible, reviewed schema foundation**.

This document compares two deliberate architecture options. It does **not** recommend “run `create_all` again” or “stamp another revision” as a fix — those hide drift.

---

## 2. Codebase facts that constrain the decision

| Fact | Implication |
|------|-------------|
| `alembic upgrade` from empty fails at **003** (`disclosure_notes` → `trial_balances`) | Historical chain is not currently reproducible |
| **No Alembic revision creates `trial_balances`** (only 003/005 reference it) | Option A requires inventing missing DDL, not just “fixing” 003 |
| **No Alembic revision creates `rbac_users` / `rbac_companies`** (015/012/013 *alter* or FK to them) | Option A must backfill RBAC DDL before 012+ |
| **012 creates `workspace_members` with `user_id String(36)` FK → `rbac_users.id`**, while ORM `RbacUser.id` uses Postgres **UUID** via `_uuid_col` | Even a repaired chain recreates the varchar/uuid conflict unless identity strategy is unified |
| **012 FKs `uae_purchase_invoices.journal_entry_id` → `uae_journal_entries.id` but never creates `uae_journal_entries` / `uae_accounts`** | Option A hits further hard failures after 003 |
| Runtime bootstrap is **`_run_critical_migrations` / lenient create without FKs** | Production-shaped DBs have long relied on ORM, not clean Alembic |
| Payment-run **029/030** are additive `IF NOT EXISTS` SQL and match staging for that surface | Additive migration pattern already works once a baseline exists |
| Integrity review: `workspace_members` **missing**; CoA 1001–1004 **empty**; JE reference unique **absent** (H2 held); ORM/Alembic drift (e.g. `bank_reconciliations`) | Five governance areas remain visible under either option |

---

## 3. Option A — Repair historical Alembic

### Intent
Make `alembic upgrade head` (or at least through AP-critical head) succeed on an empty Postgres database, then rebuild staging exclusively from that chain.

### Work content (illustrative, not authorised)

1. Insert or rewrite early revisions so `trial_balances` (and any other missing parents) exist before 003/005.  
2. Add authentic `CREATE` for `rbac_companies` / `rbac_users` (and related) before 012/013/015.  
3. Add `CREATE` for `uae_journal_entries`, `uae_journal_lines`, `uae_accounts` (and other FK parents) before 012’s purchase-invoice FK.  
4. Reconcile identity types: either change Alembic 012/013 to UUID FKs, or change ORM `_uuid_col` to String(36) and migrate existing uuid columns — **one** strategy.  
5. Re-run empty-DB upgrade; fix the next failure; repeat until head (or an agreed AP cut at 030/035).  
6. Drop and rebuild staging from the repaired chain only (no ORM bootstrap).  
7. Diff resulting schema vs current ORM models; close remaining gaps with additive revisions.

### Affected tables / areas (primary)

| Area | Tables / objects |
|------|------------------|
| Broken early chain | `trial_balances`, disclosure/board-pack dependents |
| RBAC / workspace | `rbac_companies`, `rbac_users`, `workspaces`, `workspace_members`, `workspace_vat_settings`, `workspace_user_roles` |
| UAE AP/GL | `uae_accounts`, `uae_journal_entries`, `uae_journal_lines`, `uae_vendors`, `uae_purchase_invoices`, `uae_purchase_invoice_lines`, `ap_companies` |
| Payment runs | `ap_payment_runs`, `ap_payment_run_items` (already have 029/030) |
| Drift examples | `bank_reconciliations` / recon suite vs ORM names |
| Entire 001→035 tree | 34 revision files — many assume tables created outside Alembic |

### Risks

| Risk | Severity |
|------|----------|
| Large, error-prone rewrite of historical migrations already “applied” (via stamp) in some environments | High |
| False sense of history: rewriting 001–012 changes provenance of past environments | High |
| Long calendar time before M1 can resume; blocks Finance OS programme | High |
| Still must solve UUID vs String(36) as a product decision inside the repair | High |
| Risk of “fix forward” patches that diverge from live ORM anyway | Medium |

### Pros

- Long-term purity: empty DB → `alembic upgrade` is the single source of truth.  
- Best fit if the organisation requires auditability of every historical DDL step.

### Cons

- **Not a small repair** — missing creates for core AP/GL/RBAC mean reconstructing a large fraction of the schema inside early migrations.  
- Conflicts with how the running app already bootstraps (ORM).  
- Highest delay to M1 / AP acceptance.

### Validation criteria (Option A exit)

1. Fresh empty Postgres: `alembic upgrade 030_ap_payment_run_items` (and separately `upgrade head`) completes with **zero** errors.  
2. No use of `create_all` / `_run_critical_migrations` required to boot AP settle paths.  
3. `workspace_members` exists with **valid FKs** matching chosen identity strategy.  
4. Schema diff (information_schema + constraints) vs ORM models for AP/GL/payment-run set = **empty critical diff**.  
5. Repeatable: second empty rebuild produces identical schema checksum.  
6. Staging rebuilt only via Alembic; integrity review BLOCKERs B1–B4 cleared.

---

## 4. Option B — Adopt a reviewed ORM / schema snapshot baseline

### Intent
Formally designate a **reviewed schema snapshot** as Baseline N. Document provenance. Treat historical 001–035 as **legacy** (kept for archaeology / existing DBs, not for greenfield rebuild). All future changes are **additive Alembic revisions** from Baseline N.

This is **not** informal stamping. It is an architecture decision with artefacts and gates.

### Work content (illustrative, not authorised)

1. **Identity strategy decision (prerequisite):** unify `rbac_users.id` and all workspace membership FKs (recommend one: either all `UUID` or all `VARCHAR(36)` — document choice).  
2. **Build Baseline N on disposable staging** using an explicit, reviewed procedure (e.g. controlled model metadata export / reviewed `pg_dump --schema-only`), **after** fixing membership FK types so `workspace_members` creates with constraints — not by blindly re-running today’s broken create_all.  
3. Capture artefacts: schema-only dump, table/constraint inventory, SHA checksum, list of AP-critical objects.  
4. Introduce Alembic **Baseline N** revision (empty upgrade or “baseline stamp” policy) that new environments apply after restoring the dump **or** that encodes the dump as the starting point — exact mechanism chosen in implementation auth.  
5. Preserve 029/030 semantics as already-applied relative to Baseline N (or re-express as no-ops / verified present).  
6. Document ORM/Alembic drift register (`bank_reconciliations`, etc.) with accept / add / defer decisions.  
7. Disable or gate runtime “create missing tables” for staging/prod once Baseline N is the boot path (follow-on auth).  
8. Only then authorise CoA seed, H1, H2, F-suite under separate gates.

### Affected tables / areas (primary)

| Area | Treatment under Baseline N |
|------|----------------------------|
| Full public schema (~200 tables) | Included in reviewed snapshot once identity + membership fixed |
| `workspace_members` + RBAC | Must be correct **in the baseline** before freeze |
| UAE AP/GL + payment runs | Must match integrity-review “Pass” surfaces + FK policy |
| Drift objects (e.g. `bank_reconciliations`) | Explicit accept/defer/add in drift register |
| Legacy Alembic 001–035 | Frozen legacy; not used for greenfield staging rebuild |
| Future H2 unique index, CoA seed | Additive migrations / authorised seeds **after** baseline acceptance |

### Risks

| Risk | Severity |
|------|----------|
| Snapshot captures accidental drift if review is shallow | High — mitigated by checklist + dual review |
| Teams keep using create_all and re-poison baseline | High — mitigated by policy to gate bootstrap |
| Legacy chain remains confusing unless clearly marked deprecated | Medium |
| Production cutover later needs separate baseline apply plan | Medium (out of M1 staging scope but must be planned) |

### Pros

- Matches **actual** codebase behaviour (ORM has been the real schema factory).  
- Faster path to a **honest, reproducible** staging foundation for M1.  
- Additive migrations (already proven by 029/030 style) remain the change-control mechanism going forward.  
- Forces the identity/FK decision into the baseline instead of papering over with lenient create.

### Cons

- Does not reconstruct historical DDL story for 001–003.  
- Requires discipline: baseline provenance docs + forbidding silent create_all in controlled envs.  
- Must still reconcile drift register (not automatic).

### Validation criteria (Option B exit)

1. Written **Baseline N provenance**: how built, git SHA (`a0a320a` or successor when unfrozen), who reviewed, checksum of schema dump.  
2. Fresh staging rebuild from Baseline N artefacts only (no ad-hoc create_all) succeeds.  
3. `workspace_members` present with **enforced FKs** consistent with identity strategy.  
4. Payment-run 029/030 contract still satisfied (columns/indexes/CASCADE).  
5. AP/GL FKs for JE ↔ lines ↔ accounts ↔ PI present per policy.  
6. Drift register published; no unexplained CRITICAL gaps for AP settle path.  
7. Alembic policy: new revisions are additive from Baseline N; integrity review B1–B4 reframed and cleared under the new policy.  
8. Explicit **ban** on stamp-as-fix and on unreviewed create_all for staging acceptance.

---

## 5. Comparison matrix

| Criterion | Option A — Repair Alembic | Option B — Reviewed ORM/snapshot baseline |
|-----------|---------------------------|-------------------------------------------|
| Honesty about current system | Low until long repair done | High if provenance is rigorous |
| Effort to M1-ready staging | Very high | Medium (still requires identity + membership fix) |
| Empty-DB reproducibility | Excellent after completion | Excellent via dump+additive / Baseline N |
| Risk of hiding drift | Medium (rewrite history) | Low if review gates hold; High if “just create_all” |
| Fit to codebase | Poor (Alembic incomplete) | Good (ORM is de facto schema source) |
| Fit to Finance OS programme (AP→AR→WC→CFO) | Delays all modules | Unblocks AP foundation sooner |
| Production story later | Clean upgrade path | Needs documented baseline apply + additive |

---

## 6. Mapping to the five visible governance areas

| Area | Option A | Option B |
|------|----------|----------|
| **1. Migration baseline** | Repair 001→head until reproducible | Freeze Baseline N + additive only |
| **2. Workspace membership / UUID vs String(36)** | Must fix inside repaired 012 + ORM | Must fix **before** snapshot freeze |
| **3. CoA 1001–1004** | Seed after rebuild (separate auth) | Seed after baseline accept (separate auth) |
| **4. Settlement JE uniqueness (H2)** | Held; additive unique index after baseline | Held; same |
| **5. ORM/Alembic drift** | Closed by making Alembic complete | Closed via drift register + selective additive DDL |

Neither option implements H1/H2 or F-tests by itself. Both keep production NO-GO until M1 acceptance.

---

## 7. Recommended path

**Recommend Option B — Adopt a reviewed schema snapshot baseline**, evaluated against this codebase:

- The Alembic chain is not “one bug at 003”; it **never creates** several parents that later revisions assume (`trial_balances`, `rbac_users`, `uae_journal_entries`, …).  
- The running application already treats ORM metadata + lenient create as the bootstrap path.  
- 029/030 already demonstrate the correct **forward** control model: additive, explicit, reviewable migrations on top of an existing schema.

**Option B must be deliberate:**

1. Architecture decision recorded (this document + approval).  
2. Identity strategy chosen and applied before baseline freeze.  
3. `workspace_members` restored **with** valid FKs in the baseline.  
4. Schema dump + inventory + checksum + dual review.  
5. Drift register for non-AP objects (including `bank_reconciliations`).  
6. Separate authorisations for: baseline apply on staging → CoA seed → H1 → H2 → F01–F20.

**Do not** treat “create_all + stamp 030” (already done informally) as Option B. That was a migrate workaround; Option B is a **governed baseline**.

**Defer Option A** unless compliance explicitly requires a reconstructible 001→head narrative before any further M1 work. If required later, Option A can still be pursued as a parallel long-running track without blocking a Baseline-N staging path — but that is a separate programme decision.

---

## 8. Decision record

```
Decision:  [x] Option B approved (architecture direction) — see AP-SLICE1-OPTION-B-APPROVED.md
           [ ] Option A
           [ ] Neither (specify)
Approver:  Operator (Cursor chat), 2026-12-15
Notes:     Identity strategy left open for engineering reviewer.
Next auth: AUTH-SCHEMA-BASELINE-N — proposed in AP-SLICE1-AUTH-SCHEMA-BASELINE-N-REQUEST.md
           Implementation (Phase B DDL) NOT authorised until reviewer package + operator auth.
```

Until Phase B is separately authorised: **no DDL/DML**, no H1/H2, no F-suite, no production, no commit/push. Git remains frozen at `a0a320a`.

---

## 9. Stop

This deliverable is read-only analysis and recommendation only. No schema or data changes were made in preparing this document.
