# AP Slice 1 — Identity Strategy: Operator Approval (UUID)

**Recorded:** 2026-12-15  
**Programme:** GNANOVA Finance Intelligence OS — M1 AP Operational Acceptance  
**Source design:** `docs/phase-0-5/AP-SLICE1-PHASE-A-BASELINE-N-ENGINEERING-DESIGN.md`  
**Architecture:** Option B — Baseline N (`AP-SLICE1-OPTION-B-APPROVED.md`)  
**Git:** Frozen at `a0a320a`

## Decision

| Decision | Status |
|----------|--------|
| Option B — Baseline N | Approved |
| RBAC identity — **UUID** | **Approved by operator** |
| Domain identifiers — VARCHAR(36) | Retain |
| Workspace membership design | Approved **direction**, subject to independent reviewer validation |
| Phase B database implementation | **Not yet authorised** |
| Production / Supabase writes | Not authorised |
| Git | Frozen at `a0a320a` |

## Attestation

Operator direction in Cursor chat (2026-12-15): approval of the Phase A engineering recommendation — UUID identity strategy as proposed. Domain keys remain VARCHAR(36).

## Explicit non-approvals

This record does **not** constitute:

- Independent reviewer approval of G1–G7  
- Permission to execute DDL/DML or Phase B  
- Baseline N acceptance  
- CoA seed, H1, H2, F01–F20, AR/WC/CFO, commit/push, or production access  

## Locked engineering meaning (operator)

1. `rbac_users.id` / `rbac_companies.id` remain / are treated as **UUID** on Postgres.  
2. Foreign keys to `rbac_users.id` (including proposed `workspace_members.user_id` and `workspace_user_roles.user_id`) are **UUID**.  
3. Workspaces, AP/GL, payment-run entity keys remain **VARCHAR(36)**.  

Exact DDL, target, backup/rollback, and validation remain with the **independent reviewer return package**, then a **separate** operator Phase B authorisation.

## Next action

Independent reviewer completes and **signs**  
`AP-SLICE1-AUTH-SCHEMA-BASELINE-N-REVIEWER-RETURN.md`  
(draft pre-filled from Phase A; not valid for Phase B until §8 attestation).

Then: separate Phase B operator authorisation → Baseline N → **AP acceptance → AR → Working Capital → CFO** (architecture not reopened).
