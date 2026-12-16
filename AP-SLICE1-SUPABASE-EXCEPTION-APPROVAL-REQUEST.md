# Formal approval request — AP Slice 1 existing-Supabase staging exception

**Status:** Ready for the operator to send to the independent reviewer  
**Cursor cannot send this email or invent reviewer approval**

---

Dear Reviewer,

**Subject:** Priority approval request — AP Slice 1 staging environment

We request your written approval for a temporary exception to use our existing Supabase project (ftly…lpad) for AP Slice 1 staging validation.

**Business justification**

- The existing project currently contains demo/test data only.
- There are no real customer records or live customer transactions.
- Creating a separate Supabase project would add infrastructure overhead at this stage.

**Proposed isolation**

- Accounting database: dedicated staging PostgreSQL 16.16 (ap-slice1-staging-pg).
- Operational data: existing Supabase project (ftly…lpad).
- Backend and frontend: staging-only configuration.
- Test records: identifiable STAGING-APS1- records.
- Production PostgreSQL and production transactions: excluded.

**Safeguards**

1. Back up existing demo data before testing.
2. Keep service-role credentials server-side.
3. Use identifiable test invoices and settlement references.
4. Document settlement journal IDs and reconciliation results.
5. Keep production deployment disabled.
6. No AR, Working Capital or A1 implementation.

**Approval requested**

Please explicitly confirm:

> APPROVED — The existing Supabase project ftly…lpad may be used temporarily for AP Slice 1 staging validation, subject to the stated isolation and data safeguards.

Alternatively, please reject the exception and require a separate staging Supabase project.

No staging migrations, Supabase writes, or functional testing will begin before your written decision.

Regards,  
Gnanova Pro

---

## After written approval is received

1. Record reviewer approval in evidence  
2. Verify staging environment configuration  
3. Request AUTH-MIGRATE-STAGING for 029/030  
4. Verify schema, accounts and duplicate JE scan  
5. Request separate authorisation for H1 and H2  
6. Request AUTH-STAGING-TEST for F01–F20  

**Current:** Git frozen at `a0a320a`. Production NO-GO. No migrations or implementation authorised.
