# Request: AUTH-MIGRATE-STAGING — APPROVED & APPLIED

**Prerequisite:** Existing Supabase exception **APPROVED** (recorded).  
**Authorisation:** Operator “authorised” in Cursor chat, 2026-12-15.  
**Evidence:** `AP-SLICE1-AUTH-MIGRATE-STAGING-EVIDENCE.md`

## Ask (completed)
Apply Alembic migrations **029** and **030** (and staging bootstrap needed to reach them) **only** to:

- Host: `127.0.0.1:55433`
- Database: `ap_slice1_staging`
- Container: `ap-slice1-staging-pg`

## Explicitly out of scope (unchanged)
- Production / RDS  
- Unique index (H2)  
- H1 code  
- F01–F20  
- Commit / push  

## After migrate
- [x] `alembic_version` = `030_ap_payment_run_items`  
- [x] AP/GL tables exist  
- [ ] Re-run read-only duplicate JE scan (empty DB — N/A until JE traffic)  
- [ ] Verify CoA leaves 1001–1004 (seed needs separate auth)

**AUTH-MIGRATE-STAGING: APPROVED** — applied 2026-12-15.
