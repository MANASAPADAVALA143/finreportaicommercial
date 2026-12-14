import { beforeEach, describe, expect, it } from 'vitest';
import { loadFPAActual, loadFPABudget, persistFpaMasterPayloads } from './fpaDataLoader';
import { writeFpaSharedRecord } from './fpaReportingIntegrity';
import {
  __setActiveFpaScopeForTests,
  buildFpaScopedKey,
  clearCurrentFpaScopeRecords,
  clearFpaSessionIdentity,
  readFpaScopedRecord,
  validateFpaScopeIdentity,
  writeFpaScopedRecord,
} from './fpaScopedStorage';
import {
  assertLegacyRecordsUnchanged,
  inventoryLegacyFpaRecords,
} from './fpaLegacyRecovery';

function installStorage() {
  const store = new Map<string, string>();
  const localStorage = {
    getItem: (key: string) => (store.has(key) ? store.get(key)! : null),
    setItem: (key: string, value: string) => {
      store.set(key, String(value));
    },
    removeItem: (key: string) => {
      store.delete(key);
    },
    clear: () => store.clear(),
    key: (index: number) => Array.from(store.keys())[index] ?? null,
    get length() {
      return store.size;
    },
  };
  Object.defineProperty(globalThis, 'localStorage', { value: localStorage, configurable: true });
}

const SCOPE_A = { workspaceId: 'ws-a', companyId: 'co-a', userId: 'user-a' };
const SCOPE_B = { workspaceId: 'ws-a', companyId: 'co-b', userId: 'user-a' };
const SCOPE_USER_B = { workspaceId: 'ws-a', companyId: 'co-a', userId: 'user-b' };
const SCOPE_WS_B = { workspaceId: 'ws-b', companyId: 'co-a', userId: 'user-a' };

