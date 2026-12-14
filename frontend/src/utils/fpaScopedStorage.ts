/**
 * Scoped FP&A browser storage (M02.1 D01/D02).
 * Key format: fpa:{workspaceId}:{companyId}:{userId}:{logicalKey}
 *
 * Fail closed: no valid authenticated scope → no financial read/write.
 * Never auto-attributes or deletes legacy unscoped records.
 */

import {
  FPA_LEGACY_FINANCIAL_KEYS,
  LEGACY_TO_LOGICAL,
  LOGICAL_TO_LEGACY,
  previousKey,
  type FpaLegacyFinancialKey,
  type FpaLogicalKey,
} from './fpaLegacyKeys';

export type FpaScopeIdentity = {
  workspaceId: string;
  companyId: string;
  userId: string;
};

export type FpaScopeValidation = {
  ok: boolean;
  reason?: string;
  scope?: FpaScopeIdentity;
};

export const FPA_SCOPE_CHANGED_EVENT = 'fpa-scope-changed';
export const FPA_SCOPE_CLEARED_EVENT = 'fpa-scope-cleared';

let activeScope: FpaScopeIdentity | null = null;

export function buildFpaScopedKey(scope: FpaScopeIdentity, logicalKey: string): string {
  return `fpa:${scope.workspaceId}:${scope.companyId}:${scope.userId}:${logicalKey}`;
}

/** Stable identity string used by React consumers and the storage registry. */
export function fpaScopeKey(scope: FpaScopeIdentity | null | undefined): string | null {
  if (!scope?.workspaceId || !scope?.companyId || !scope?.userId) return null;
  return `${scope.workspaceId}|${scope.companyId}|${scope.userId}`;
}

export function resolveLogicalKey(keyOrLogical: string): FpaLogicalKey | null {
  if (keyOrLogical in LEGACY_TO_LOGICAL) {
    return LEGACY_TO_LOGICAL[keyOrLogical as FpaLegacyFinancialKey];
  }
  if (Object.prototype.hasOwnProperty.call(LOGICAL_TO_LEGACY, keyOrLogical)) {
    return keyOrLogical as FpaLogicalKey;
  }
  return null;
}

/** Validate membership using trusted lists already loaded for the session. */
export function validateFpaScopeIdentity(input: {
  userId: string | null | undefined;
  workspaceId: string | null | undefined;
  companyId: string | null | undefined;
  memberCompanyIds: readonly string[];
  memberWorkspaceIds: readonly string[];
}): FpaScopeValidation {
  const userId = String(input.userId || '').trim();
  const workspaceId = String(input.workspaceId || '').trim();
  const companyId = String(input.companyId || '').trim();
  if (!userId) return { ok: false, reason: 'Authenticated user id required' };
  if (!workspaceId) return { ok: false, reason: 'Active workspace required' };
  if (!companyId) return { ok: false, reason: 'Active company required' };
  if (!input.memberWorkspaceIds.includes(workspaceId)) {
    return { ok: false, reason: 'Workspace is not in the authenticated membership list' };
  }
  if (!input.memberCompanyIds.includes(companyId)) {
    return { ok: false, reason: 'Company is not in the authenticated membership list' };
  }
  return { ok: true, scope: { userId, workspaceId, companyId } };
}

export function getActiveFpaScope(): FpaScopeIdentity | null {
  return activeScope;
}

export function setActiveFpaScope(scope: FpaScopeIdentity | null): void {
  const prev = activeScope;
  activeScope = scope;
  if (typeof window === 'undefined') return;
  const same =
    prev &&
    scope &&
    prev.userId === scope.userId &&
    prev.workspaceId === scope.workspaceId &&
    prev.companyId === scope.companyId;
  if (same) return;
  if (!scope) {
    window.dispatchEvent(new CustomEvent(FPA_SCOPE_CLEARED_EVENT));
  } else {
    window.dispatchEvent(new CustomEvent(FPA_SCOPE_CHANGED_EVENT, { detail: scope }));
  }
}

/**
 * Clear session financial identity without deleting scoped or legacy financial records.
 * Also clears transient company/workspace selection so the next login re-validates membership.
 */
export function clearFpaSessionIdentity(): void {
  setActiveFpaScope(null);
  if (typeof localStorage === 'undefined') return;
  localStorage.removeItem('active_company_id');
  localStorage.removeItem('active_company_name');
  localStorage.removeItem('gulftax_company_id');
  localStorage.removeItem('gnanova_workspace_id');
}

export function requireActiveFpaScope(): FpaScopeIdentity | null {
  return activeScope;
}

function parseJson(raw: string | null): any | null {
  if (raw == null || raw === '') return null;
  try {
    return JSON.parse(raw);
  } catch {
    return null;
  }
}

function stampsMatch(payload: any, scope: FpaScopeIdentity): boolean {
  if (!payload || typeof payload !== 'object') return false;
  return (
    String(payload.workspaceId || '') === scope.workspaceId &&
    String(payload.companyId || '') === scope.companyId &&
    String(payload.userId || '') === scope.userId
  );
}

