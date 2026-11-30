-- 068_security_lockdown.sql
-- Browser roles (anon / authenticated) only reach the tables the frontend queries directly,
-- and only through company-membership policies. Every other public table is server-only:
-- RLS on with no policies; the backend connects as the table owner / service role.
-- Safe to re-run.

BEGIN;

-- 1. Server-only tables: RLS on, no policies, browser grants revoked.
DO $$
DECLARE
  t text;
  browser_tables text[] := ARRAY[
    'ap_alerts','ap_audit_log','ap_intelligence','approval_rules','audit_log','audit_logs',
    'bank_guarantees','chart_of_accounts','companies','company_coa_mapping','company_config',
    'company_members','company_settings','default_coa_mapping','email_inbox_config',
    'email_intake_log','gl_accounts','gl_suggestions_log','goods_receipts','grn_line_items',
    'gstr2b_entries','invoice_anomalies','invoice_approvals','invoice_line_items','invoices',
    'match_results','payment_batches','payment_log','purchase_orders','training_uploads',
    'uae_chart_of_accounts','user_profiles','vendor_history','vendor_profiles','vendors'];
BEGIN
  FOR t IN SELECT tablename FROM pg_tables
           WHERE schemaname = 'public' AND NOT rowsecurity AND tablename <> ALL (browser_tables)
  LOOP
    EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('REVOKE ALL ON public.%I FROM anon, authenticated', t);
  END LOOP;
END $$;

-- 2. AP tables the frontend reads directly: same company-membership rule as invoices.
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['ap_alerts','approval_rules','bank_guarantees','gl_accounts',
                           'invoice_anomalies','vendor_history'] LOOP
    EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('DROP POLICY IF EXISTS %I ON public.%I', t || '_all', t);
    EXECUTE format('DROP POLICY IF EXISTS %I ON public.%I', t || '_member', t);
    EXECUTE format($p$CREATE POLICY %I ON public.%I FOR ALL TO public
      USING (public.is_super_admin() OR company_id = public.get_effective_company_id()
             OR company_id IN (SELECT public.user_visible_company_ids()))
      WITH CHECK (public.is_super_admin() OR company_id = public.get_effective_company_id()
             OR company_id IN (SELECT public.user_visible_company_ids()))$p$, t || '_member', t);
  END LOOP;
END $$;

-- invoice_approvals has no company_id: scoped through its invoice, like invoice_line_items.
DROP POLICY IF EXISTS invoice_approvals_all ON public.invoice_approvals;
DROP POLICY IF EXISTS invoice_approvals_member ON public.invoice_approvals;
CREATE POLICY invoice_approvals_member ON public.invoice_approvals FOR ALL TO public
  USING (EXISTS (SELECT 1 FROM public.invoices i WHERE i.id = invoice_approvals.invoice_id
    AND (public.is_super_admin() OR i.company_id = public.get_effective_company_id()
         OR i.company_id IN (SELECT public.user_visible_company_ids()))))
  WITH CHECK (EXISTS (SELECT 1 FROM public.invoices i WHERE i.id = invoice_approvals.invoice_id
    AND (public.is_super_admin() OR i.company_id = public.get_effective_company_id()
         OR i.company_id IN (SELECT public.user_visible_company_ids()))));

-- 3. app_settings holds the shared ERP tokens: server only.
DROP POLICY IF EXISTS app_settings_select ON public.app_settings;
DROP POLICY IF EXISTS app_settings_insert ON public.app_settings;
DROP POLICY IF EXISTS app_settings_update ON public.app_settings;
REVOKE ALL ON public.app_settings FROM anon, authenticated;

-- 4. companies: members read through companies_select; no public read.
--    companies_insert stays because onboarding creates the company from the browser.
DROP POLICY IF EXISTS companies_workspace_linked_select ON public.companies;

-- 5. default_coa_mapping and industry_config stay publicly readable (reference data).

COMMIT;
