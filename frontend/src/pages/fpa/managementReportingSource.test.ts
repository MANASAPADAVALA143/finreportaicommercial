import { describe, expect, it } from 'vitest';
import {
  DEMO_DATA_NOTICE,
  classifyManagementReportingSource,
  flashMetricsFromUploads,
  sourceLabel,
} from './managementReportingSource';

describe('classifyManagementReportingSource', () => {
  it('marks missing uploads as sample/mock, not actual results', () => {
    const source = classifyManagementReportingSource({ actual: null, budget: null });
    expect(source.kind).toBe('missing');
    expect(source.usingSampleBoardPack).toBe(true);
    expect(source.usingSampleFlashReport).toBe(true);
    expect(source.hasActual).toBe(false);
    expect(source.hasBudget).toBe(false);
    expect(DEMO_DATA_NOTICE).toBe('DEMO DATA — NOT ACTUAL FINANCIAL RESULTS');
    expect(sourceLabel(source.kind, 'sample')).toBe('Sample/mock data');
    expect(sourceLabel(source.kind, 'actual')).toContain('missing');
  });

  it('marks complete uploaded actual and budget as uploaded data', () => {
    const source = classifyManagementReportingSource({
      actual: { totalRevenue: 100 },
      budget: { totalRevenue: 120 },
      forecast: { totalRevenue: 110 },
    });
    expect(source.kind).toBe('uploaded');
    expect(source.usingSampleBoardPack).toBe(false);
    expect(source.usingSampleFlashReport).toBe(false);
    expect(source.hasActual).toBe(true);
    expect(source.hasBudget).toBe(true);
    expect(source.hasForecast).toBe(true);
    expect(sourceLabel(source.kind, 'actual')).toBe('Actual uploaded financial data');
    expect(sourceLabel(source.kind, 'budget')).toBe('Budget data');
  });

  it('treats partial uploads as incomplete and does not claim actual board-pack results', () => {
    const actualOnly = classifyManagementReportingSource({
      actual: { totalRevenue: 100 },
      budget: null,
    });
    expect(actualOnly.kind).toBe('partial');
    expect(actualOnly.hasActual).toBe(true);
    expect(actualOnly.hasBudget).toBe(false);
    expect(actualOnly.usingSampleBoardPack).toBe(true);

    const budgetOnly = classifyManagementReportingSource({
      actual: null,
      budget: { totalRevenue: 120 },
    });
    expect(budgetOnly.kind).toBe('partial');
    expect(budgetOnly.hasActual).toBe(false);
    expect(budgetOnly.hasBudget).toBe(true);
    expect(budgetOnly.usingSampleBoardPack).toBe(true);
  });
});

describe('flashMetricsFromUploads', () => {
  it('returns null when actual or budget uploads are missing', () => {
    expect(flashMetricsFromUploads(null, { totalRevenue: 1 })).toBeNull();
    expect(flashMetricsFromUploads({ totalRevenue: 1 }, null)).toBeNull();
  });

  it('builds flash metrics from uploaded actual and budget totals', () => {
    const metrics = flashMetricsFromUploads(
      { totalRevenue: 80, costOfGoodsSold: 20, totalOperatingExpenses: 10, cashAndEquivalents: 5 },
      { totalRevenue: 100, costOfGoodsSold: 25, totalOperatingExpenses: 12, cashAndEquivalents: 8 },
    );
    expect(metrics).not.toBeNull();
    expect(metrics?.[0]).toMatchObject({ label: 'Revenue', actual: 80, budget: 100, variance: -20 });
  });
});
