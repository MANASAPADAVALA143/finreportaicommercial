export const DEMO_FORECAST_NOTICE = 'DEMO DATA — NOT ACTUAL FINANCIAL RESULTS';

export type ForecastSourceKind = 'backend' | 'uploaded' | 'partial' | 'missing';

export type ForecastSource = {
  kind: ForecastSourceKind;
  hasActual: boolean;
  hasBudget: boolean;
  hasForecastUpload: boolean;
  hasUploadedForecastSeries: boolean;
  backendGenerated: boolean;
  usingSampleRevenue: boolean;
  usingSampleExpenses: boolean;
  usingSampleCashFlow: boolean;
  usingSampleHeadcount: boolean;
  companyForecast: boolean;
};

function hasRecord(value: unknown): boolean {
  return Boolean(value) && typeof value === 'object';
}

export function hasCompanyForecastInputs(value: unknown): boolean {
  if (!hasRecord(value)) return false;
  const data = value as Record<string, unknown>;
  if (Number(data.totalRevenue) > 0 || Number(data.totalExpenses) > 0 || Number(data.cashAndEquivalents) > 0) {
    return true;
  }
  if (Array.isArray(data.lineItems) && data.lineItems.length > 0) return true;
  return Boolean(data.fileName);
}

export function isBackendGeneratedForecastInput(input: {
  actual?: unknown;
  budget?: unknown;
  scenarioFileName?: string | null;
  syncedFromApi?: boolean;
}): boolean {
  if (input.syncedFromApi) return true;
  if (input.scenarioFileName === 'master_upload') return true;
  const actual = hasRecord(input.actual) ? (input.actual as { lineItems?: unknown }) : null;
  const budget = hasRecord(input.budget) ? (input.budget as { lineItems?: unknown }) : null;
  const items = (Array.isArray(actual?.lineItems) ? actual?.lineItems : null)
    || (Array.isArray(budget?.lineItems) ? budget?.lineItems : null);
  return Array.isArray(items) && items.some((row) => {
    if (!row || typeof row !== 'object') return false;
    const item = row as Record<string, unknown>;
    return Boolean(item.monthlyActuals) && Boolean(item.accountType);
  });
}

export function revenueRowsFromUploadedForecast(forecast: unknown): Array<Record<string, unknown>> | null {
  if (!forecast) return null;
  if (Array.isArray(forecast) && forecast.length > 0 && typeof forecast[0] === 'object' && forecast[0]) {
    return forecast as Array<Record<string, unknown>>;
  }
  if (!hasRecord(forecast)) return null;
  const data = forecast as Record<string, unknown>;

  if (Array.isArray(data.months) && Array.isArray(data.domesticRevenue)) {
    return data.months.map((month, index) => {
      const domestic = Number((data.domesticRevenue as unknown[])[index] || 0);
      const exported = Array.isArray(data.exportRevenue) ? Number(data.exportRevenue[index] || 0) : 0;
      const service = Array.isArray(data.serviceRevenue) ? Number(data.serviceRevenue[index] || 0) : 0;
      const amount = domestic + exported + service;
      return {
        month: String(month),
        actual: amount,
        forecast: amount,
        budget: amount,
        lastYear: 0,
        variance_vs_budget: 0,
        variance_vs_ly: 0,
        isActual: false,
        method: 'uploaded',
      };
    });
  }

  if (Array.isArray(data.revenue) && data.revenue.length > 0) {
    return data.revenue as Array<Record<string, unknown>>;
  }

  return null;
}