/** Read a scoped financial record. Never falls back to legacy unscoped keys. */
export function readFpaScopedRecord(logicalOrLegacyKey: string): any | null {
  const scope = requireActiveFpaScope();
  if (!scope || typeof localStorage === 'undefined') return null;
  const logical = resolveLogicalKey(logicalOrLegacyKey);
  if (!logical) return null;
  const raw = localStorage.getItem(buildFpaScopedKey(scope, logical));
  const parsed = parseJson(raw);
  if (!parsed) return null;
  if (!stampsMatch(parsed, scope)) return null;
  return parsed;
}

/** First matching scoped record among logical/legacy aliases. No legacy unscoped fallback. */
export function readFpaScopedFirst(keys: string[]): any | null {
  for (const key of keys) {
    const found = readFpaScopedRecord(key);
    if (found) return found;
  }
  return null;
}

export function writeFpaScopedRecord(
  logicalOrLegacyKey: string,
  payload: object,
  meta: {
    sourceKind: string;
    sourceLabel: string;
    writer: string;
    mode: 'explicit' | 'fill-if-empty';
    period?: string;
  },
): boolean {
  const scope = requireActiveFpaScope();
  if (!scope || typeof localStorage === 'undefined') return false;
  const logical = resolveLogicalKey(logicalOrLegacyKey);
  if (!logical) return false;
  const storageKey = buildFpaScopedKey(scope, logical);
  const existing = localStorage.getItem(storageKey);
  if (meta.mode === 'fill-if-empty' && existing) return false;
  if (existing) localStorage.setItem(previousKey(storageKey), existing);
  const stamped = {
    ...(payload as Record<string, unknown>),
    sourceKind: meta.sourceKind,
    sourceLabel: meta.sourceLabel,
    writtenBy: meta.writer,
    writtenAt: new Date().toISOString(),
    period: meta.period || ((payload as { period?: string }).period) || 'Annual total',
    workspaceId: scope.workspaceId,
    companyId: scope.companyId,
    userId: scope.userId,
  };
  localStorage.setItem(storageKey, JSON.stringify(stamped));
  return true;
}

export function removeFpaScopedRecord(logicalOrLegacyKey: string): boolean {
  const scope = requireActiveFpaScope();
  if (!scope || typeof localStorage === 'undefined') return false;
  const logical = resolveLogicalKey(logicalOrLegacyKey);
  if (!logical) return false;
  const storageKey = buildFpaScopedKey(scope, logical);
  localStorage.removeItem(storageKey);
  localStorage.removeItem(previousKey(storageKey));
  return true;
}

export function hasFpaScopedRecord(logicalOrLegacyKey: string): boolean {
  return readFpaScopedRecord(logicalOrLegacyKey) != null;
}

export function readFpaScopedCurrency(): string | null {
  const scope = requireActiveFpaScope();
  if (!scope) return null;
  const pref = readFpaScopedRecord('currency');
  if (typeof pref === 'string') return pref;
  if (pref && typeof pref === 'object' && typeof (pref as { currency?: string }).currency === 'string') {
    return String((pref as { currency: string }).currency);
  }
  const actual = readFpaScopedRecord('actual');
  if (actual?.currency) return String(actual.currency);
  return null;
}

export function writeFpaScopedCurrency(currency: string, mode: 'explicit' | 'fill-if-empty' = 'fill-if-empty'): boolean {
  if (!currency) return false;
  if (mode === 'fill-if-empty' && readFpaScopedCurrency()) return false;
  return writeFpaScopedRecord(
    'currency',
    { currency },
    {
      sourceKind: 'preference',
      sourceLabel: 'Currency preference',
      writer: 'fpaScopedStorage',
      mode: 'explicit',
      period: 'n/a',
    },
  );
}

export function readFpaScopedCurrencyFormat(): string | null {
  const pref = readFpaScopedRecord('currency_format');
  if (typeof pref === 'string') return pref;
  if (pref && typeof pref === 'object' && typeof (pref as { format?: string }).format === 'string') {
    return String((pref as { format: string }).format);
  }
  return null;
}

export function writeFpaScopedCurrencyFormat(format: string): boolean {
  if (!format) return false;
  return writeFpaScopedRecord(
    'currency_format',
    { format },
    {
      sourceKind: 'preference',
      sourceLabel: 'Currency format preference',
      writer: 'fpaScopedStorage',
      mode: 'explicit',
      period: 'n/a',
    },
  );
}

/** Clear only the current scope's financial records. Leaves legacy and other scopes intact. */
export function clearCurrentFpaScopeRecords(keys?: string[]): void {
  const targets = keys?.length
    ? keys
    : ([...FPA_LEGACY_FINANCIAL_KEYS] as string[]);
  for (const key of targets) {
    removeFpaScopedRecord(key);
  }
}

/** Test helper: install a validated scope without React. */
export function __setActiveFpaScopeForTests(scope: FpaScopeIdentity | null): void {
  activeScope = scope;
}
