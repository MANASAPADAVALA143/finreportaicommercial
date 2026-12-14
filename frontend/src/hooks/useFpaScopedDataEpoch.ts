/**
 * M02.1 in-memory FP&A lifecycle helper.
 * - Authoritative identity: useFpaScope()
 * - Clear previous-company state immediately on scope change
 * - Ignore async completions whose scope is no longer current
 */

import { useCallback, useEffect, useRef } from 'react';
import { useFpaScope, type FpaScopeContextValue } from '../context/FpaScopeContext';
import { fpaScopeKey, getActiveFpaScope } from '../utils/fpaScopedStorage';

export { fpaScopeKey };

export function useFpaScopeKey(): string | null {
  const { scope } = useFpaScope();
  return fpaScopeKey(scope);
}

export type FpaScopedEpochHandlers = {
  /** Clear company-specific financial React state immediately (no async). */
  clear: () => void;
  /**
   * Load data for the given scope key.
   * Must call isCurrent(scopeKey) before every setState after awaits.
   */
  reload: (scopeKey: string, isCurrent: (key: string) => boolean) => void | Promise<void>;
};

/**
 * On validated scope change:
 * 1. clear() immediately (no stale flash)
 * 2. reload(newKey) with isCurrent guard for async races
 * On scope null (logout / denied): clear() only
 *
 * Reloads wait until the module-level active scope registry matches the React scope
 * (FpaScopeProvider syncs the registry in useLayoutEffect before child passive effects).
 */
export function useFpaScopedDataEpoch(handlers: FpaScopedEpochHandlers): {
  scopeKey: string | null;
  scope: FpaScopeContextValue['scope'];
  ready: boolean;
  isCurrent: (key: string | null) => boolean;
} {
  const { scope, ready } = useFpaScope();
  const scopeKey = fpaScopeKey(scope);
  const handlersRef = useRef(handlers);
  handlersRef.current = handlers;
  const activeKeyRef = useRef<string | null>(scopeKey);
  activeKeyRef.current = scopeKey;

  const isCurrent = useCallback((key: string | null) => {
    return key != null && activeKeyRef.current != null && key === activeKeyRef.current;
  }, []);

  useEffect(() => {
    const { clear, reload } = handlersRef.current;
    // Clear previous company's financial state immediately (no stale flash).
    clear();
    if (!ready) return;
    if (!scopeKey) return;
    // Fail closed if registry has not yet caught up to the validated React scope.
    if (fpaScopeKey(getActiveFpaScope()) !== scopeKey) return;
    void reload(scopeKey, (key) => key === activeKeyRef.current);
  }, [scopeKey, ready]);

  return { scopeKey, scope, ready, isCurrent };
}