export function classifyForecastSource(input: {
  actual: unknown;
  budget: unknown;
  forecast?: unknown;
  departments?: unknown;
  backendGenerated?: boolean;
}): ForecastSource {
  const hasActual = hasCompanyForecastInputs(input.actual);
  const hasBudget = hasCompanyForecastInputs(input.budget);
  const uploadedSeries = revenueRowsFromUploadedForecast(input.forecast);
  const hasUploadedForecastSeries = Boolean(uploadedSeries && uploadedSeries.length > 0);
  const hasForecastUpload = hasUploadedForecastSeries || hasRecord(input.forecast);
  const backendGenerated = Boolean(input.backendGenerated) && (hasActual || hasBudget);
  const hasDepartments = hasRecord(input.departments);

  if (hasActual && hasBudget) {
    return {
      kind: backendGenerated ? 'backend' : 'uploaded',
      hasActual,
      hasBudget,
      hasForecastUpload,
      hasUploadedForecastSeries,
      backendGenerated,
      usingSampleRevenue: false,
      usingSampleExpenses: false,
      usingSampleCashFlow: true,
      usingSampleHeadcount: !hasDepartments,
      companyForecast: true,
    };
  }

  if (hasActual || hasBudget) {
    return {
      kind: 'partial',
      hasActual,
      hasBudget,
      hasForecastUpload,
      hasUploadedForecastSeries,
      backendGenerated,
      usingSampleRevenue: false,
      usingSampleExpenses: false,
      usingSampleCashFlow: true,
      usingSampleHeadcount: !hasDepartments,
      companyForecast: true,
    };
  }

  if (hasUploadedForecastSeries) {
    return {
      kind: 'partial',
      hasActual,
      hasBudget,
      hasForecastUpload,
      hasUploadedForecastSeries,
      backendGenerated: false,
      usingSampleRevenue: false,
      usingSampleExpenses: true,
      usingSampleCashFlow: true,
      usingSampleHeadcount: !hasDepartments,
      companyForecast: true,
    };
  }

  return {
    kind: 'missing',
    hasActual,
    hasBudget,
    hasForecastUpload,
    hasUploadedForecastSeries,
    backendGenerated: false,
    usingSampleRevenue: true,
    usingSampleExpenses: true,
    usingSampleCashFlow: true,
    usingSampleHeadcount: true,
    companyForecast: false,
  };
}

export function forecastSourceLabel(
  source: ForecastSource,
  field: 'revenue' | 'expense' | 'cash' | 'headcount' | 'sample',
): string {
  if (field === 'sample') return 'Sample/mock forecast';
  if (field === 'cash') return 'Sample/mock cash flow — not a company projection';
  if (field === 'headcount') {
    return source.usingSampleHeadcount
      ? 'Sample/mock headcount — not a company projection'
      : 'Uploaded department data';
  }
  if (field === 'revenue') {
    if (source.usingSampleRevenue) return 'Sample/mock revenue forecast — not a live company projection';
    if (source.hasUploadedForecastSeries && !source.hasActual && !source.hasBudget) {
      return 'Uploaded forecast';
    }
    if (source.kind === 'backend') return 'Backend-generated forecast from master P&L';
    if (source.kind === 'partial') return 'Partial company forecast from available uploads';
    return 'Uploaded company forecast';
  }
  if (source.usingSampleExpenses) return 'Sample/mock expense forecast — not a live company projection';
  if (source.kind === 'backend') return 'Backend-generated expense forecast from master P&L';
  if (source.kind === 'partial') return 'Partial company expense forecast from available uploads';
  return 'Uploaded company expense forecast';
}

export function expenseDepartmentName(row: { department?: unknown; category?: unknown } | null | undefined): string {
  const name = row?.department || row?.category;
  return name ? String(name) : '—';
}

export function displayForecastAmount(value: unknown): number | null {
  if (value === null || value === undefined || value === '') return null;
  const n = Number(value);
  return Number.isFinite(n) ? n : null;
}

export function forecastYoY(rows: Array<{ forecast?: unknown; lastYear?: unknown }> | null | undefined): number | null {
  if (!Array.isArray(rows) || rows.length === 0) return null;
  const current = rows.reduce((sum, row) => sum + (Number(row.forecast) || 0), 0);
  const prior = rows.reduce((sum, row) => sum + (Number(row.lastYear) || 0), 0);
  if (!(prior > 0)) return null;
  return ((current - prior) / prior) * 100;
}

export function shouldPublishForecast(source: ForecastSource): boolean {
  return source.companyForecast && !source.usingSampleRevenue;
}
