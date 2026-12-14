import { beforeEach, describe, expect, it } from 'vitest';
import { calculateRealKPIs, generateBoardPackSections, buildFpaStorageFromPlRows, persistFpaMasterPayloads } from './fpaDataLoader';
import { resolveOperatingExpenses } from './fpaExpenseMapping';
import {
  describeFpaPeriod,
  describeFpaSource,
  formatFpaAmount,
  scenarioBaseFromSource,
  writeFpaSharedRecord,
} from './fpaReportingIntegrity';
import { previousKey } from './fpaLegacyKeys';
import {
  __setActiveFpaScopeForTests,
  buildFpaScopedKey,
  readFpaScopedRecord,
} from './fpaScopedStorage';

const TEST_SCOPE = { workspaceId: 'ws-a', companyId: 'co-a', userId: 'user-a' };

const masterLines = [
  { account: 'Product Revenue', accountType: 'income', actual: 1332000, budget: 1200000, currency: 'AED' },
  { account: 'Service Revenue', accountType: 'income', actual: 264000, budget: 240000, currency: 'AED' },
  { account: 'Salaries & Wages', accountType: 'expense', department: 'HR', actual: 480000, budget: 456000, currency: 'AED' },
  { account: 'Marketing', accountType: 'expense', department: 'Marketing', actual: 120000, budget: 108000, currency: 'AED' },
  { account: 'Office Rent', accountType: 'expense', department: 'Admin', actual: 96000, budget: 96000, currency: 'AED' },
  { account: 'IT Infrastructure', accountType: 'expense', department: 'Technology', actual: 84000, budget: 78000, currency: 'AED' },
];

const actual = {
  totalRevenue: 1596000,
  totalExpenses: 780000,
  currency: 'AED',
  fileName: 'master_upload',
  sourceKind: 'master_pl',
  lineItems: masterLines,
};

const budget = {
  totalRevenue: 1440000,
  totalExpenses: 738000,
  currency: 'AED',
  fileName: 'master_upload',
  expenseAmountField: 'budget',
  lineItems: masterLines,
};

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

