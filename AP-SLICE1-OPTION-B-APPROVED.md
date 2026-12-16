# AP Slice 1 — Option B Architecture Approval

**Recorded:** 2026-12-15  
**Programme:** GNANOVA Finance Intelligence OS — M1 AP Operational Acceptance  
**Git:** Frozen at `a0a320a`  
**Prior decision doc:** `AP-SLICE1-SCHEMA-BASELINE-REMEDIATION-DECISION.md`

## Decision

| Item | Decision |
|------|----------|
| Schema strategy | **Option B approved** — Reviewed schema snapshot (Baseline N) |
| Baseline | Reviewed schema snapshot — Baseline N |
| Identity strategy | **UUID** — operator-approved 2026-12-15 (`docs/phase-0-5/AP-SLICE1-IDENTITY-UUID-OPERATOR-APPROVED.md`); independent reviewer confirmation still required before Phase B |
| Domain identifiers | VARCHAR(36) retained |
| Future migrations | Additive Alembic migrations only |
| Git | Frozen at `a0a320a` |
| Production | No access or changes authorised |
| Implementation (Phase B) | **Not yet authorised** |

## Attestation

Operator direction in Cursor chat (2026-12-15): Option B is the architecture direction.  
Later same day: operator approved Phase A UUID identity recommendation. Phase B not authorised; independent reviewer package still required.

## What this does *not* authorise

- AUTH-SCHEMA-BASELINE-N Phase B/C database work  
- CoA seed, H1, H2, F01–F20  
- Production / RDS / Supabase writes  
- Commit, push, or deployment  
- Unreviewed `create_all` or Alembic stamp-as-fix  
- Treating operator UUID approval as independent reviewer sign-off  

## Next gate

Independent reviewer confirms UUID + returns Phase B package (tables/constraints, target, backup/rollback, validation, snapshot/checksum, exclusions).  
Then separate operator Phase B authorisation.  
See `AP-SLICE1-AUTH-SCHEMA-BASELINE-N-REQUEST.md` and Phase A design.
