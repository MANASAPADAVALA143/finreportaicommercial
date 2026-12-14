import { readFpaScopedCurrency } from './fpaScopedStorage';

export type ExpenseCategoryKey =
  | 'costOfGoodsSold'
  | 'payroll'
  | 'adminExpenses'
  | 'marketingCosts'
  | 'distributionCosts'
  | 'rentExpense'
  | 'depreciation'
  | 'itCosts';

export type MappedExpenseCategory = ExpenseCategoryKey | 'unmapped';

export type ExpenseAccountRef = {
  account: string;
  amount: number | null;
  currency: string | null;
  category: MappedExpenseCategory;
};

export type ExpenseAggregation = {
  costOfGoodsSold: number;
  payroll: number;
  adminExpenses: number;
  marketingCosts: number;
  distributionCosts: number;
  rentExpense: number;
  depreciation: number;
  itCosts: number;
  otherExpenses: number;
  unmappedExpenseTotal: number;
  totalOperatingExpenses: number | null;
  unmappedExpenseAccounts: ExpenseAccountRef[];
  missingExpenseAmounts: ExpenseAccountRef[];
  currency: string | null;
  mixedCurrency: boolean;
  mappedAccountCount: number;
};

const EMPTY_TOTALS = {
  costOfGoodsSold: 0,
  payroll: 0,
  adminExpenses: 0,
  marketingCosts: 0,
  distributionCosts: 0,
  rentExpense: 0,
  depreciation: 0,
  itCosts: 0,
};

function textOf(item: any): string {
  return [item?.account, item?.account_name, item?.category, item?.sourceCategory, item?.department, item?.sourceDepartment, item?.accountType]
    .filter(Boolean)
    .join(' ')
    .toLowerCase();
}

function accountName(item: any): string {
  return String(item?.account || item?.account_name || item?.category || '').trim();
}

export function isExpenseLine(item: any): boolean {
  if (!item || typeof item !== 'object') return false;
  const type = String(item.accountType || item.account_type || '').toLowerCase();
  if (type === 'income' || type === 'revenue') return false;
  if (type === 'expense' || type === 'cogs' || type.includes('expense') || type.includes('cost')) return true;
  const name = accountName(item).toLowerCase();
  return /cost|expense|salary|salaries|wage|payroll|staff|marketing|admin|overhead|rent|depreciation|interest|infra|software/.test(name);
}

export function readExpenseAmount(item: any, field: 'actual' | 'budget'): number | null {
  const raw = field === 'actual' ? item?.actual : item?.budget;
  if (raw !== null && raw !== undefined && raw !== '') {
    const n = Number(raw);
    if (Number.isFinite(n)) return n;
  }

  const monthly = field === 'actual' ? item?.monthlyActuals : item?.monthlyBudgets || item?.monthly;
  if (Array.isArray(monthly) && monthly.length > 0) {
    const values = monthly.map((v) => (v === null || v === undefined || v === '' ? null : Number(v)));
    if (values.some((v) => v === null || !Number.isFinite(v as number))) return null;
    return (values as number[]).reduce((sum, v) => sum + v, 0);
  }
  if (monthly && typeof monthly === 'object') {
    const values = Object.values(monthly).map((v) => (v === null || v === undefined || v === '' ? null : Number(v)));
    if (values.length === 0) return null;
    if (values.some((v) => v === null || !Number.isFinite(v as number))) return null;
    return (values as number[]).reduce((sum, v) => sum + v, 0);
  }
  return null;
}

export function mapExpenseAccount(item: any): MappedExpenseCategory {
  const text = textOf(item);
  if (/depreciation|amorti[sz]ation/.test(text)) return 'depreciation';
  if (/cogs|cost of goods|cost of sales|cost of revenue|cost of rev/.test(text)) return 'costOfGoodsSold';
  if (/salary|salaries|payroll|wages|staff|benefit/.test(text)) return 'payroll';
  if (/marketing|advertis/.test(text)) return 'marketingCosts';
  if (/\brent\b|lease|facilit/.test(text)) return 'rentExpense';
  if (/distribution|logistic|freight/.test(text)) return 'distributionCosts';
  if (/\bit\b|information technology|infrastructure|software|cloud/.test(text)) return 'itCosts';
  if (/admin|administrative|overhead|office/.test(text)) return 'adminExpenses';
  return 'unmapped';
}

export function aggregateExpenseCategories(
  lineItems: unknown,
  field: 'actual' | 'budget',
  fallbackCurrency?: string | null,
): ExpenseAggregation {
  const items = Array.isArray(lineItems) ? lineItems : [];
  const totals = { ...EMPTY_TOTALS };
  const unmappedExpenseAccounts: ExpenseAccountRef[] = [];
  const missingExpenseAmounts: ExpenseAccountRef[] = [];
  const currencies = new Set<string>();
  let mappedAccountCount = 0;
  let counted = 0;
  let total = 0;
  let sawPresentAmount = false;

  for (const item of items) {
    if (!isExpenseLine(item)) continue;
    const category = mapExpenseAccount(item);
    const amount = readExpenseAmount(item, field);
    const currency = String(item?.currency || fallbackCurrency || '').toUpperCase() || null;
    if (currency) currencies.add(currency);
    const ref: ExpenseAccountRef = {
      account: accountName(item) || 'Unnamed account',
      amount,
      currency,
      category,
    };

    if (amount === null) {
      missingExpenseAmounts.push(ref);
      if (category === 'unmapped') unmappedExpenseAccounts.push(ref);
      continue;
    }

    sawPresentAmount = true;
    counted += 1;
    total += amount;
    mappedAccountCount += 1;

    if (category === 'unmapped') {
      unmappedExpenseAccounts.push(ref);
      continue;
    }
    totals[category] += amount;
  }

  const unmappedExpenseTotal = unmappedExpenseAccounts.reduce((sum, row) => sum + (row.amount ?? 0), 0);
  const mixedCurrency = currencies.size > 1;
  const expenseLinesPresent = items.some((item) => isExpenseLine(item));
  const totalOperatingExpenses = mixedCurrency
    ? null
    : !expenseLinesPresent
      ? 0
      : sawPresentAmount
        ? total
        : null;

  return {
    ...totals,
    otherExpenses: unmappedExpenseTotal,
    unmappedExpenseTotal,
    totalOperatingExpenses,
    unmappedExpenseAccounts,
    missingExpenseAmounts,
    currency: currencies.size === 1 ? [...currencies][0] : fallbackCurrency || null,
    mixedCurrency,
    mappedAccountCount,
  };
}

