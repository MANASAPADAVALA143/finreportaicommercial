import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { useAuth } from './AuthContext';
import { useWorkspace } from './WorkspaceContext';
import { listCompanies, type CompanyProfile } from '../services/companySetup.service';

const STORAGE_KEY = 'active_company_id';

export interface CompanyContextValue {
  activeCompanyId: string | null;
  activeCompany: CompanyProfile | null;
  companiesList: CompanyProfile[];
  loading: boolean;
  setActiveCompany: (id: string) => void;
  loadCompanies: () => Promise<void>;
}

const CompanyContext = createContext<CompanyContextValue | null>(null);

export function CompanyProvider({ children }: { children: React.ReactNode }) {
  const { accessToken, isAuthenticated, user } = useAuth();
  const { activeWorkspace } = useWorkspace();
  const [companiesList, setCompaniesList] = useState<CompanyProfile[]>([]);
  const [activeCompanyId, setActiveCompanyId] = useState<string | null>(
    () => localStorage.getItem(STORAGE_KEY),
  );
  const [loading, setLoading] = useState(false);

  const loadCompanies = useCallback(async () => {
    if (!isAuthenticated || !activeWorkspace?.id) {
      setCompaniesList([]);
      return;
    }
    setLoading(true);
    try {
      const res = await listCompanies(accessToken);
      let companies = res.companies || [];
      // New /register accounts get auth.company_id + workspace, but may have no
      // company-setup profile yet. Include the authenticated company so FP&A scope
      // can activate fail-closed against that membership (needed for M02.1 E2E).
      // Only as a fallback: a workspace that has its own company must use it. The auth company
      // does not belong to other workspaces, so the API refuses it ("No access to this company").
      if (user?.company_id && companies.length === 0) {
        const authCompany: CompanyProfile = {
          id: user.company_id,
          workspace_id: activeWorkspace.id,
          company_name: user.company_name || 'Authenticated company',
          base_currency: activeWorkspace.currency || 'AED',
          reporting_standard: 'IFRS',
          financial_year_start: 1,
          status: 'active',
          setup_step: 0,
        };
        companies = [authCompany, ...companies];
      }
      setCompaniesList(companies);
      const stored = localStorage.getItem(STORAGE_KEY);
      const valid = companies.find(c => c.id === stored);
      if (valid) {
        setActiveCompanyId(valid.id);
        if (valid.company_name) localStorage.setItem('active_company_name', valid.company_name);
      } else if (user?.company_id && companies.some((c) => c.id === user.company_id)) {
        setActiveCompanyId(user.company_id);
        localStorage.setItem(STORAGE_KEY, user.company_id);
        if (user.company_name) localStorage.setItem('active_company_name', user.company_name);
      } else if (companies.length === 1) {
        setActiveCompanyId(companies[0].id);
        localStorage.setItem(STORAGE_KEY, companies[0].id);
        if (companies[0].company_name) {
          localStorage.setItem('active_company_name', companies[0].company_name);
        }
      } else if (stored && !valid) {
        localStorage.removeItem(STORAGE_KEY);
        localStorage.removeItem('active_company_name');
        setActiveCompanyId(null);
      }
    } catch {
      // Still expose auth company on API failure so scoped FP&A can proceed offline.
      if (user?.company_id && activeWorkspace?.id) {
        const fallback: CompanyProfile[] = [
          {
            id: user.company_id,
            workspace_id: activeWorkspace.id,
            company_name: user.company_name || 'Authenticated company',
            base_currency: activeWorkspace.currency || 'AED',
            reporting_standard: 'IFRS',
            financial_year_start: 1,
            status: 'active',
            setup_step: 0,
          },
        ];
        setCompaniesList(fallback);
        setActiveCompanyId(user.company_id);
        localStorage.setItem(STORAGE_KEY, user.company_id);
      } else {
        setCompaniesList([]);
      }
    } finally {
      setLoading(false);
    }
  }, [accessToken, isAuthenticated, activeWorkspace?.id, user?.company_id, user?.company_name]);

  useEffect(() => {
    void loadCompanies();
  }, [loadCompanies]);

  const setActiveCompany = useCallback((id: string) => {
    setActiveCompanyId(id);
    localStorage.setItem(STORAGE_KEY, id);
    localStorage.setItem('gulftax_company_id', id);
    const named = companiesList.find(c => c.id === id);
    if (named?.company_name) {
      localStorage.setItem('active_company_name', named.company_name);
    } else {
      localStorage.removeItem('active_company_name');
    }
    // Align Supabase JWT so get_effective_company_id() matches PO/GRN inserts.
    // Shared with workspaceCompanySync's own sync so the two never race each
    // other's refreshSession() call (Supabase's refresh-token rotation treats
    // the loser's token as reused and can invalidate the whole session).
    void (async () => {
      try {
        const { syncActiveCompanyIdToJwt } = await import('../lib/supabase');
        await syncActiveCompanyIdToJwt(id);
      } catch (e) {
        console.warn('[CompanyContext] could not sync active_company_id to JWT:', e);
      }
    })();
  }, [companiesList]);

  const activeCompany = useMemo(
    () => companiesList.find(c => c.id === activeCompanyId) ?? null,
    [companiesList, activeCompanyId],
  );

  const value = useMemo(
    () => ({
      activeCompanyId,
      activeCompany,
      companiesList,
      loading,
      setActiveCompany,
      loadCompanies,
    }),
    [activeCompanyId, activeCompany, companiesList, loading, setActiveCompany, loadCompanies],
  );

  return <CompanyContext.Provider value={value}>{children}</CompanyContext.Provider>;
}

export function useCompany(): CompanyContextValue {
  const ctx = useContext(CompanyContext);
  if (!ctx) throw new Error('useCompany must be used within CompanyProvider');
  return ctx;
}

export function getActiveCompanyId(): string | null {
  return localStorage.getItem(STORAGE_KEY);
}
