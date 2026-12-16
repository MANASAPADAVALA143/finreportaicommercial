# AP Slice 1 — Staging Config (Existing Supabase Exception)

**Date:** 2026-12-15  
**Git:** Frozen at `a0a320a` — no commit/push  
**Status:** Configuration prepared only — **no connection, no Supabase mutations, no migrations**

---

## Business decision (recorded)

| Component | Environment |
|-----------|-------------|
| PostgreSQL | Dedicated staging PostgreSQL 16.16 (`ap-slice1-staging-pg`, `127.0.0.1:55433`) |
| Supabase | **Existing** project ref `ftly…lpad` (demo/test data claimed; not a new project) |
| Backend | Staging config templates → `backend/.env.staging` (gitignored, operator-filled) |
| Frontend | Staging API URL + existing Supabase anon key |
| Production deploy | **NO-GO** |

**Independent-review note:** Prior guidance required a separate staging Supabase project. This document records a **business exception** to use the existing project. **Staging functional tests (F01–F20) remain blocked until the reviewer explicitly approves this exception.**

---

## Dual-system pairing (this arrangement)

```
Staging Postgres (GL)          Existing Supabase (ops/demo)
ap_slice1_staging              ftly…lpad
JE / outstanding / runs   ←→   invoices / companies / auth / Paid
         ▲                              ▲
         └──── Staging backend ─────────┘
                    ▲
              Staging frontend
         VITE_API_URL → :8000
         VITE_SUPABASE_* → same existing project
```

- **Never** point `DATABASE_URL` at production RDS.  
- **Never** paste service-role or anon keys into chat or evidence files.  
- Settlements create rows in **staging Postgres**; ops Paid updates hit **existing Supabase**.

---

## Templates prepared (no secrets)

| File | Purpose |
|------|---------|
| `backend/.env.staging.example` | DATABASE_URL → local staging PG; SUPABASE_URL → existing project; placeholder keys |
| `frontend/.env.staging.example` | VITE_API_URL → local staging API; VITE_SUPABASE_* → existing project placeholders |

Operator actions (outside Cursor, when ready):

1. Copy examples to **gitignored** `backend/.env.staging` and `frontend/.env.staging.local`.  
2. Fill service-role + anon keys from the existing project dashboard (not disclosed here).  
3. Set a new non-default `SECRET_KEY`.  
4. Confirm `DATABASE_URL` host is `127.0.0.1:55433` / `ap_slice1_staging` only.

**This phase did not open network calls to Supabase or Postgres application APIs beyond prior local container checks.**

---

## Mandatory safeguards (before any test, even after reviewer waiver)

1. **Dedicated test companies / invoices** — name prefix `STAGING-APS1-` (or `DEMO-APS1-`).  
2. **Backup demo data** — export/snapshot critical demo invoices/companies before settle/Paid experiments.  
3. **Postgres isolation** — only `ap-slice1-staging-pg`; never production Postgres.  
4. **No key exposure** — service-role stays server-side; never in frontend or chat.  
5. **Identifiable / reversible settlements** — idempotency keys `stg-aps1-…`; use reverse-settlement / recon after tests; document JE ids.  
6. **Reviewer exception approval** — required before F01–F20 or any settle that writes Paid to this Supabase project.

---

## Confirmation block (fill later; no secrets)

```
AP Slice 1 — Staging Environment Confirmation (Existing Supabase Exception)

- Supabase project: existing (ftly…lpad) — EXCEPTION, awaiting reviewer approval for tests
- Project reference: ftly...lpad (masked)
- Supabase URL: existing project configured in local gitignored env only
- Backend DATABASE_URL: local staging PostgreSQL 16.16 (127.0.0.1:55433 / ap_slice1_staging)
- Backend SUPABASE_URL: same existing project
- Service role key: configured locally, not disclosed
- Anon key: configured locally, not disclosed
- SECRET_KEY: non-default staging secret configured
- VITE_API_URL: staging API (http://127.0.0.1:8000 or confirmed staging host)
- Frontend Supabase URL: same existing project
- Production Postgres: not used
- Reviewer exception for Supabase: PENDING / APPROVED (circle one)
- Git: frozen at a0a320a
```

---

## Still not authorised

| Item | Status |
|------|--------|
| Connect/modify Supabase from Cursor | **Not done / not authorised this step** |
| Migrations 029/030 on staging PG | **Not authorised** |
| H1 / H2 implementation | **Held** |
| F01–F20 | **Held** (needs reviewer exception + later AUTH-STAGING-TEST) |
| Commit / push | **No** |
| Production deploy | **NO-GO** |

---

## Stop

Configuration templates and exception documentation are ready.  
Await: (1) local gitignored env fill by operator, (2) **reviewer approval of the existing-Supabase exception**, then consider AUTH-MIGRATE-STAGING.
