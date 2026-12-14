import React, { createContext, useContext, useLayoutEffect, useMemo } from 'react';
import { useAuth } from './AuthContext';
import { useCompany } from './CompanyContext';
import { useWorkspace } from './WorkspaceContext';
import {
  setActiveFpaScope,
  validateFpaScopeIdentity,
  type FpaScopeIdentity,
} from '../utils/fpaScopedStorage';

export type FpaScopeContextValue = {
  scope: FpaScopeIdentity | null;
  ready: boolean;
  deniedReason: string | null;
};

const FpaScopeContext = createContext<FpaScopeContextValue>({
  scope: null,
  ready: false,
  deniedReason: 'Scope provider not mounted',
});

/**
 * Publishes a fail-closed FP&A storage scope only when:
 * - AuthUser.id is present
 * - Active workspace is in the authenticated workspace list
 * - Active company is in the authenticated company list (listCompanies)
 *
 * Active storage scope is synced in useLayoutEffect (commit phase, before paint
 * and before child passive useEffects). Never mutate the registry during render.
 */
export function FpaScopeProvider({ children }: { children: React.ReactNode }) {
  const { user, isAuthenticated } = useAuth();
  const { activeWorkspace, workspaces, loading: workspaceLoading } = useWorkspace();
  const { activeCompanyId, companiesList, loading: companyLoading } = useCompany();

  const value = useMemo<FpaScopeContextValue>(() => {
    if (!isAuthenticated || !user?.id) {
      return { scope: null, ready: !workspaceLoading && !companyLoading, deniedReason: 'Not authenticated' };
    }
    if (workspaceLoading || companyLoading) {
      return { scope: null, ready: false, deniedReason: 'Membership loading' };
    }
    const validation = validateFpaScopeIdentity({
      userId: user.id,
      workspaceId: activeWorkspace?.id,
      companyId: activeCompanyId,
      memberCompanyIds: companiesList.map((c) => c.id),
      memberWorkspaceIds: workspaces.map((w) => w.id),
    });
    if (!validation.ok || !validation.scope) {
      return {
        scope: null,
        ready: true,
        deniedReason: validation.reason || 'FP&A scope denied',
      };
    }
    return { scope: validation.scope, ready: true, deniedReason: null };
  }, [
    isAuthenticated,
    user?.id,
    activeWorkspace?.id,
    activeCompanyId,
    companiesList,
    workspaces,
    workspaceLoading,
    companyLoading,
  ]);

  // Commit-phase sync only: runs after commit, before paint, before child useEffects.
  useLayoutEffect(() => {
    if (!value.ready) {
      setActiveFpaScope(null);
    } else {
      setActiveFpaScope(value.scope);
    }
    return () => {
      setActiveFpaScope(null);
    };
  }, [value.scope, value.ready]);

  return <FpaScopeContext.Provider value={value}>{children}</FpaScopeContext.Provider>;
}

export function useFpaScope(): FpaScopeContextValue {
  return useContext(FpaScopeContext);
}
