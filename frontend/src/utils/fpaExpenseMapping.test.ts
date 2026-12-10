import { describe, expect, it } from 'vitest';
import {
  aggregateExpenseCategories,
  mapExpenseAccount,
  readExpenseAmount,
  resolveOperatingExpenses,
  unmappedExpenseWarning,
  withMappedExpenseCategories,
} from './fpaExpenseMapping';
import { generateForecastFromReal } from './fpaDataLoader';

const masterLines = [
  { account: 'Product Revenue', accountType: 'income', actual: 1332000, budget: 1200000, currency: 'AED' },
  { account: 'Service Revenue', accountType: 'income', actual: 264000, budget: 240000, currency: 'AED' },
  { account: 'Salaries & Wages', accountType: 'expense', department: 'HR', actual: 480000, budget: 456000, currency: 'AED' },
  { account: 'Marketing', accountType: 'expense', department: 'Marketing', actual: 120000, budget: 108000, currency: 'AED' },
  { account: 'Office Rent', accountType: 'expense', department: 'Admin', actual: 96000, budget: 96000, currency: 'AED' },
  { account: 'IT Infrastructure', accountType: 'expense', department: 'Technology', actual: 84000, budget: 78000, currency: 'AED' },
];

describe('mapExpenseAccount', () => {
  it('maps payroll, marketing, rent and IT without inventing a category', () => {
    expect(mapExpenseAccount({ account: 'Salaries & Wages', accountType: 'expense' })).toBe('payroll');
    expect(mapExpenseAccount({ account: 'Marketing', accountType: 'expense' })).toBe('marketingCosts');
    expect(mapExpenseAccount({ account: 'Office Rent', accountType: 'expense' })).toBe('rentExpense');
    expect(mapExpenseAccount({ account: 'IT Infrastructure', accountType: 'expense' })).toBe('itCosts');
    expect(mapExpenseAccount({ account: 'Legal settlement', accountType: 'expense' })).toBe('unmapped');
  });
});

describe('aggregateExpenseCategories', () => {
  it('aggregates the verified master P&L expense actual of 780000 without double counting', () => {
    const mapped = aggregateExpenseCategories(masterLines, 'actual', 'AED');
    expect(mapped.payroll).toBe(480000);
    expect(mapped.marketingCosts).toBe(120000);
    expect(mapped.rentExpense).toBe(96000);
    expect(mapped.itCosts).toBe(84000);
    expect(mapped.totalOperatingExpenses).toBe(780000);
    expect(mapped.unmappedExpenseTotal).toBe(0);
    expect(mapped.currency).toBe('AED');
    expect(
      mapped.payroll + mapped.marketingCosts + mapped.rentExpense + mapped.itCosts + mapped.unmappedExpenseTotal,
    ).toBe(780000);
  });

  it('keeps unmapped expense accounts and includes their amounts once', () => {
    const mapped = aggregateExpenseCategories(
      [...masterLines, { account: 'Legal settlement', accountType: 'expense', actual: 15000, budget: 10000, currency: 'AED' }],
      'actual',
      'AED',
    );
    expect(mapped.unmappedExpenseAccounts).toHaveLength(1);
    expect(mapped.unmappedExpenseAccounts[0].account).toBe('Legal settlement');
    expect(mapped.unmappedExpenseTotal).toBe(15000);
    expect(mapped.totalOperatingExpenses).toBe(795000);
    expect(unmappedExpenseWarning({ lineItems: [...masterLines, { account: 'Legal settlement', accountType: 'expense', actual: 15000 }] })).toContain('Legal settlement');
  });

  it('keeps a genuine zero and does not treat a missing amount as zero', () => {
    expect(readExpenseAmount({ actual: 0 }, 'actual')).toBe(0);
    expect(readExpenseAmount({ account: 'Marketing' }, 'actual')).toBeNull();

    const mapped = aggregateExpenseCategories(
      [
        { account: 'Marketing', accountType: 'expense', actual: 0, budget: 0, currency: 'AED' },
        { account: 'Office Rent', accountType: 'expense', currency: 'AED' },
      ],
      'actual',
      'AED',
    );
    expect(mapped.marketingCosts).toBe(0);
    expect(mapped.missingExpenseAmounts.map((row) => row.account)).toContain('Office Rent');
    expect(mapped.totalOperatingExpenses).toBe(0);
    const missingOnly = aggregateExpenseCategories(
      [{ account: 'Office Rent', accountType: 'expense', currency: 'AED' }],
      'actual',
      'AED',
    );
    expect(missingOnly.totalOperatingExpenses).toBeNull();
  });

  it('does not combine mixed currencies', () => {
    const mapped = aggregateExpenseCategories(
      [
        { account: 'Marketing', accountType: 'expense', actual: 10, currency: 'AED' },
        { account: 'Office Rent', accountType: 'expense', actual: 20, currency: 'USD' },
      ],
      'actual',
    );
    expect(mapped.mixedCurrency).toBe(true);
    expect(mapped.totalOperatingExpenses).toBeNull();
  });
});

describe('forecast and reporting calculations', () => {
  it('builds expense forecasts from mapped master P&L actuals and budgets', () => {
    const actual = withMappedExpenseCategories(
      { totalRevenue: 1596000, totalExpenses: 780000, lineItems: masterLines, currency: 'AED' },
      'actual',
    );
    const budget = withMappedExpenseCategories(
      { totalRevenue: 1440000, totalExpenses: 738000, lineItems: masterLines, currency: 'AED', expenseAmountField: 'budget' },
      'budget',
    );
    expect((actual as { payroll?: number } | null | undefined)?.payroll).toBe(480000);
    expect((budget as { payroll?: number } | null | undefined)?.payroll).toBe(456000);
    expect(resolveOperatingExpenses({ totalExpenses: 780000, lineItems: masterLines })).toBe(780000);
    expect(resolveOperatingExpenses({ totalExpenses: 738000, lineItems: masterLines, expenseAmountField: 'budget' })).toBe(738000);

    const generated = generateForecastFromReal(actual, budget, null);
    const byCategory = Object.fromEntries(generated.expenses.map((row: any) => [row.category, row]));
    expect(byCategory['Payroll & Benefits'].fy25Actual).toBe(480000);
    expect(byCategory['Marketing & Advertising'].fy25Actual).toBe(120000);
    expect(byCategory['Rent & Facilities'].fy25Actual).toBe(96000);
    expect(byCategory['IT & Technology'].fy25Actual).toBe(84000);
    const actualSum = generated.expenses.reduce((sum: number, row: any) => sum + Number(row.fy25Actual || 0), 0);
    expect(actualSum).toBe(780000);
    expect(byCategory['Payroll & Benefits'].fy26).toBe(Math.round(456000 * (780000 / 738000)));
    expect(byCategory['IT & Technology'].budget).toBe(78000);
  });
});
