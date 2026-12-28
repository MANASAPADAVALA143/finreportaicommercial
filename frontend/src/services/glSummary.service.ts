/** UAE GL summary for FP&A — GET /api/integration/gl-summary */

import { backendOrigin } from '../utils/backendOrigin';
import { getStoredAccessToken, workspaceHeaders } from '../utils/workspaceHeaders';

export interface GLSummary {
  has_data: boolean;
  je_count: number;
  currency: string;
  period: { start: string; end: string };
  revenue: number;
  cogs: number;
  gross_profit: number;
  opex: number;
  ebitda: number;
  other_income: number;
  net_profit: number;
  gross_margin: number;
  ebitda_margin: number;
  net_margin: number;
  assets: number;
  liabilities: number;
  equity: number;
  cash: number;
  trade_receivables: number;
  trade_payables: number;
}

function hdrs(): Record<string, string> {
  return workspaceHeaders(getStoredAccessToken());
}

/** `_workspaceId` is ignored: the backend scopes to the workspace in the request headers. */
export async function fetchGLSummary(
  companyId: string,
  _workspaceId: string | null,
  periodStart: string,
  periodEnd: string,
): Promise<GLSummary> {
  const params = new URLSearchParams({
    company_id: companyId,
    period_start: periodStart,
    period_end: periodEnd,
  });
  const base = import.meta.env.VITE_API_URL?.trim() || backendOrigin();
  const res = await fetch(`${base}/api/integration/gl-summary?${params}`, { headers: hdrs() });
  if (!res.ok) throw new Error('GL summary failed');
  return res.json();
}

export function getCurrentPeriod(): { start: string; end: string } {
  const now = new Date();
  const start = new Date(now.getFullYear(), now.getMonth(), 1);
  const end = new Date(now.getFullYear(), now.getMonth() + 1, 0);
  return {
    start: start.toISOString().split('T')[0],
    end: end.toISOString().split('T')[0],
  };
}

export interface BudgetLine {
  label: string;
  account_code: string | null;
  account_type: string | null;
  actual: number | null;
  budget: number | null;
  variance: number | null;
  variance_pct: number | null;
  favourable: boolean | null;
  ytd_actual: number | null;
  ytd_budget: number | null;
}

/** Uploaded budget against the posted ledger for one month. Empty when no budget was uploaded or the range is not one month. */
export async function fetchBudgetLines(companyId: string, start: string, end: string): Promise<BudgetLine[]> {
  if (start.slice(0, 7) !== end.slice(0, 7)) return [];
  const params = new URLSearchParams({ company_id: companyId, period: start.slice(0, 7) });
  const base = import.meta.env.VITE_API_URL?.trim() || backendOrigin();
  const res = await fetch(`${base}/api/uae/full/budget-vs-actual?${params}`, { headers: hdrs() });
  if (!res.ok) throw new Error('Budget could not be loaded');
  return (await res.json()).budget_lines ?? [];
}

/** Variance rows from real budgets only. A line without both an actual and a budget is left out, never estimated. */
export function budgetLinesToVarianceRows(lines: BudgetLine[]) {
  return lines.flatMap((l, i) => {
    if (l.actual === null || l.budget === null) return [];
    const variance = l.variance ?? l.actual - l.budget;
    const pct = l.variance_pct ?? 0;
    const ytdActual = l.ytd_actual ?? l.actual;
    const ytdBudget = l.ytd_budget ?? l.budget;
    const size = Math.abs(pct);
    return [{
      id: `gl-${l.account_code ?? i}`,
      category: l.label,
      isHeader: false,
      actual: l.actual,
      budget: l.budget,
      variance,
      variancePct: pct,
      favorable: l.favourable ?? true,
      ytdActual,
      ytdBudget,
      ytdVariance: ytdActual - ytdBudget,
      ytdVariancePct: ytdBudget ? ((ytdActual - ytdBudget) / ytdBudget) * 100 : 0,
      hasChildren: false,
      isExpanded: false,
      threshold: size > 10 ? ('critical' as const) : size >= 5 ? ('warning' as const) : ('ok' as const),
      level: 0,
      department: 'All Depts',
      owner: 'CFO',
      trend: [],
      accountType: ['income', 'revenue'].includes((l.account_type ?? '').toLowerCase()) ? ('income' as const) : ('expense' as const),
    }];
  });
}

/** KPIs from the ledger. The ledger holds no targets, so none is given and no KPI is rated good or bad. */
export function glSummaryToKPIs(summary: GLSummary) {
  const fmt = (n: number) => n;
  return {
    revenueKPIs: [{
      id: 'total-revenue',
      name: 'Total Revenue',
      value: fmt(summary.revenue),
      unit: 'currency' as const,
      source: 'UAE GL',
    }],
    profitabilityKPIs: [
      {
        id: 'gross-margin',
        name: 'Gross Margin %',
        value: summary.gross_margin,
        unit: 'percentage' as const,
        source: 'UAE GL',
      },
      {
        id: 'ebitda-margin',
        name: 'EBITDA Margin %',
        value: summary.ebitda_margin,
        unit: 'percentage' as const,
        source: 'UAE GL',
      },
      {
        id: 'net-profit',
        name: 'Net Profit',
        value: fmt(summary.net_profit),
        unit: 'currency' as const,
        source: 'UAE GL',
      },
    ],
    liquidityKPIs: [{
      id: 'cash',
      name: 'Cash Balance',
      value: fmt(summary.cash),
      unit: 'currency' as const,
      source: 'UAE GL',
    }],
    efficiencyKPIs: [],
  };
}