export function withMappedExpenseCategories<T extends Record<string, any>>(
  payload: T | null | undefined,
  field: 'actual' | 'budget',
): T | null | undefined {
  if (!payload || typeof payload !== 'object') return payload;
  if (!Array.isArray(payload.lineItems) || payload.lineItems.length === 0) return payload;

  const mapped = aggregateExpenseCategories(payload.lineItems, field, payload.currency || null);
  if (mapped.mixedCurrency) {
    return {
      ...payload,
      mixedExpenseCurrency: true,
      unmappedExpenseAccounts: mapped.unmappedExpenseAccounts,
      missingExpenseAmounts: mapped.missingExpenseAmounts,
      totalOperatingExpenses: null,
      currency: payload.currency || undefined,
      expenseSource: payload.fileName || payload.expenseSource || 'line_items',
    };
  }
  return {
    ...payload,
    costOfGoodsSold: mapped.costOfGoodsSold,
    payroll: mapped.payroll,
    adminExpenses: mapped.adminExpenses,
    marketingCosts: mapped.marketingCosts,
    distributionCosts: mapped.distributionCosts,
    rentExpense: mapped.rentExpense,
    depreciation: mapped.depreciation,
    itCosts: mapped.itCosts,
    otherExpenses: mapped.otherExpenses,
    unmappedExpenseTotal: mapped.unmappedExpenseTotal,
    unmappedExpenseAccounts: mapped.unmappedExpenseAccounts,
    missingExpenseAmounts: mapped.missingExpenseAmounts,
    mixedExpenseCurrency: mapped.mixedCurrency,
      totalOperatingExpenses: mapped.totalOperatingExpenses,
    currency: payload.currency || mapped.currency || readFpaScopedCurrency() || undefined,
    expenseSource: payload.fileName || payload.expenseSource || 'line_items',
  };
}

export function resolveOperatingExpenses(payload: any): number | null {
  if (!payload || typeof payload !== 'object') return null;
  if (Array.isArray(payload.lineItems) && payload.lineItems.length > 0) {
    const mapped = aggregateExpenseCategories(
      payload.lineItems,
      payload.totalRevenue !== undefined && payload.lineItems.some((item: any) => item?.budget !== undefined && item?.actual === undefined)
        ? 'budget'
        : 'actual',
      payload.currency || null,
    );
    // Actual payloads store actual amounts on line items. Budget payloads keep the same line items,
    // so detect budget payloads by matching totalExpenses to the budget aggregation when possible.
    const actualMapped = aggregateExpenseCategories(payload.lineItems, 'actual', payload.currency || null);
    const budgetMapped = aggregateExpenseCategories(payload.lineItems, 'budget', payload.currency || null);
    if (payload.expenseAmountField === 'budget') return budgetMapped.totalOperatingExpenses;
    if (
      payload.totalExpenses !== undefined &&
      budgetMapped.totalOperatingExpenses !== null &&
      actualMapped.totalOperatingExpenses !== null &&
      Number(payload.totalExpenses) === budgetMapped.totalOperatingExpenses &&
      Number(payload.totalExpenses) !== actualMapped.totalOperatingExpenses
    ) {
      return budgetMapped.totalOperatingExpenses;
    }
    return actualMapped.totalOperatingExpenses;
  }
  if (payload.totalOperatingExpenses !== undefined && payload.totalOperatingExpenses !== null && payload.totalOperatingExpenses !== '') {
    const n = Number(payload.totalOperatingExpenses);
    return Number.isFinite(n) ? n : null;
  }
  if (payload.totalExpenses !== undefined && payload.totalExpenses !== null && payload.totalExpenses !== '') {
    const n = Number(payload.totalExpenses);
    return Number.isFinite(n) ? n : null;
  }
  return null;
}

export function unmappedExpenseWarning(payload: any): string | null {
  if (!payload || !Array.isArray(payload.lineItems)) return null;
  const mapped = aggregateExpenseCategories(payload.lineItems, 'actual', payload.currency || null);
  if (mapped.mixedCurrency) {
    return 'Expense accounts use more than one currency and were not combined.';
  }
  if (mapped.unmappedExpenseAccounts.length === 0 && mapped.missingExpenseAmounts.length === 0) return null;
  const names = mapped.unmappedExpenseAccounts.map((row) => row.account).join(', ');
  const missing = mapped.missingExpenseAmounts.map((row) => row.account).join(', ');
  const parts: string[] = [];
  if (names) parts.push(`Unmapped expense accounts are included in totals and are not classified: ${names}.`);
  if (missing) parts.push(`Expense amounts are missing and were not treated as zero: ${missing}.`);
  return parts.join(' ');
}
