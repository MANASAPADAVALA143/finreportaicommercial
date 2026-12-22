/**
 * CFO Budget vs Actual — compare FP&A uploaded budgets against live GL actuals.
 * Calls GET /api/uae/full/budget-vs-actual
 *
 * Sign convention (income statement perspective):
 *   Revenue / Gross Profit / EBITDA / Net Profit — Favourable = Actual > Budget (positive variance)
 *   COGS / OPEX — Favourable = Actual < Budget (negative variance, i.e. spent less)
 */
import { useCallback, useEffect, useState } from 'react';
import { format } from 'date-fns';
import {
  RefreshCw, TrendingUp, TrendingDown, Minus,
  AlertCircle, CheckCircle2, Info,
} from 'lucide-react';
import { joinApiUrl } from '../../utils/backendOrigin';
import { workspaceHeaders } from '../../utils/workspaceHeaders';
import { useCompany } from '../../context/CompanyContext';
import { useWorkspace } from '../../context/WorkspaceContext';

// ── API types ─────────────────────────────────────────────────────────────────

interface BudgetLine {
  label: string;
  account_code: string | null;
  account_type: string | null;
  section: string;
  /** false when the budget row has no account code that exists in the chart of accounts */
  gl_matched: boolean;
  budget_set: boolean;
  actual: number | null;
  budget: number | null;
  variance: number | null;
  variance_pct: number | null;
  favourable: boolean | null;
  ytd_actual: number | null;
  ytd_budget: number | null;
}

interface GlActualsSummary {
  revenue: number;
  cogs: number;
  gross_profit: number;
  opex: number;
  ebitda: number;
  net_profit: number;
}

interface BvaResponse {
  period: string;
  as_of: string;
  tenant_id: string;
  company_id: string | null;
  has_budget: boolean;
  has_live_data: boolean;
  gl_actuals_summary: GlActualsSummary;
  budget_lines: BudgetLine[];
  unbudgeted_actuals?: { account_code: string; label: string; actual: number; ytd_actual: number }[];
  source: { actuals: string; budget: string };
  note: string;
}

// ── Helpers ───────────────────────────────────────────────────────────────────

const COST_LABELS = new Set(['cogs', 'opex']);

/** Summary KPIs only: COGS and OPEX are costs, so lower is favourable. */
function isCostLabel(label: string) {
  return COST_LABELS.has(label.toLowerCase());
}

function fmtAED(n: number, showSign = false) {
  const abs = `AED ${Math.abs(n).toLocaleString('en-AE', { minimumFractionDigits: 0, maximumFractionDigits: 0 })}`;
  if (!showSign) return n < 0 ? `−${abs}` : abs;   // losses must keep their minus sign
  return n >= 0 ? `+${abs}` : `−${abs}`;
}

function fmtPct(n: number, showSign = false) {
  const s = `${Math.abs(n).toFixed(1)}%`;
  if (!showSign) return s;
  return n >= 0 ? `+${s}` : `−${s}`;
}

function currentMonthDefault() {
  return format(new Date(), 'yyyy-MM');
}

// ── Sub-components ────────────────────────────────────────────────────────────

function money(n: number | null, showSign = false) {
  return n === null ? '—' : fmtAED(n, showSign);
}

function favColor(fav: boolean | null) {
  return fav === true ? 'text-emerald-600' : fav === false ? 'text-rose-500' : 'text-gray-500';
}

function VarianceBadge({ line }: { line: BudgetLine }) {
  if (line.variance === null || line.variance_pct === null || line.variance === 0)
    return <span className="text-gray-400 text-xs">—</span>;
  const fav = line.favourable;
  const Icon = fav === true ? TrendingUp : fav === false ? TrendingDown : Minus;
  return (
    <span className={`flex items-center justify-end gap-1 text-xs font-medium ${favColor(fav)}`}>
      <Icon size={12} />
      {fmtPct(line.variance_pct, true)}
    </span>
  );
}

function FavTag({ line }: { line: BudgetLine }) {
  if (!line.gl_matched)
    return <span className="text-xs bg-yellow-50 text-yellow-700 px-1.5 py-0.5 rounded">No GL account</span>;
  if (!line.budget_set)
    return <span className="text-xs bg-gray-100 text-gray-500 px-1.5 py-0.5 rounded">No budget</span>;
  if (line.favourable === null) return <span className="text-gray-400 text-xs">On budget</span>;
  return line.favourable
    ? <span className="text-xs bg-emerald-50 text-emerald-700 px-1.5 py-0.5 rounded font-medium">Favourable</span>
    : <span className="text-xs bg-rose-50 text-rose-600 px-1.5 py-0.5 rounded font-medium">Unfavourable</span>;
}

