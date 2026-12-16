# AP Slice 1 — Staging Infrastructure Gap Closure

**Date:** 2026-12-15  
**Authorisation:** Planning/configuration requirements only  
**Git:** Frozen at `a0a320a` — no commit/push  
**Not authorised:** migrations, H1/H2, F01–F20, production access  

---

## 1. Dual-system model (critical)

AP Slice 1 settlement spans **two** systems. Configuring only local PostgreSQL is incomplete.

```
┌─────────────────────────────┐     ┌──────────────────────────────┐
│  Staging Postgres (GL/AP)   │     │  Staging Supabase (ops)      │
│  Docker ap-slice1-staging-pg│     │  Dedicated staging project   │
│  127.0.0.1:55433            │     │  invoices, companies, auth   │
│                             │     │                              │
│  • uae_journal_entries      │     │  • invoice Paid / partial    │
│  • uae_journal_lines        │◄───►│  • workspace / company tenancy│
│  • uae_purchase_invoices    │ API │  • payment_log (optional)    │
│  • ap_payment_runs / items  │     │  • JWT / RLS for UI          │
└─────────────────────────────┘     └──────────────────────────────┘
                 ▲                                ▲
                 │         Staging Backend         │
                 │   DATABASE_URL ───────────────┘ │
                 │   SUPABASE_* ───────────────────┘
                 │         Staging Frontend
                 │   VITE_API_URL → staging API
                 └── VITE_SUPABASE_* → same staging project
```

| Concern | Lives in | Used by |
|---------|----------|---------|
| Settlement JE, outstanding, FOR UPDATE | **Postgres** | `settle_ap_invoice`, payment-run execute |
| Invoice fetch, company workspace, Mark Paid / sync | **Supabase** | Settlement tenancy + ops Paid status |
| User login / workspace headers | **Supabase Auth + API** | Frontend + `validate_workspace` |

**Staging rule:** Both sides must be staging. Never pair staging Postgres with production Supabase (or the reverse).

---

## 2. Dedicated staging Supabase project requirement

### Create
1. New Supabase project named e.g. `finreport-ap-slice1-staging-YYYYMMDD`.
2. Record **project ref** (subdomain of `*.supabase.co`).
3. Enable Auth consistent with app needs (email or existing staging test users A/B).
4. Ensure tables used by AP Slice 1 exist in staging (at minimum: `invoices`, `companies` with `workspace_id` as used by settlement/payment-run). Schema restore method is a **separate** authorisation if it involves dumps.

### Non-production verification (do this before filling env files)

| Check | Pass if |
|-------|---------|
| Project name contains `staging` | Yes |
| Project ref ≠ production | Staging checklist already flags production ref `ftlycgfgbboxapxhlpad` — **must not** be used for AP Slice 1 staging |
| Dashboard URL / ref written in evidence as **masked** (e.g. first 4 + last 4) | No full keys in reports |
| Service role key issued from **this** project only | Not copied from production vault |
| Anon key from **this** project | Same |
| No production customer data seeded | Synthetic `STAGING-APS1-*` rows only |

### Note on repo example
`frontend/.env.example` currently shows a Supabase URL class that staging security docs treat as **production**. Staging templates below use placeholders only — **do not copy production refs into staging env**.

---

## 3. Backend staging environment template

File created (placeholders only): `backend/.env.staging.example`

Required variables:

| Variable | Purpose | Staging constraint |
|----------|---------|-------------------|
| `DATABASE_URL` | SQLAlchemy / JE / PI / payment runs | Must target `ap-slice1-staging-pg` (`127.0.0.1:55433`) or another **explicit** staging Postgres — never prod RDS |
| `SUPABASE_URL` | Ops invoice/company API | Staging project URL only |
| `SUPABASE_SERVICE_ROLE_KEY` | Backend writes bypassing RLS | Staging service role only |
| `SECRET_KEY` | JWT / app crypto | Long random; **not** `dev-local-secret-key-…` |
| `ENVIRONMENT` | Marker | Set to `staging` |

Load pattern (ops choice, not implemented here):
- Copy to `backend/.env.staging` (gitignored) and start API with that file, **or**
- Export vars in a staging shell profile before `uvicorn`.

---

## 4. Frontend staging configuration template

File created (placeholders only): `frontend/.env.staging.example`

| Variable | Purpose | Staging constraint |
|----------|---------|-------------------|
| `VITE_API_URL` | Settle / payment-run API | Staging backend (`http://127.0.0.1:8000` or dedicated staging host). **Not** an unproven shared Render prod URL unless that host is certified staging-only. |
| `VITE_SUPABASE_URL` | Browser Supabase client | **Same** staging project as backend |
| `VITE_SUPABASE_ANON_KEY` | Browser auth | Staging anon key only |