describe('FPA reporting integrity', () => {
  beforeEach(() => {
    installStorage();
    __setActiveFpaScopeForTests(TEST_SCOPE);
  });

  it('formats source currency and keeps missing amounts unavailable', () => {
    expect(formatFpaAmount(780000, 'AED')).toBe('AED 780,000');
    expect(formatFpaAmount(null, 'AED')).toBe('Unavailable');
    expect(formatFpaAmount(1200, null)).toContain('currency unavailable');
    expect(formatFpaAmount(1200, null)).not.toMatch(/INR|AED|₹/);
  });

  it('maps KPI operating expenses with the governed resolver and does not invent cash', () => {
    const kpis = calculateRealKPIs(actual, budget);
    const opex = kpis?.profitabilityKPIs.find((row: any) => row.id === 'operating-expenses');
    const cash = kpis?.liquidityKPIs.find((row: any) => row.id === 'cash-position');
    expect(opex?.operatingExpenses).toBe(780000);
    expect(opex?.budgetOperatingExpenses).toBe(738000);
    expect(opex?.formattedValue).toBe('48.9%');
    expect(cash?.formattedValue).toBe('Unavailable');
    expect(resolveOperatingExpenses(actual)).toBe(780000);
    expect(resolveOperatingExpenses({ ...budget, expenseAmountField: 'budget' })).toBe(738000);
  });

  it('does not treat missing COGS as a 35% expense fallback', () => {
    const kpis = calculateRealKPIs(
      { totalRevenue: 1000, totalExpenses: 200, currency: 'AED' },
      { totalRevenue: 900, totalExpenses: 180, currency: 'AED' },
    );
    const gross = kpis?.profitabilityKPIs.find((row: any) => row.id === 'gross-margin');
    expect(gross?.formattedValue).toBe('Unavailable');
  });

  it('formats board pack amounts in the source currency and leaves missing balances unavailable', () => {
    const sections = generateBoardPackSections(actual, budget);
    const text = JSON.stringify(sections);
    expect(text).toContain('AED 1,596,000');
    expect(text).toContain('AED 780,000');
    expect(text).not.toContain('₹');
    expect(text).not.toContain('Strong liquidity');
    expect(text).not.toContain('Adequate');
    const cash = sections.flatMap((section: any) => section.metrics).find((metric: any) => metric.label === 'Cash Position');
    const workingCapital = sections.flatMap((section: any) => section.metrics).find((metric: any) => metric.label === 'Working Capital');
    expect(cash.value).toBe('Unavailable');
    expect(cash.change).toBe('Liquidity unavailable');
    expect(workingCapital.value).toBe('Unavailable');
  });

  it('keeps scenario source amounts in source units', () => {
    const base = scenarioBaseFromSource({ totalRevenue: 1596000, cashAndEquivalents: null, currency: 'AED' });
    expect(base.revenue).toBe(1596000);
    expect(base.cash).toBeNull();
    expect(base.currency).toBe('AED');
    expect(base.assumptionDefaults).toBe(false);
    const defaults = scenarioBaseFromSource(null);
    expect(defaults.assumptionDefaults).toBe(true);
    expect(defaults.currency).toBeNull();
  });

  it('does not overwrite shared actuals when master sync only fills empty keys', () => {
    writeFpaSharedRecord(
      'fpa_actual',
      { totalRevenue: 10, sourceLabel: 'Variance Analysis upload' },
      { sourceKind: 'module_upload', sourceLabel: 'Variance Analysis upload', writer: 'test', mode: 'explicit', period: 'Annual total' },
    );
    const wrote = writeFpaSharedRecord(
      'fpa_actual',
      { totalRevenue: 1596000 },
      { sourceKind: 'master_pl', sourceLabel: 'Master P&L', writer: 'test', mode: 'fill-if-empty', period: 'Annual total' },
    );
    expect(wrote).toBe(false);
    expect(readFpaScopedRecord('fpa_actual')?.totalRevenue).toBe(10);
  });

  it('preserves the previous shared record on an explicit write', () => {
    writeFpaSharedRecord(
      'fpa_budget',
      { totalRevenue: 738000 },
      { sourceKind: 'module_upload', sourceLabel: 'seed', writer: 'test', mode: 'explicit', period: 'Annual total' },
    );
    writeFpaSharedRecord(
      'fpa_budget',
      { totalRevenue: 1440000 },
      { sourceKind: 'module_upload', sourceLabel: 'Budget Management upload', writer: 'test', mode: 'explicit', period: 'Annual total' },
    );
    expect(readFpaScopedRecord('fpa_budget')?.totalRevenue).toBe(1440000);
    const prevKey = previousKey(buildFpaScopedKey(TEST_SCOPE, 'budget'));
    expect(JSON.parse(localStorage.getItem(prevKey) || '{}').totalRevenue).toBe(738000);
  });

  it('does not invent revenue splits or assume AED when master rows have no currency', () => {
    const built = buildFpaStorageFromPlRows([
      { account_name: 'Product Revenue', account_type: 'income', annual_actual: 1332000, annual_budget: 1200000 },
      { account_name: 'Salaries & Wages', account_type: 'expense', annual_actual: 480000, annual_budget: 456000 },
    ]);
    expect((built.scenarioPayload as { domesticRevenue?: number }).domesticRevenue).toBeUndefined();
    expect((built.scenarioPayload as { exportRevenue?: number }).exportRevenue).toBeUndefined();
    expect((built.scenarioPayload as { serviceRevenue?: number }).serviceRevenue).toBeUndefined();
    expect(built.currency).toBe('');
    expect(built.actualPayload?.cashAndEquivalents).toBeNull();
  });

  it('fills empty master keys without replacing an existing authoritative record', () => {
    writeFpaSharedRecord(
      'fpa_actual',
      { totalRevenue: 42, sourceLabel: 'kept' },
      { sourceKind: 'module_upload', sourceLabel: 'kept', writer: 'test', mode: 'explicit', period: 'Annual total' },
    );
    persistFpaMasterPayloads(
      {
        actualPayload: { totalRevenue: 1596000 },
        budgetPayload: { totalRevenue: 1440000 },
        scenarioPayload: { totalRevenue: 1596000 },
        currency: 'AED',
      },
      { overwrite: false },
    );
    expect(readFpaScopedRecord('fpa_actual')?.totalRevenue).toBe(42);
    expect(readFpaScopedRecord('fpa_budget')?.totalRevenue).toBe(1440000);
  });

  it('describes master source and annual period separately from demo data', () => {
    expect(describeFpaSource(actual)).toBe('Master P&L');
    expect(describeFpaPeriod(actual).toLowerCase()).toContain('annual total');
    expect(describeFpaSource({ sourceKind: 'demo' })).toBe('Demo data');
  });
});
