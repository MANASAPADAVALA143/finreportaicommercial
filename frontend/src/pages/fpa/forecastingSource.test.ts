import { describe, expect, it } from 'vitest';
import {
  DEMO_FORECAST_NOTICE,
  classifyForecastSource,
  displayForecastAmount,
  expenseDepartmentName,
  forecastSourceLabel,
  forecastYoY,
  isBackendGeneratedForecastInput,
  revenueRowsFromUploadedForecast,
  shouldPublishForecast,
} from './forecastingSource';

describe('classifyForecastSource', () => {
  it('marks missing forecast inputs as sample/mock, not a live company projection', () => {
    const source = classifyForecastSource({ actual: null, budget: null, forecast: null });
    expect(source.kind).toBe('missing');
    expect(source.usingSampleRevenue).toBe(true);
    expect(source.usingSampleExpenses).toBe(true);
    expect(source.usingSampleCashFlow).toBe(true);
    expect(source.companyForecast).toBe(false);
    expect(shouldPublishForecast(source)).toBe(false);
    expect(DEMO_FORECAST_NOTICE).toBe('DEMO DATA — NOT ACTUAL FINANCIAL RESULTS');
    expect(forecastSourceLabel(source, 'revenue')).toContain('Sample/mock');
    expect(forecastSourceLabel(source, 'revenue')).toContain('not a live company projection');
    expect(forecastSourceLabel(source, 'revenue')).not.toBe('Uploaded company forecast');
    expect(forecastSourceLabel(source, 'sample')).toBe('Sample/mock forecast');
  });

  it('marks complete uploaded actual and budget as a real uploaded company forecast', () => {
    const source = classifyForecastSource({
      actual: { totalRevenue: 100, fileName: 'actual.xlsx' },
      budget: { totalRevenue: 120, fileName: 'budget.xlsx' },
    });
    expect(source.kind).toBe('uploaded');
    expect(source.companyForecast).toBe(true);
    expect(source.usingSampleRevenue).toBe(false);
    expect(source.usingSampleExpenses).toBe(false);
    expect(source.usingSampleCashFlow).toBe(true);
    expect(shouldPublishForecast(source)).toBe(true);
    expect(forecastSourceLabel(source, 'revenue')).toBe('Uploaded company forecast');
    expect(forecastSourceLabel(source, 'expense')).toBe('Uploaded company expense forecast');
    expect(forecastSourceLabel(source, 'cash')).toContain('not a company projection');
  });

  it('marks backend master P&L data as a backend-generated forecast', () => {
    const actual = {
      totalRevenue: 200,
      lineItems: [{ accountType: 'income', monthlyActuals: { jan: 10 }, account: 'Revenue' }],
    };
    expect(isBackendGeneratedForecastInput({ actual, scenarioFileName: 'master_upload' })).toBe(true);
    const source = classifyForecastSource({
      actual,
      budget: { totalRevenue: 220, lineItems: actual.lineItems },
      backendGenerated: true,
    });
    expect(source.kind).toBe('backend');
    expect(source.backendGenerated).toBe(true);
    expect(source.usingSampleRevenue).toBe(false);
    expect(forecastSourceLabel(source, 'revenue')).toBe('Backend-generated forecast from master P&L');
  });

  it('treats partial actual-only or budget-only inputs as partial company forecasts', () => {
    const actualOnly = classifyForecastSource({
      actual: { totalRevenue: 100 },
      budget: null,
    });
    expect(actualOnly.kind).toBe('partial');
    expect(actualOnly.hasActual).toBe(true);
    expect(actualOnly.hasBudget).toBe(false);
    expect(actualOnly.usingSampleRevenue).toBe(false);
    expect(actualOnly.companyForecast).toBe(true);
    expect(forecastSourceLabel(actualOnly, 'revenue')).toContain('Partial');

    const budgetOnly = classifyForecastSource({
      actual: null,
      budget: { totalRevenue: 120 },
    });
    expect(budgetOnly.kind).toBe('partial');
    expect(budgetOnly.hasActual).toBe(false);
    expect(budgetOnly.hasBudget).toBe(true);
    expect(budgetOnly.usingSampleRevenue).toBe(false);
  });

  it('uses an uploaded forecast series when actual and budget are missing, and keeps expenses labelled sample', () => {
    const forecast = {
      months: ['Jan', 'Feb'],
      domesticRevenue: [10, 20],
      exportRevenue: [1, 2],
      serviceRevenue: [3, 4],
    };
    const rows = revenueRowsFromUploadedForecast(forecast);
    expect(rows).toHaveLength(2);
    expect(rows?.[0]).toMatchObject({ month: 'Jan', forecast: 14, method: 'uploaded' });

    const source = classifyForecastSource({
      actual: null,
      budget: null,
      forecast,
    });
    expect(source.kind).toBe('partial');
    expect(source.hasUploadedForecastSeries).toBe(true);
    expect(source.usingSampleRevenue).toBe(false);
    expect(source.usingSampleExpenses).toBe(true);
    expect(forecastSourceLabel(source, 'revenue')).toBe('Uploaded forecast');
    expect(forecastSourceLabel(source, 'expense')).toContain('Sample/mock');
  });
});

describe('forecast display helpers', () => {
  it('reads department or category names and ignores missing amounts', () => {
    expect(expenseDepartmentName({ department: 'Payroll' })).toBe('Payroll');
    expect(expenseDepartmentName({ category: 'Cost of Goods Sold' })).toBe('Cost of Goods Sold');
    expect(displayForecastAmount(undefined)).toBeNull();
    expect(displayForecastAmount(12)).toBe(12);
  });

  it('computes year-on-year change only when prior-year figures exist', () => {
    expect(forecastYoY([{ forecast: 110, lastYear: 100 }])).toBeCloseTo(10);
    expect(forecastYoY([{ forecast: 110, lastYear: 0 }])).toBeNull();
    expect(forecastYoY([])).toBeNull();
  });
});
