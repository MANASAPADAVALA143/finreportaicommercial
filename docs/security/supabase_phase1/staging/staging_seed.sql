-- ============================================================================
-- STAGING ONLY. SYNTHETIC DATA ONLY. NOT FOR PRODUCTION.
-- staging_seed.sql  -  minimum synthetic tenant data for the Phase 1 / 1b tests
--
-- Status: DRAFT FOR REVIEW. Not executed anywhere. No production authorisation.
--
-- WHAT IT CREATES (all names start with "STAGING "):
--   * company slug 'my-company'  - get_effective_company_id() falls back to this
--     slug for anonymous callers and for users with no membership. It must exist
--     or the fallback path under test cannot resolve.
--   * company slug 'stg-tenant-b' - a second tenant, to prove isolation.
--   * optional membership: test account A as finance_manager of stg-tenant-b.
--     Test account B is deliberately given NO membership (tests the fallback).
--
-- WHAT IT NEVER DOES: copy production rows, delete anything, touch policies,
-- grants or schema. Emails and other personal data are never written.
--
-- BEFORE RUNNING
--   0. STAGING MARKER (M0-M3). This script never creates the marker. Provision it
--      yourself, in the STAGING project only, after the schema restore:
--        CREATE SCHEMA IF NOT EXISTS staging_guard;
--        CREATE TABLE staging_guard.environment_marker (
--          id int PRIMARY KEY CHECK (id = 1),
--          environment text NOT NULL,
--          token text NOT NULL);
--        INSERT INTO staging_guard.environment_marker VALUES (1, 'staging', '<random token, 32+ chars>');
--        REVOKE ALL ON staging_guard.environment_marker FROM PUBLIC, anon, authenticated, service_role;
--        REVOKE ALL ON SCHEMA staging_guard FROM PUBLIC, anon, authenticated, service_role;
--      Generate the token outside the repo and keep it in your password manager.
--      Do NOT add staging_guard to the API's exposed schemas. Never create it in production.
--      Paste the same token into v_marker_token below. Do not commit an edited copy.
--   1. Run it ONLY in the staging project's SQL Editor. Check the project name
--      in the dashboard header and the ref in the URL: it must NOT be
--      ftlycgfgbboxapxhlpad (production).
--   2. Create the two staging test accounts first (see staging_checklist.md,
--      section 2), then paste their auth.users ids below. Take the ids from the
--      Authentication > Users page of the STAGING project.
--   3. Change v_confirm to the exact confirmation text below.
--
-- GUARDS (any one failing aborts before anything is written):
--   M0  v_marker_token is unset or still the placeholder.
--   M1  staging_guard.environment_marker does not exist (not provisioned, or production).
--   M2  the marker exists but cannot be read.
--   M3  the marker row is missing, its environment is not 'staging', or its token differs.
--   G1  v_confirm was edited by a human.
--   G2  public.companies, public.company_members exist and auth.users is readable.
--   G3  every existing company name starts with 'STAGING '. Production has real
--       companies, so this fails there.
--   G4  auth.users has at most v_max_users rows (staging test accounts only).
--   G5  supplied test-account ids exist in auth.users.
-- ============================================================================

BEGIN;
SET LOCAL lock_timeout = '5s';

DO $seed$
DECLARE
  -- ---- EDIT THESE LINES (marker token, confirmation, test accounts) ---------
  v_marker_token   text := 'SET_FROM_PROVISIONING_RECORD'; -- the token provisioned in staging_guard.environment_marker
  v_confirm        text := 'NOT_CONFIRMED';   -- must become: THIS_IS_STAGING_NOT_PRODUCTION
  v_member_user    uuid := NULL;              -- test account A (gets a membership in stg-tenant-b)
  v_nomember_user  uuid := NULL;              -- test account B (NO membership; only checked to exist)
  -- -----------------------------------------------------------------------------
  v_max_users      int  := 10;
  v_real_companies bigint;
  v_user_count     bigint;
  v_my_company     uuid;
  v_tenant_b       uuid;
  v_marker_env     text;
  v_marker_read    text;
