# AP Slice 1 — Existing Supabase Exception — APPROVED

**Recorded:** 2026-12-15  
**Programme:** M1 AP Operational Acceptance  
**Git:** `a0a320a` (unchanged)

## Decision
**APPROVED** — Existing Supabase project `ftly…lpad` may be used temporarily for AP Slice 1 staging validation, subject to isolation and data safeguards.

**Attestation:** Operator confirmation in Cursor chat (“yes approved”), 2026-12-15.

**Scope of approval**
- Use existing Supabase for ops/demo invoices during M1 staging validation.
- Accounting DB remains dedicated staging PostgreSQL (`ap-slice1-staging-pg`).
- Does **not** authorise production deploy, AR/WC/CFO work, or migrations by itself.

## Safeguards (still in force)
1. Dedicated `STAGING-APS1-` / demo test companies and invoices.
2. Backup demo data before write tests.
3. Never point `DATABASE_URL` at production RDS.
4. Service-role keys server-side only; never paste into chat.
5. Identifiable settlement references; document JE IDs.
6. Production deployment remains **NO-GO**.

## Still required before AUTH-MIGRATE-STAGING / F-tests
| Check | Status at record time |
|-------|------------------------|
| Staging Postgres 16.16 up | Ready (`127.0.0.1:55433`) |
| `backend/.env.staging` filled | **DONE** (2026-12-15; keys present, values not recorded) |
| `frontend/.env.staging.local` filled | **DONE** (2026-12-15; keys present, values not recorded) |
| Migrations 029/030 | **DONE** — `alembic_version=030_ap_payment_run_items` (staging only; see AUTH-MIGRATE evidence) |
| H1 / H2 / F01–F20 | Held |

## Next
1. Operator fills gitignored staging env files from `.env.staging.example` templates.  
2. Request **AUTH-MIGRATE-STAGING** for 029/030 on staging Postgres only.  
3. Then H1 → H2 → recon UI → F01–F20 under separate authorisations.
