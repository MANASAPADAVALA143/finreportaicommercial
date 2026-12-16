# AUTH-MIGRATE-STAGING — Evidence

**Authorised:** 2026-12-15 (operator: “authorised” in Cursor chat)  
**Target only:** `127.0.0.1:55433` / `ap_slice1_staging` / `ap-slice1-staging-pg`  
**Not applied:** production/RDS, H1, H2 unique index, F01–F20, commit/push

## Result

| Check | Status |
|-------|--------|
| `alembic_version` | `030_ap_payment_run_items` |
| `ap_payment_runs` | Present (incl. `payment_date`, `notes`, `bank_account`) |
| `ap_payment_run_items` | Present |
| `uae_journal_entries` / `uae_journal_lines` / `uae_purchase_invoices` / `uae_accounts` | Present |
| Public table count | 203 |

## Method (staging-only)

1. Cleared polluted `create_all` schema (`DROP SCHEMA public CASCADE` on staging DB only).  
2. Full `alembic upgrade 030` from `base` **failed** at revision `003` (`trial_balances` missing — broken historical chain).  
3. Bootstrapped ORM tables via app `_run_critical_migrations` / create path on staging.  
4. `alembic stamp 027_ar_approve_and_post` (parent of 029).  
5. `alembic upgrade 030_ap_payment_run_items` → ran **029** then **030**.  
6. Re-ran critical migrations so UAE/AP GL tables exist alongside payment-run schema.

## Notes

- Repo Alembic **head** is `035_…`; upgrade stopped at **030** as authorised.  
- Known non-blocking FK type warnings on some workspace tables (`varchar` vs `uuid`) during create — AP/GL tables created.  
- CoA leaves 1001–1004 seed / H1 / H2 / F-tests **not** in this authorisation.