BEGIN
  -- M0-M3: staging marker. Provisioned independently in staging; this script never creates it.
  IF v_marker_token IS NULL OR length(v_marker_token) < 32
     OR v_marker_token = 'SET_FROM_PROVISIONING_RECORD' THEN
    RAISE EXCEPTION 'ABORT M0: v_marker_token is not set to the token from the staging provisioning record. Nothing was changed.';
  END IF;
  IF to_regclass('staging_guard.environment_marker') IS NULL THEN
    RAISE EXCEPTION 'ABORT M1: staging marker not found. Provision it in the STAGING project only. Nothing was changed.';
  END IF;
  BEGIN
    SELECT m.environment, m.token INTO v_marker_env, v_marker_read
      FROM staging_guard.environment_marker m WHERE m.id = 1;
  EXCEPTION WHEN OTHERS THEN
    RAISE EXCEPTION 'ABORT M2: staging marker could not be read (%). Nothing was changed.', SQLERRM;
  END;
  IF v_marker_env IS DISTINCT FROM 'staging' OR v_marker_read IS DISTINCT FROM v_marker_token THEN
    RAISE EXCEPTION 'ABORT M3: staging marker is missing, not "staging", or does not match v_marker_token. Nothing was changed.';
  END IF;

  -- G1
  IF v_confirm IS DISTINCT FROM 'THIS_IS_STAGING_NOT_PRODUCTION' THEN
    RAISE EXCEPTION 'ABORT G1: edit v_confirm to THIS_IS_STAGING_NOT_PRODUCTION only after checking this is the staging project. Nothing was changed.';
  END IF;

  -- G2
  IF to_regclass('public.companies') IS NULL OR to_regclass('public.company_members') IS NULL THEN
    RAISE EXCEPTION 'ABORT G2: public.companies or public.company_members is missing - restore the schema first. Nothing was changed.';
  END IF;
  IF to_regclass('auth.users') IS NULL THEN
    RAISE EXCEPTION 'ABORT G2: auth.users not found. Nothing was changed.';
  END IF;

  -- G3
  SELECT count(*) INTO v_real_companies
  FROM public.companies WHERE name NOT LIKE 'STAGING %';
  IF v_real_companies > 0 THEN
    RAISE EXCEPTION 'ABORT G3: % company row(s) whose name does not start with "STAGING ". This does not look like a synthetic-only database. Nothing was changed.', v_real_companies;
  END IF;

  -- G4
  SELECT count(*) INTO v_user_count FROM auth.users;
  IF v_user_count > v_max_users THEN
    RAISE EXCEPTION 'ABORT G4: auth.users has % rows (limit %). Staging should only hold test accounts. Nothing was changed.', v_user_count, v_max_users;
  END IF;

  -- G5
  IF v_member_user IS NOT NULL AND NOT EXISTS (SELECT 1 FROM auth.users WHERE id = v_member_user) THEN
    RAISE EXCEPTION 'ABORT G5: v_member_user is not in auth.users. Nothing was changed.';
  END IF;
  IF v_nomember_user IS NOT NULL AND NOT EXISTS (SELECT 1 FROM auth.users WHERE id = v_nomember_user) THEN
    RAISE EXCEPTION 'ABORT G5: v_nomember_user is not in auth.users. Nothing was changed.';
  END IF;
  IF v_member_user IS NOT NULL AND v_member_user = v_nomember_user THEN
    RAISE EXCEPTION 'ABORT G5: account A and account B must be different users. Nothing was changed.';
  END IF;

  -- ---- seed (idempotent) --------------------------------------------------------
  INSERT INTO public.companies (name, slug)
  VALUES ('STAGING My Company (synthetic)', 'my-company')
  ON CONFLICT (slug) DO NOTHING;

  INSERT INTO public.companies (name, slug)
  VALUES ('STAGING Tenant B (synthetic)', 'stg-tenant-b')
  ON CONFLICT (slug) DO NOTHING;

  SELECT id INTO v_my_company FROM public.companies WHERE slug = 'my-company';
  SELECT id INTO v_tenant_b   FROM public.companies WHERE slug = 'stg-tenant-b';

  IF v_member_user IS NOT NULL THEN
    INSERT INTO public.company_members (company_id, user_id, role, name, is_active, joined_at)
    VALUES (v_tenant_b, v_member_user, 'finance_manager', 'STAGING Member A', true, now())
    ON CONFLICT (company_id, user_id) DO NOTHING;
  END IF;

  -- post-conditions
  IF (SELECT count(*) FROM public.companies WHERE slug = 'my-company') <> 1 THEN
    RAISE EXCEPTION 'POST: my-company row missing after seed. Rolling back.';
  END IF;
  IF v_nomember_user IS NOT NULL AND EXISTS (
       SELECT 1 FROM public.company_members WHERE user_id = v_nomember_user) THEN
    RAISE EXCEPTION 'POST: account B already has a membership. It must have none for the fallback test. Fix it in staging first. Rolling back.';
  END IF;

  RAISE NOTICE 'Seed OK. my-company=%, stg-tenant-b=%', v_my_company, v_tenant_b;
END
$seed$;

COMMIT;

-- Result of the seed (read-only):
SELECT slug, name, id FROM public.companies ORDER BY slug;
