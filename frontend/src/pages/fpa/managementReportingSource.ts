import { resolveOperatingExpenses, withMappedExpenseCategories } from '../../utils/fpaExpenseMapping';

export const DEMO_DATA_NOTICE = 'DEMO DATA — NOT ACTUAL FINANCIAL RESULTS';

export type ManagementReportingSourceKind = 'uploaded' | 'partial' | 'missing';

export type ManagementReportingSource = {
  kind: ManagementReportingSourceKind;
  hasActual: boolean;
  hasBudget: boolean;
  hasForecast: boolean;
  usingSampleBoardPack: boolean;
  usingSampleFlashReport: boolean;
};

function hasRecord(value: unknown): boolean {
  return Boolean(value) && typeof value === 'object';
}

export function classifyManagementReportingSource(input: {
  actual: unknown;
  budget: unknown;
  forecast?: unknown;
}): ManagementReportingSource {
  const hasActual = hasRecord(input.actual);
  const hasBudget = hasRecord(input.budget);
  const hasForecast = hasRecord(input.forecast);

  if (hasActual && hasBudget) {
    return {
      kind: 'uploaded',
      hasActual,
      hasBudget,
      hasForecast,
      usingSampleBoardPack: false,
      usingSampleFlashReport: false,
    };
  }

  if (hasActual || hasBudget) {
    return {
      kind: 'partial',
      hasActual,
      hasBudget,
      hasForecast,
      usingSampleBoardPack: true,
      usingSampleFlashReport: true,
    };
  }

  return {
    kind: 'missing',
    hasActual,
    hasBudget,
    hasForecast,
    usingSampleBoardPack: true,
    usingSampleFlashReport: true,
  };
}

export function sourceLabel(kind: ManagementReportingSourceKind, field: 'actual' | 'budget' | 'sample'): string {
  if (field === 'actual') {
    return kind === 'uploaded' || kind === 'partial' ? 'Actual uploaded financial data' : 'Actual uploaded financial data: missing';
  }
  if (field === 'budget') {
    return kind === 'uploaded' || kind === 'partial' ? 'Budget data' : 'Budget data: missing';
  }
  return 'Sample/mock data';
}

type FlashMetric = {
  label: string;
  actual: number | null;
  budget: number | null;
  variance: number | null;
  variancePct: number | null;
};

function num(value: unknown): number {
  const n = Number(value);
  return Number.isFinite(n) ? n : 0;
}

export function flashMetricsFromUploads(actual: any, budget: any): FlashMetric[] | null {
  if (!hasRecord(actual) || !hasRecord(budget)) return null;

  const optional = (value: unknown): number | null => {
    if (value === null || value === undefined || value === '') return null;
    const n = Number(value);
    return Number.isFinite(n) ? n : null;
  };
  const rows: Array<[string, number | null, number | null]> = [
    ['Revenue', optional(actual.totalRevenue), optional(budget.totalRevenue)],
    ['Gross Profit', optional(actual.totalRevenue) === null ? null : (optional(actual.totalRevenue) as number) - (optional(withMappedExpenseCategories(actual, 'actual')?.costOfGoodsSold ?? actual.costOfGoodsSold) ?? 0), optional(budget.totalRevenue) === null ? null : (optional(budget.totalRevenue) as number) - (optional(withMappedExpenseCategories(budget, 'budget')?.costOfGoodsSold ?? budget.costOfGoodsSold) ?? 0)],
    ['Operating Expenses', resolveOperatingExpenses(actual), resolveOperatingExpenses({ ...budget, expenseAmountField: 'budget' })],
    ['Cash', optional(actual.cashAndEquivalents), optional(budget.cashAndEquivalents)],
  ];

  return rows.map(([label, actualValue, budgetValue]) => {
    if (actualValue === null || budgetValue === null) {
      return { label, actual: actualValue, budget: budgetValue, variance: null, variancePct: null };
    }
    const variance = actualValue - budgetValue;
    const variancePct = budgetValue !== 0 ? (variance / Math.abs(budgetValue)) * 100 : 0;
    return { label, actual: actualValue, budget: budgetValue, variance, variancePct };
  });
}
