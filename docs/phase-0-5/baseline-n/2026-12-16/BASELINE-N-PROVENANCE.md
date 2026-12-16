# Baseline N provenance

**Date:** 2026-12-16  
**Git SHA (frozen, uncommitted Phase B code):** `a0a320a` / `a0a320a9dde5fad900d0d21a57b1fa2b4fbc187e`  
**Owner override:** `docs/phase-0-5/AP-SLICE1-PHASE-B-OWNER-OVERRIDE.md`  
**Reviewer §8:** not completed; owner overrode independent-review prerequisite for this staging work

## Database identity

| Role | Container | Host | Database |
|------|-----------|------|----------|
| Source schema (read-only dump) | `ap-slice1-staging-pg` | `127.0.0.1:55433` | `ap_slice1_staging` |
| Target A build | `ap-slice1-baseline-n-build` | `127.0.0.1:55434` | `ap_slice1_baseline_n` |
| G7 verify | `ap-slice1-baseline-n-verify` | `127.0.0.1:55435` | `ap_slice1_baseline_n_verify` |
| Engine | PostgreSQL 16.16 | | |

Production/RDS and Supabase were not used.

## Procedure

1. Created disposable Target A (`55434`).  
2. Schema-only restore from prior staging snapshot (`55433` read-only).  
3. Preflight orphans/duplicates: all zero.  
4. Created `workspace_members` (`user_id UUID` FKs) and WUR FKs; role column `workspacerole` enum.  
5. Recorded Alembic marker `036_baseline_n` after membership objects existed.  
6. Synthetic ORM membership insert/lookup succeeded on Target A.  
7. Schema-only dump + alembic_version adjunct.  
8. Verify DB restored **only** from those artefacts (no `create_all`, no stamp). Catalog checks passed. Verify DB has 0 users.

## Artefacts

| File | SHA-256 |
|------|---------|
| `baseline-n-schema.sql` | `879b03148d9f1ed9474693568e9d35a49165da92a93bf81f7974f6df479efcad` |
| `baseline-n-alembic-version.sql` | `ef552f2e47568e620e17b16a9f4537b806e9cdb898a879a6da429e8b0b7504e2` |

## Alembic policy (P2)

Historical chain 001–035 is not a greenfield source (fails at 003; 034/035 are not idempotent while snapshot already contains later ORM objects).  
Baseline N restore is the greenfield start. Revision `036_baseline_n` records membership. Future DDL is additive after `036_baseline_n`. Do not `stamp` to hide missing objects. Do not run `alembic upgrade` from 030 on a Baseline N database.

## Data policy

Schema-only. Alembic marker row is the only data adjunct. No CoA seed, no customer data.
