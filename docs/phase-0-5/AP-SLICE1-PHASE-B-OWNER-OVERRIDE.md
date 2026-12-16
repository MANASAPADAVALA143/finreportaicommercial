# Phase B — Owner override of independent-review prerequisite

**Recorded:** 2026-12-16  
**Programme:** GNANOVA Finance Intelligence OS — M1  
**Git:** Frozen at `a0a320a` (no commit/push)

## Authorisation

The application owner explicitly authorised Phase B and overrode the independent-review prerequisite for **staging-only** work.

| Control | Authorisation |
|---------|----------------|
| Target | **A** — fresh disposable PostgreSQL 16 |
| Identity | UUID for `rbac_users.id`, `rbac_companies.id`, FKs to `rbac_users.id` |
| Domain IDs | VARCHAR(36) retained |
| Baseline | Schema-only |
| Test data | Synthetic only |
| Membership | `workspace_members` + required user FKs |
| Production | NO-GO |
| Git | Frozen at `a0a320a` |

## Exclusions unchanged

Production/RDS, Supabase writes, CoA seed, H1/H2, F01–F20, AR/WC/CFO, commits/pushes/deploy.

Reviewer §8 was **not** completed. This record is an owner override, not reviewer attestation.
