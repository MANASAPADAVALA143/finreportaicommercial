/**
 * M02.1 — Master P&L sync must not write into a different active scope
 * after an in-flight company / user / workspace / logout change.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  __setActiveFpaScopeForTests,
  buildFpaScopedKey,
  readFpaScopedRecord,
  type FpaScopeIdentity,
} from './fpaScopedStorage';

const SCOPE_A: FpaScopeIdentity = {
  workspaceId: 'ws-a',
  companyId: 'co-a',
  userId: 'user-a',
};
const SCOPE_B: FpaScopeIdentity = {
  workspaceId: 'ws-a',
  companyId: 'co-b',
  userId: 'user-a',
};
const SCOPE_USER_B: FpaScopeIdentity = {
  workspaceId: 'ws-a',
  companyId: 'co-a',
  userId: 'user-b',
};
const SCOPE_WS_B: FpaScopeIdentity = {
  workspaceId: 'ws-b',
  companyId: 'co-a',
  userId: 'user-a',
};

function memoryStorage(): Storage {
  const map = new Map<string, string>();
  return {
    get length() {
      return map.size;
    },
    clear: () => map.clear(),
    getItem: (k: string) => (map.has(k) ? map.get(k)! : null),
    setItem: (k: string, v: string) => {
      map.set(k, String(v));
    },
    removeItem: (k: string) => {
      map.delete(k);
    },
    key: (i: number) => Array.from(map.keys())[i] ?? null,
  };
}

const PL_ROWS = [
  {
    account_name: 'Total Revenue',
    account_type: 'income',
    annual_actual: 1596000,
    annual_budget: 1440000,
    monthly_actuals: Array(12).fill(133000),
    monthly_budgets: Array(12).fill(120000),
    currency: 'AED',
  },
];

vi.mock('./backendOrigin', () => ({
  backendOrigin: () => 'http://test-api',
}));

vi.mock('../services/workspaceService', () => ({
  workspaceHeaders: () => ({ Authorization: 'Bearer test' }),
}));

describe('syncFpaMasterFromApi scope revalidation', () => {
  let resolveFetch: ((value: Response) => void) | undefined;

  beforeEach(() => {
    Object.defineProperty(globalThis, 'localStorage', {
      configurable: true,
      value: memoryStorage(),
    });
    __setActiveFpaScopeForTests(SCOPE_A);
    resolveFetch = undefined;
    vi.stubGlobal(
      'fetch',
      vi.fn(
        () =>
          new Promise<Response>((resolve) => {
            resolveFetch = resolve;
          }),
      ),
    );
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    __setActiveFpaScopeForTests(null);
  });

  async function waitForFetchStarted() {
    for (let i = 0; i < 50 && !resolveFetch; i += 1) {
      await Promise.resolve();
    }
    expect(resolveFetch).toBeTypeOf('function');
  }

  async function completeFetchOk() {
    await waitForFetchStarted();
    resolveFetch!(
      new Response(JSON.stringify({ rows: PL_ROWS }), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      }),
    );
  }

  it('discards Company A response after switching to Company B (no write to B)', async () => {
    const { syncFpaMasterFromApi } = await import('./fpaDataLoader');
    const pending = syncFpaMasterFromApi('co-a', { overwrite: true });
    await waitForFetchStarted();

    __setActiveFpaScopeForTests(SCOPE_B);
    await completeFetchOk();
    const result = await pending;

    expect(result.ok).toBe(false);
    expect(result.cancelled).toBe(true);
    expect(result.message).toMatch(/cancelled/i);

    // Company B scoped keys must remain empty (logical key is "actual").
    expect(localStorage.getItem(buildFpaScopedKey(SCOPE_B, 'actual'))).toBeNull();
    __setActiveFpaScopeForTests(SCOPE_A);
    expect(readFpaScopedRecord('fpa_actual')).toBeNull();
  });

  it('discards response after logout (active scope null)', async () => {
    const { syncFpaMasterFromApi } = await import('./fpaDataLoader');
    const pending = syncFpaMasterFromApi('co-a', { overwrite: true });
    await waitForFetchStarted();

    __setActiveFpaScopeForTests(null);
    await completeFetchOk();
    const result = await pending;

    expect(result.ok).toBe(false);
    expect(result.cancelled).toBe(true);
    expect(localStorage.getItem(buildFpaScopedKey(SCOPE_A, 'actual'))).toBeNull();
  });

  it('discards response when company id is unchanged but user identity changed', async () => {
    const { syncFpaMasterFromApi } = await import('./fpaDataLoader');
    const pending = syncFpaMasterFromApi('co-a', { overwrite: true });
    await waitForFetchStarted();

    __setActiveFpaScopeForTests(SCOPE_USER_B);
    await completeFetchOk();
    const result = await pending;

    expect(result.ok).toBe(false);
    expect(result.cancelled).toBe(true);
    expect(localStorage.getItem(buildFpaScopedKey(SCOPE_USER_B, 'actual'))).toBeNull();
    expect(localStorage.getItem(buildFpaScopedKey(SCOPE_A, 'actual'))).toBeNull();
  });

  it('discards response when company id is unchanged but workspace identity changed', async () => {
    const { syncFpaMasterFromApi } = await import('./fpaDataLoader');
    const pending = syncFpaMasterFromApi('co-a', { overwrite: true });
    await waitForFetchStarted();

    __setActiveFpaScopeForTests(SCOPE_WS_B);
    await completeFetchOk();
    const result = await pending;

    expect(result.ok).toBe(false);
    expect(result.cancelled).toBe(true);
    expect(localStorage.getItem(buildFpaScopedKey(SCOPE_WS_B, 'actual'))).toBeNull();
    expect(localStorage.getItem(buildFpaScopedKey(SCOPE_A, 'actual'))).toBeNull();
  });

  it('persists successfully when the initiating scope is unchanged', async () => {
    const { syncFpaMasterFromApi } = await import('./fpaDataLoader');
    const pending = syncFpaMasterFromApi('co-a', { overwrite: true });

    await completeFetchOk();
    const result = await pending;

    expect(result.ok).toBe(true);
    expect(result.cancelled).toBeUndefined();
    expect(result.usableRowCount).toBeGreaterThan(0);

    const stored = readFpaScopedRecord('fpa_actual');
    expect(stored).toMatchObject({
      totalRevenue: 1596000,
      companyId: 'co-a',
      workspaceId: 'ws-a',
      userId: 'user-a',
    });
  });
});