function SummaryKpi({ label, actual, budget }: { label: string; actual: number; budget: number | null }) {
  const hasBudget = budget !== null;
  const variance = hasBudget ? actual - (budget as number) : 0;
  const isCost = isCostLabel(label);
  const fav = variance === 0 ? null : (isCost ? variance < 0 : variance > 0);
  return (
    <div className="bg-white rounded-lg border border-gray-200 p-4 flex flex-col gap-1 min-w-[140px]">
      <span className="text-xs text-gray-500 font-medium uppercase tracking-wide">{label}</span>
      <span className="text-lg font-semibold text-gray-900">{fmtAED(actual)}</span>
      {hasBudget && <span className="text-xs text-gray-400">Budget {fmtAED(budget as number)}</span>}
      {hasBudget && budget !== 0 && (
        <span className={`text-xs font-medium ${fav === true ? 'text-emerald-600' : fav === false ? 'text-rose-500' : 'text-gray-400'}`}>
          {fmtAED(variance, true)} ({fmtPct((variance / (budget as number)) * 100, true)})
        </span>
      )}
    </div>
  );
}

// ── Main component ────────────────────────────────────────────────────────────

export default function CFOBudgetVsActual() {
  const { activeCompanyId: companyId } = useCompany();
  const { activeWorkspace } = useWorkspace();
  const workspaceId = activeWorkspace?.id ?? null;

  const [period, setPeriod] = useState(currentMonthDefault());
  const [data, setData] = useState<BvaResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const params = new URLSearchParams({ period });
      if (companyId) params.set('company_id', companyId);
      if (workspaceId) params.set('workspace_id', workspaceId);
      const res = await fetch(joinApiUrl(`/api/uae/full/budget-vs-actual?${params}`), {
        headers: workspaceHeaders(),
        credentials: 'include',
      });
      if (!res.ok) {
        const j = await res.json().catch(() => ({}));
        throw new Error(j.detail || `HTTP ${res.status}`);
      }
      setData(await res.json());
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Failed to load');
    } finally {
      setLoading(false);
    }
  }, [period, companyId, workspaceId]);

  useEffect(() => { load(); }, [load]);

  // ── render helpers ──────────────────────────────────────────────────────────

  function renderNoBudget() {
    return (
      <div className="mt-6 rounded-lg border border-yellow-200 bg-yellow-50 p-6 flex items-start gap-3">
        <Info className="text-yellow-500 mt-0.5 shrink-0" size={18} />
        <div>
          <p className="text-sm font-semibold text-yellow-800">No budget data loaded</p>
          <p className="text-sm text-yellow-700 mt-1">{data?.note}</p>
          {data?.has_live_data && (
            <p className="text-xs text-yellow-600 mt-2">
              Live GL actuals are available. Upload a budget via the FP&A module to see variance analysis.
            </p>
          )}
        </div>
      </div>
    );
  }

  function renderNoData() {
    return (
      <div className="mt-6 rounded-lg border border-gray-200 bg-gray-50 p-6 text-center text-sm text-gray-500">
        No live GL data found for this tenant/company and period.
      </div>
    );
  }

  function renderTable(lines: BudgetLine[]) {
    if (lines.length === 0) return null;
    return (
      <div className="overflow-x-auto rounded-lg border border-gray-200">
        <table className="w-full text-sm">
          <thead className="bg-gray-50 text-xs text-gray-500 uppercase tracking-wide">
            <tr>
              <th className="text-left px-4 py-3 font-medium">Account</th>
              <th className="text-right px-4 py-3 font-medium">Actual (GL)</th>
              <th className="text-right px-4 py-3 font-medium">Budget</th>
              <th className="text-right px-4 py-3 font-medium">Variance</th>
              <th className="text-right px-4 py-3 font-medium">Var %</th>
              <th className="text-right px-4 py-3 font-medium">YTD Actual</th>
              <th className="text-right px-4 py-3 font-medium">YTD Budget</th>
              <th className="text-center px-4 py-3 font-medium">Status</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-gray-100">
            {lines.map((line, i) => {
              const ytdVar = line.ytd_actual !== null && line.ytd_budget !== null ? line.ytd_actual - line.ytd_budget : null;
              const isIncome = ['income', 'revenue'].includes((line.account_type || '').toLowerCase());
              const ytdFav = ytdVar === null || ytdVar === 0 ? null : (isIncome ? ytdVar > 0 : ytdVar < 0);
              return (
                <tr key={i} className="hover:bg-gray-50">
                  <td className="px-4 py-3 font-medium text-gray-800">
                    {line.label}
                    {line.account_code && <span className="ml-2 text-xs text-gray-400">{line.account_code}</span>}
                  </td>
                  <td className="px-4 py-3 text-right tabular-nums text-gray-900">{money(line.actual)}</td>
                  <td className="px-4 py-3 text-right tabular-nums text-gray-500">
                    {line.budget_set ? money(line.budget) : <span className="text-xs text-gray-400 italic">Not set</span>}
                  </td>
                  <td className={`px-4 py-3 text-right tabular-nums font-medium ${favColor(line.favourable)}`}>
                    {money(line.variance, true)}
                  </td>
                  <td className="px-4 py-3 text-right"><VarianceBadge line={line} /></td>
                  <td className="px-4 py-3 text-right tabular-nums text-gray-700">{money(line.ytd_actual)}</td>
                  <td className="px-4 py-3 text-right tabular-nums text-gray-500">{money(line.ytd_budget)}</td>
                  <td className={`px-4 py-3 text-center`} title={ytdVar === null ? undefined : `YTD variance ${fmtAED(ytdVar, true)}`}>
                    <FavTag line={line} />
                    {ytdFav !== null && (
                      <span className={`block text-[10px] mt-0.5 ${favColor(ytdFav)}`}>YTD {fmtAED(ytdVar as number, true)}</span>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    );
  }

  // ── main render ─────────────────────────────────────────────────────────────

  return (
    <div className="p-6 max-w-7xl mx-auto space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-gray-900">Budget vs Actual</h1>
          <p className="text-sm text-gray-500 mt-0.5">
            FP&A budget compared against live posted GL transactions
          </p>
        </div>
        <div className="flex items-center gap-2">
          <label className="text-xs text-gray-500 font-medium">Period</label>
          <input
            type="month"
            value={period}
            onChange={e => setPeriod(e.target.value)}
            className="border border-gray-200 rounded-md px-2 py-1.5 text-sm text-gray-800 bg-white focus:outline-none focus:ring-2 focus:ring-indigo-500"
          />
          <button
            onClick={load}
            disabled={loading}
            className="flex items-center gap-1.5 px-3 py-1.5 text-sm bg-indigo-600 text-white rounded-md hover:bg-indigo-700 disabled:opacity-50 transition-colors"
          >
            <RefreshCw size={14} className={loading ? 'animate-spin' : ''} />
            Refresh
          </button>
        </div>
      </div>

      {/* Error */}
      {error && (
        <div className="rounded-lg border border-rose-200 bg-rose-50 p-4 flex items-start gap-2 text-sm text-rose-700">
          <AlertCircle size={16} className="mt-0.5 shrink-0" />
          {error}
        </div>
      )}

      {/* Loading skeleton */}
      {loading && !data && (
        <div className="space-y-3">
          {[1, 2, 3].map(i => (
            <div key={i} className="h-10 bg-gray-100 rounded-lg animate-pulse" />
          ))}
        </div>
      )}

      {/* Data */}
      {data && !loading && (
        <>
          {/* Meta strip */}
          <div className="flex flex-wrap items-center gap-3 text-xs text-gray-500">
            <span className="flex items-center gap-1">
              {data.has_live_data
                ? <CheckCircle2 size={12} className="text-emerald-500" />
                : <AlertCircle size={12} className="text-yellow-400" />}
              Actuals: <strong className="text-gray-700">{data.source.actuals}</strong>
            </span>
            <span>·</span>
            <span>Budget: <strong className="text-gray-700">{data.has_budget ? 'FP&A upload' : 'None'}</strong></span>
            <span>·</span>
            <span>As of <strong className="text-gray-700">{data.as_of}</strong></span>
            <span>·</span>
            <span>Period <strong className="text-gray-700">{data.period}</strong></span>
          </div>

          {/* No live data */}
          {!data.has_live_data && renderNoData()}

          {/* GL actuals summary KPIs (always shown when has_live_data) */}
          {data.has_live_data && (
            <div className="flex flex-wrap gap-3">
              {Object.entries(data.gl_actuals_summary).map(([k, v]) => {
                const budgetLine = data.budget_lines.find(l => l.label.toLowerCase() === k.replace(/_/g, ' '));
                return (
                  <SummaryKpi
                    key={k}
                    label={k.replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase())}
                    actual={v as number}
                    budget={budgetLine?.budget ?? null}
                  />
                );
              })}
            </div>
          )}

          {/* No budget — info panel */}
          {!data.has_budget && renderNoBudget()}

          {/* Budget lines table */}
          {data.has_budget && data.budget_lines.length > 0 && (
            <div className="space-y-2">
              <h2 className="text-sm font-semibold text-gray-700">
                Line-by-line variance — {data.period}
              </h2>
              {renderTable(data.budget_lines)}
              <p className="text-xs text-gray-400 mt-1">
                Actuals = posted GL transactions matched by account code. Variance = Actual − Budget. Income: above budget is favourable; expenses: below budget is favourable. Budget: latest FP&A upload.
              </p>
            </div>
          )}


          {(data.unbudgeted_actuals?.length ?? 0) > 0 && (
            <div className="rounded-lg border border-gray-200 bg-white p-4">
              <h2 className="text-sm font-semibold text-gray-700 mb-2">Actuals with no budget line</h2>
              {data.unbudgeted_actuals!.map(u => (
                <div key={u.account_code} className="flex justify-between gap-4 py-1 text-sm border-b border-gray-100">
                  <span className="text-gray-700">{u.label} <span className="text-xs text-gray-400">{u.account_code}</span></span>
                  <span className="tabular-nums text-gray-900">{fmtAED(u.actual)} <span className="text-xs text-gray-400">YTD {fmtAED(u.ytd_actual)}</span></span>
                </div>
              ))}
            </div>
          )}
        </>
      )}
    </div>
  );
}
