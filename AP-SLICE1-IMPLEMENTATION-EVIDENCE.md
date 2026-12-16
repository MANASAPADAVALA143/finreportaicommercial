# AP Slice 1 — Final Persisted Journal Concurrency Evidence

**Generated:** 2026-12-14T18:30:00+05:30
**PATCH_SHA256:** 823F507FC67CFB7BFFC710AA263E5CCA146BE64891B3A1C84104C12ECAD6A740

## Reviewer finding addressed

`test_postgres_settle_same_key_one_outstanding_reduction` still mocks `_find_settlement_je` and `create_journal_entry`. That proves FOR UPDATE sequencing with a mock create counter, but not that real JE persistence yields exactly one PostgreSQL row.

## New test

`test_postgres_persisted_settlement_je_exactly_one` in `backend/tests/test_ap_slice1_pg_concurrency.py`:

1. Two independent SQLAlchemy sessions / threads.
2. Real `settle_ap_invoice()`.
3. Real `create_journal_entry` and `_find_settlement_je` (asserted not mocked).
4. Same invoice + same idempotency key concurrent settle.
5. Direct PostgreSQL asserts:
   - Exactly one posted `AP_SETTLEMENT` JE for `{invoice_id}|{key}`.
   - Source + invoice reference correct; Dr 3001 = 1000.
   - Supporting PI outstanding reduced once to 0.
   - Exactly one of two responses is `duplicate=True`; both share one `journal_entry_id`.
6. Temporary rows cleaned up after asserts.
7. Only external stubs: `fetch_supabase_invoice`, `fetch_company_workspace_id`. Recognition JE is a real posted `AP_INVOICE` row (gate not mocked).

## Environment
- PostgreSQL **16.16** (Docker image `postgres:16-alpine`)
- Container `ap-slice1-pg` bound to `127.0.0.1:55432`
- Driver: `postgresql+psycopg2`
- Isolation: READ COMMITTED
- Host OS: Windows 10; Docker Desktop Linux engine

## Exact commands
```
docker start ap-slice1-pg
$env:AP_SLICE1_PG_URL = "postgresql+psycopg2://apslice1:apslice1@127.0.0.1:55432/apslice1"
python -m pytest tests/test_ap_slice1_pg_concurrency.py -v --tb=short
python -m pytest tests/test_ap_slice1_settlement.py tests/test_ap_slice1_pg_concurrency.py -v --tb=short -rs
```

## Results
- PostgreSQL concurrency file: ======================= 3 passed, 19 warnings in 2.43s =======================
- Full AP Slice 1 suite: ======================= 43 passed, 36 warnings in 3.98s =======================
- Failed / skipped: 0 / 0

## Code changes for this validation
- `backend/tests/test_ap_slice1_pg_concurrency.py` only (ephemeral schema + new persisted-JE test).
- No production settlement or payment-run implementation changes in this step.

## Governance
No commit, push, merge, deploy, production migration, or production data mutation.