---

## 5. Explicit staging-vs-production guardrails

Before any functional test:

1. Print **classifications only** (host class / set / length) — never dump secrets.  
2. Confirm:
   - `DATABASE_URL` host is `127.0.0.1` / `localhost` / known staging host.  
   - `SUPABASE_URL` project ref ≠ production ref.  
   - `VITE_API_URL` is loopback or staging hostname.  
   - `SECRET_KEY` ≠ repo default prefix `dev-local`.  
3. Prefer a startup banner or env assert (future code — **not authorised now**) that refuses boot if `ENVIRONMENT=staging` but URL contains production markers.

---

## 6. How local Postgres + Supabase staging work together (runtime)

### Happy path (Mark Paid)
1. UI authenticates to **staging Supabase**.  
2. UI calls staging API `POST /api/uae/ap/settle-invoice` with workspace headers.  
3. API loads invoice + `companies.workspace_id` from **staging Supabase**.  
4. API locks PI / posts `AP_SETTLEMENT` JE in **staging Postgres**.  
5. UI (today) or future H1 path updates Paid on **staging Supabase**.

### Payment run
1. Run rows live in **staging Postgres**.  
2. Execute settles in **staging Postgres**.  
3. `_mark_invoice_payment_status` updates **staging Supabase** (company+workspace).  
4. Sync failures → `executed_sync_pending` (runbook AUTH-H3).

### Control recon
- GL 3001 / outstanding from **Postgres**.  
- Ops-paid scan from **Supabase**.  
Both must be the staging pair or recon is meaningless.

### Data labelling
- Workspaces / companies / invoices: prefix `STAGING-APS1-`.  
- Idempotency keys: `stg-aps1-…`.

---

## 7. Staging infrastructure readiness checklist

Complete **before** requesting AUTH-MIGRATE-STAGING (029/030) or AUTH-STAGING-TEST.

### A. Supabase staging project
- [ ] Project created with staging name  
- [ ] Project ref recorded (masked) and ≠ production  
- [ ] Staging anon + service role keys issued (stored in secret manager / local gitignored file only)  
- [ ] Synthetic auth users available  
- [ ] Required ops tables present or restore plan approved separately  

### B. Local staging Postgres
- [x] Container `ap-slice1-staging-pg` exists (from prior AUTH-STAGING-ENV)  
- [x] PostgreSQL 16.16 on `127.0.0.1:55433`  
- [ ] `DATABASE_URL` in staging backend env points here  
- [ ] Schema empty acknowledged — migrations **await separate authorisation**  

### C. Backend staging env
- [ ] `backend/.env.staging` (or equivalent) filled from `.env.staging.example`  
- [ ] `SECRET_KEY` non-default  
- [ ] `SUPABASE_*` staging only  
- [ ] API boots and fails closed if Supabase unset (expected until filled)  

### D. Frontend staging env
- [ ] `.env.staging.local` (or equivalent) filled from `.env.staging.example`  
- [ ] `VITE_API_URL` → staging API  
- [ ] `VITE_SUPABASE_*` → same staging project as backend  

### E. Cross-checks (no secrets in evidence)
- [ ] Classification report: all hosts classed staging/loopback  
- [ ] Pairing test: staging API `get_supabase()` hits staging project only  
- [ ] Pairing test: staging API DB session hits `ap_slice1_staging` only  

### F. Still blocked (do not tick until later gates)
- [ ] Alembic 029/030 on staging DB — **needs AUTH-MIGRATE-STAGING**  
- [ ] CoA 1001–1004 + duplicate JE scan — after schema  
- [ ] F01–F20 — **needs AUTH-STAGING-TEST**  
- [ ] H1 / H2 implementation — **not authorised**  

---

## 8. Recommended next human/ops actions

1. Create the Supabase staging project; store keys privately.  
2. Fill `backend/.env.staging` and `frontend/.env.staging.local` from the example templates (**do not commit**).  
3. Return a **masked** confirmation (project name, ref first/last 4, host classes) for independent review.  
4. Then request **AUTH-MIGRATE-STAGING** for 029/030 on `ap_slice1_staging` only.  
5. Only after schema + E2–E6 re-pass → consider AUTH-STAGING-TEST / H1 / H2.

---

## 9. Governance

| Item | Status |
|------|--------|
| AP Slice 1 code | Frozen `a0a320a` |
| This phase | Templates + requirements only |
| Secrets in reports | None |
| Migrations 029/030 | **Not authorised** |
| H1 / H2 | **Not authorised** |
| F01–F20 | **Not authorised** |
| Production | **NO-GO** |
| AR / WC / A1 | Frozen |

---

## Stop

Environment configuration **requirements and templates** delivered.  
Await staging Supabase project + filled (gitignored) env files before any migration authorisation.
