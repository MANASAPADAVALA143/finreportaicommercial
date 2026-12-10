export function presentAmount(value: unknown): number | null {
  if (value === null || value === undefined || value === '') return null;
  const n = Number(value);
  return Number.isFinite(n) ? n : null;
}

export function formatFpaAmount(amount: number | null | undefined, currency?: string | null): string {
  if (amount === null || amount === undefined || !Number.isFinite(Number(amount))) return 'Unavailable';
  const code = String(currency || '').trim().toUpperCase();
  const value = Number(amount);
  const formatted = value.toLocaleString('en-US', { maximumFractionDigits: 2 });
  if (code === 'INR') return `INR ${formatted}`;
  if (code) return `${code} ${formatted}`;
  return `${formatted} (currency unavailable)`;
}

export function describeFpaSource(payload: any): string {
  if (!payload || typeof payload !== 'object') return 'Source unavailable';
  const kind = String(payload.sourceKind || '').toLowerCase();
  const fileName = String(payload.fileName || payload.expenseSource || '');
  if (kind === 'master_pl' || fileName === 'master_upload') return 'Master P&L';
  if (kind === 'uploaded' || kind === 'module_upload') return 'Uploaded data';
  if (kind === 'gl') return 'GL';
  if (kind === 'assumption') return 'Module assumptions';
  if (kind === 'demo' || kind === 'sample') return 'Demo data';
  if (fileName) return `Uploaded data (${fileName})`;
  return 'Uploaded data';
}

export function describeFpaPeriod(payload: any): string {
  const period = payload?.period || payload?.fiscalYear || payload?.fiscal_year;
  if (period) return `${period} · annual total`;
  return 'Annual total · not a period-specific figure';
}

export function scenarioBaseFromSource(data: {
  totalRevenue?: unknown;
  cashAndEquivalents?: unknown;
  currency?: unknown;
} | null): {
  revenue: number;
  cash: number | null;
  currency: string | null;
  assumptionDefaults: boolean;
} {
  if (!data || presentAmount(data.totalRevenue) === null) {
    return { revenue: 40, cash: 8, currency: null, assumptionDefaults: true };
  }
  return {
    revenue: presentAmount(data.totalRevenue) as number,
    cash: presentAmount(data.cashAndEquivalents),
    currency: data.currency ? String(data.currency).toUpperCase() : null,
    assumptionDefaults: false,
  };
}

export function formatScenarioAmount(
  value: number,
  currency: string | null,
  kind: 'assumption' | 'simulated' | 'actual',
): string {
  const label = kind === 'assumption' ? 'Assumption' : kind === 'actual' ? 'Actual' : 'Simulated';
  return `${label} ${formatFpaAmount(value, currency)}`;
}

export function writeFpaSharedRecord(
  key: string,
  payload: object,
  meta: {
    sourceKind: string;
    sourceLabel: string;
    writer: string;
    mode: 'explicit' | 'fill-if-empty';
    period?: string;
  },
): boolean {
  if (typeof localStorage === 'undefined') return false;
  const existing = localStorage.getItem(key);
  if (meta.mode === 'fill-if-empty' && existing) return false;
  if (existing) localStorage.setItem(`${key}__previous`, existing);
  localStorage.setItem(
    key,
    JSON.stringify({
      ...(payload as Record<string, unknown>),
      sourceKind: meta.sourceKind,
      sourceLabel: meta.sourceLabel,
      writtenBy: meta.writer,
      writtenAt: new Date().toISOString(),
      period: meta.period || ((payload as { period?: string }).period) || 'Annual total',
    }),
  );
  return true;
}
