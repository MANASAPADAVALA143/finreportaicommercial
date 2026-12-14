import { beforeEach, describe, expect, it } from 'vitest';
import {
  assertLegacyRecordsUnchanged,
  buildLegacyFpaRecoveryBundle,
  inventoryLegacyFpaRecords,
  summarizeLegacyRecovery,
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
  };
  Object.defineProperty(globalThis, 'localStorage', { value: localStorage, configurable: true });
}

describe('fpaLegacyRecovery', () => {
  beforeEach(() => {
    installStorage();
    localStorage.clear();
  });

  it('inventories legacy keys without mutating them', () => {
    const browserOnly = JSON.stringify({
      months: { Jan: { Revenue: 100 } },
      sourceKind: 'module_upload',
      fileName: 'manual.xlsx',
      writtenBy: 'VarianceAnalysis',
    });
    const masterLike = JSON.stringify({
      months: { Jan: { Revenue: 200 } },
      sourceKind: 'master_pl',
      fileName: 'master_upload',
      sourceLabel: 'Master P&L · Acme',
    });
    localStorage.setItem('fpa_actual', browserOnly);
    localStorage.setItem('fpa_budget', masterLike);
    localStorage.setItem('fpa_currency', JSON.stringify({ currency: 'AED' }));

    const before = inventoryLegacyFpaRecords();
    const bundle = buildLegacyFpaRecoveryBundle();
    const proof = assertLegacyRecordsUnchanged(before);

    expect(proof.ok).toBe(true);
    expect(localStorage.getItem('fpa_actual')).toBe(browserOnly);
    expect(localStorage.getItem('fpa_budget')).toBe(masterLike);

    const summary = summarizeLegacyRecovery(bundle);
    expect(summary.totalPresent).toBe(3);
    expect(summary.browserOnly).toBe(1);
    expect(summary.serverResyncPossible).toBe(1);
    expect(summary.preferences).toBe(1);

    const actual = bundle.items.find((i) => i.key === 'fpa_actual');
    expect(actual?.classification).toBe('browser_only');
    expect(actual?.raw).toBe(browserOnly);
  });

  it('marks absent keys empty and does not invent ownership', () => {
    const items = inventoryLegacyFpaRecords();
    const actual = items.find((i) => i.key === 'fpa_actual');
    expect(actual?.present).toBe(false);
    expect(actual?.classification).toBe('empty');
    expect(actual?.companyId).toBeNull();
    expect(actual?.userId).toBeNull();
  });
});