describe('M02.1 scoped storage isolation', () => {
  beforeEach(() => {
    installStorage();
    __setActiveFpaScopeForTests(null);
  });

  it('validates membership and fails closed without trusted company membership', () => {
    expect(
      validateFpaScopeIdentity({
        userId: 'user-a',
        workspaceId: 'ws-a',
        companyId: 'co-a',
        memberCompanyIds: ['co-other'],
        memberWorkspaceIds: ['ws-a'],
      }).ok,
    ).toBe(false);
    expect(
      validateFpaScopeIdentity({
        userId: 'user-a',
        workspaceId: 'ws-a',
        companyId: 'co-a',
        memberCompanyIds: ['co-a'],
        memberWorkspaceIds: ['ws-a'],
      }).ok,
    ).toBe(true);
  });

  it('isolates company A from company B', () => {
    __setActiveFpaScopeForTests(SCOPE_A);
    writeFpaSharedRecord(
      'fpa_actual',
      { totalRevenue: 1596000, totalExpenses: 780000, currency: 'AED' },
      { sourceKind: 'master_pl', sourceLabel: 'Master P&L', writer: 'test', mode: 'explicit', period: 'Annual total' },
    );
    writeFpaSharedRecord(
      'fpa_budget',
      { totalRevenue: 1440000, totalExpenses: 738000, currency: 'AED' },
      { sourceKind: 'master_pl', sourceLabel: 'Master P&L', writer: 'test', mode: 'explicit', period: 'Annual total' },
    );

    expect(loadFPAActual()?.totalRevenue).toBe(1596000);
    expect(loadFPABudget()?.totalRevenue).toBe(1440000);

    __setActiveFpaScopeForTests(SCOPE_B);
    expect(loadFPAActual()).toBeNull();
    expect(loadFPABudget()).toBeNull();

    __setActiveFpaScopeForTests(SCOPE_A);
    expect(loadFPAActual()?.totalRevenue).toBe(1596000);
    expect(loadFPABudget()?.totalExpenses).toBe(738000);
  });

  it('isolates users on the same browser', () => {
    __setActiveFpaScopeForTests(SCOPE_A);
    writeFpaScopedRecord(
      'fpa_actual',
      { totalRevenue: 1596000 },
      { sourceKind: 'module_upload', sourceLabel: 'User A', writer: 'test', mode: 'explicit' },
    );
    __setActiveFpaScopeForTests(SCOPE_USER_B);
    expect(loadFPAActual()).toBeNull();
    clearFpaSessionIdentity();
    expect(loadFPAActual()).toBeNull();
    __setActiveFpaScopeForTests(SCOPE_A);
    expect(loadFPAActual()?.totalRevenue).toBe(1596000);
  });

  it('isolates workspaces', () => {
    __setActiveFpaScopeForTests(SCOPE_A);
    writeFpaScopedRecord(
      'fpa_actual',
      { totalRevenue: 100 },
      { sourceKind: 'module_upload', sourceLabel: 'WS A', writer: 'test', mode: 'explicit' },
    );
    __setActiveFpaScopeForTests(SCOPE_WS_B);
    expect(loadFPAActual()).toBeNull();
  });

  it('never displays or mutates legacy unscoped records as active company results', () => {
    const legacy = JSON.stringify({ totalRevenue: 999999, sourceLabel: 'legacy' });
    localStorage.setItem('fpa_actual', legacy);
    const before = inventoryLegacyFpaRecords();
    __setActiveFpaScopeForTests(SCOPE_A);
    expect(loadFPAActual()).toBeNull();
    const proof = assertLegacyRecordsUnchanged(before);
    expect(proof.ok).toBe(true);
    expect(localStorage.getItem('fpa_actual')).toBe(legacy);
  });

  it('clears only the current scope and leaves other companies intact', () => {
    __setActiveFpaScopeForTests(SCOPE_A);
    writeFpaScopedRecord(
      'fpa_actual',
      { totalRevenue: 1 },
      { sourceKind: 'module_upload', sourceLabel: 'A', writer: 'test', mode: 'explicit' },
    );
    __setActiveFpaScopeForTests(SCOPE_B);
    writeFpaScopedRecord(
      'fpa_actual',
      { totalRevenue: 2 },
      { sourceKind: 'module_upload', sourceLabel: 'B', writer: 'test', mode: 'explicit' },
    );
    __setActiveFpaScopeForTests(SCOPE_A);
    clearCurrentFpaScopeRecords(['fpa_actual']);
    expect(loadFPAActual()).toBeNull();
    __setActiveFpaScopeForTests(SCOPE_B);
    expect(loadFPAActual()?.totalRevenue).toBe(2);
  });

  it('reconciles reference financial totals for the owning scope', () => {
    __setActiveFpaScopeForTests(SCOPE_A);
    persistFpaMasterPayloads(
      {
        actualPayload: { totalRevenue: 1596000, totalExpenses: 780000, currency: 'AED' },
        budgetPayload: { totalRevenue: 1440000, totalExpenses: 738000, currency: 'AED' },
        scenarioPayload: { totalRevenue: 1596000, currency: 'AED' },
        currency: 'AED',
      },
      { overwrite: true },
    );
    expect(loadFPAActual()?.totalRevenue).toBe(1596000);
    expect(loadFPAActual()?.totalExpenses).toBe(780000);
    expect(loadFPABudget()?.totalRevenue).toBe(1440000);
    expect(loadFPABudget()?.totalExpenses).toBe(738000);
    expect(localStorage.getItem(buildFpaScopedKey(SCOPE_A, 'actual'))).toContain('1596000');
    expect(readFpaScopedRecord('fpa_actual')?.companyId).toBe('co-a');
    expect(readFpaScopedRecord('fpa_actual')?.userId).toBe('user-a');
  });

  it('fails closed when scope is missing', () => {
    __setActiveFpaScopeForTests(null);
    expect(
      writeFpaSharedRecord(
        'fpa_actual',
        { totalRevenue: 1 },
        { sourceKind: 'module_upload', sourceLabel: 'x', writer: 'test', mode: 'explicit' },
      ),
    ).toBe(false);
    expect(loadFPAActual()).toBeNull();
  });

  it('logout clears session identity without deleting scoped financial records', () => {
    __setActiveFpaScopeForTests(SCOPE_A);
    writeFpaScopedRecord(
      'fpa_actual',
      { totalRevenue: 1596000 },
      { sourceKind: 'module_upload', sourceLabel: 'A', writer: 'test', mode: 'explicit' },
    );
    const key = buildFpaScopedKey(SCOPE_A, 'actual');
    expect(localStorage.getItem(key)).toBeTruthy();
    clearFpaSessionIdentity();
    expect(loadFPAActual()).toBeNull();
    expect(localStorage.getItem(key)).toBeTruthy();
    expect(localStorage.getItem('active_company_id')).toBeNull();
    expect(localStorage.getItem('gnanova_workspace_id')).toBeNull();
  });
});
