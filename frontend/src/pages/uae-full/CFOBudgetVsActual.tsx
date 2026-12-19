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
  AlertCircle, CheckCircle2, Info, ChevronDown, ChevronRight,
} from 'lucide-react';
import { joinApiUrl } from '../../utils/backendOrigin';
import { workspaceHeaders } from '../../utils/workspaceHeaders';
import { useCompany } from '../../context/CompanyContext';
import { useWorkspace } from '../../context/WorkspaceContext';

// ── API types ─────────────────────────────────────────────────────────────────

interface BudgetLine {
  label: string;
  section: string;
  actual: number;
  budget: number;
  variance: number;
  variance_pct: number;
  /** "over" | "under" | "on_budget" */
  status: string;
  ytd_actual: number;
  ytd_budget: number;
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
  source: { actuals: string; budget: string };
  note: string;
}

// ── Helpers ───────────────────────────────────────────────────────────────────

const COST_LINES = new Set(['cogs', 'opex', 'cost of sales', 'operating expenses', 'expenses']);

function isCostLabel(label: string) {
  return COST_LINES.has(label.toLowerCase());
}

/** For cost lines, favourable means actual < budget (variance < 0). For income lines, favourable = variance > 0. */
function isFavourable(line: BudgetLine): boolean | null {
  if (line.variance === 0) return null;
  return isCostLabel(line.label) ? line.variance < 0 : line.variance > 0;
}

function fmtAED(n: number, showSign = false) {
  const abs = `AED ${Math.abs(n).toLocaleString('en-AE', { minimumFractionDigits: 0, maximumFractionDigits: 0 })}`;
  if (!showSign) return abs;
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

function VarianceBadge({ line }: { line: BudgetLine }) {
  const fav = isFavourable(line);
  if (line.variance === 0 || line.budget === 0)
    return <span className="text-gray-400 text-xs">—</span>;
  const color = fav === true ? 'text-emerald-600' : fav === false ? 'text-red-500' : 'text-gray-500';
  const Icon = fav === true ? TrendingUp : fav === false ? TrendingDown : Minus;
  return (
    <span className={`flex items-center gap-1 text-xs font-medium ${color}`}>
      <Icon size={12} />
      {fmtPct(line.variance_pct, true)}
    </span>
  );
}

function FavTag({ line }: { line: BudgetLine }) {
  const fav = isFavourable(line);
  if (fav === null) return <span className="text-gray-400 text-xs">On budget</span>;
  return fav
    ? <span className="text-xs bg-emerald-50 text-emerald-700 px-1.5 py-0.5 rounded font-medium">Favourable</span>
    : <span className="text-xs bg-red-50 text-red-600 px-1.5 py-0.5 rounded font-medium">Unfavourable</span>;
}

function SummaryKpi({ label, actual, budget }: { label: string; actual: number; budget: number }) {
  const variance = actual - budget;
  const isCost = isCostLabel(label);
  const fav = variance === 0 ? null : (isCost ? variance < 0 : variance > 0);
  return (
    <div className="bg-white rounded-lg border border-gray-200 p-4 flex flex-col gap-1 min-w-[140px]">
      <span className="text-xs text-gray-500 font-medium uppercase tracking-wide">{label}</span>
      <span className="text-lg font-semibold text-gray-900">{fmtAED(actual)}</span>
      <span className="text-xs text-gray-400">Budget {fmtAED(budget)}</span>
      {budget !== 0 && (
        <span className={`text-xs font-medium ${fav === true ? 'text-emerald-600' : fav === false ? 'text-red-500' : 'text-gray-400'}`}>
          {fmtAED(variance, true)} ({fmtPct((variance / budget) * 100, true)})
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
  const [expandedRows, setExpandedRows] = useState<Set<number>>(new Set());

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

  function toggleRow(i: number) {
    setExpandedRows(prev => {
      const next = new Set(prev);
      next.has(i) ? next.delete(i) : next.add(i);
      return next;
    });
  }

  // ── render helpers ──────────────────────────────────────────────────────────

  function renderNoBudget() {
    return (
      <div className="mt-6 rounded-lg border border-amber-200 bg-amber-50 p-6 flex items-start gap-3">
        <Info className="text-amber-500 mt-0.5 shrink-0" size={18} />
        <div>
          <p className="text-sm font-semibold text-amber-800">No budget data loaded</p>
          <p className="text-sm text-amber-700 mt-1">{data?.note}</p>
          {data?.has_live_data && (
            <p className="text-xs text-amber-600 mt-2">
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
              <th className="text-left px-4 py-3 font-medium">Line Item</th>
              <th className="text-right px-4 py-3 font-medium">Actual (Month)</th>
              <th className="text-right px-4 py-3 font-medium">Budget (Month)</th>
              <th className="text-right px-4 py-3 font-medium">Variance</th>
              <th className="text-right px-4 py-3 font-medium">Var %</th>
              <th className="text-right px-4 py-3 font-medium">YTD Actual</th>
              <th className="text-right px-4 py-3 font-medium">YTD Budget</th>
              <th className="text-center px-4 py-3 font-medium">Status</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-gray-100">
            {lines.map((line, i) => {
              const expanded = expandedRows.has(i);
              const ytdVariance = line.ytd_actual - line.ytd_budget;
              const isCost = isCostLabel(line.label);
              const varColor = line.variance === 0 ? 'text-gray-500'
                : (isCost ? line.variance < 0 : line.variance > 0)
                  ? 'text-emerald-600' : 'text-red-500';
              const ytdVarColor = ytdVariance === 0 ? 'text-gray-500'
                : (isCost ? ytdVariance < 0 : ytdVariance > 0)
                  ? 'text-emerald-600' : 'text-red-500';

              return (
                <>
                  <tr
                    key={i}
                    className="hover:bg-gray-50 cursor-pointer"
                    onClick={() => toggleRow(i)}
                  >
                    <td className="px-4 py-3 font-medium text-gray-800 flex items-center gap-2">
                      {expanded
                        ? <ChevronDown size={14} className="text-gray-400 shrink-0" />
                        : <ChevronRight size={14} className="text-gray-400 shrink-0" />}
                      {line.label}
                    </td>
                    <td className="px-4 py-3 text-right tabular-nums text-gray-900">{fmtAED(line.actual)}</td>
                    <td className="px-4 py-3 text-right tabular-nums text-gray-500">
                      {line.budget === 0
                        ? <span className="text-xs text-gray-400 italic">No budget</span>
                        : fmtAED(line.budget)}
                    </td>
                    <td className={`px-4 py-3 text-right tabular-nums font-medium ${varColor}`}>
                      {line.budget !== 0 ? fmtAED(line.variance, true) : '—'}
                    </td>
                    <td className="px-4 py-3 text-right">
                      <VarianceBadge line={line} />
                    </td>
                    <td className="px-4 py-3 text-right tabular-nums text-gray-700">{fmtAED(line.ytd_actual)}</td>
                    <td className={`px-4 py-3 text-right tabular-nums font-medium ${ytdVarColor}`}>
                      {fmtAED(line.ytd_budget !== 0 ? ytdVariance : line.ytd_actual, line.ytd_budget !== 0)}
                    </td>
                    <td className="px-4 py-3 text-center">
                      <FavTag line={line} />
                    </td>
                  </tr>
                  {expanded && (
                    <tr key={`${i}-detail`} className="bg-blue-50/40">
                      <td colSpan={8} className="px-6 py-3">
                        <div className="text-xs text-gray-600 grid grid-cols-2 md:grid-cols-4 gap-3">
                          <div>
                            <span className="font-medium text-gray-500 block">Monthly Actual</span>
                            <span className="text-gray-900">{fmtAED(line.actual)}</span>
                          </div>
                          <div>
                            <span className="font-medium text-gray-500 block">Monthly Budget</span>
                            <span className="text-gray-700">{line.budget === 0 ? 'Not set' : fmtAED(line.budget)}</span>
                          </div>
                          <div>
                            <span className="font-medium text-gray-500 block">YTD Actual</span>
                            <span className="text-gray-900">{fmtAED(line.ytd_actual)}</span>
                          </div>
                          <div>
                            <span className="font-medium text-gray-500 block">YTD Budget</span>
                            <span className="text-gray-700">{line.ytd_budget === 0 ? 'Not set' : fmtAED(line.ytd_budget)}</span>
                          </div>
                          <div>
                            <span className="font-medium text-gray-500 block">Actuals source</span>
                            <span className="text-blue-700 font-medium">Live GL (posted JEs)</span>
                          </div>
                          <div>
                            <span className="font-medium text-gray-500 block">Budget source</span>
                            <span className="text-gray-700">{line.budget === 0 ? 'No budget uploaded' : 'FP&A upload'}</span>
                          </div>
                          <div>
                            <span className="font-medium text-gray-500 block">Sign convention</span>
                            <span className="text-gray-600">{isCostLabel(line.label) ? 'Cost — lower is favourable' : 'Income — higher is favourable'}</span>
                          </div>
                        </div>
                      </td>
                    </tr>
                  )}
                </>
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
            className="border border-gray-200 rounded-md px-2 py-1.5 text-sm text-gray-800 bg-white focus:outline-none focus:ring-2 focus:ring-blue-500"
          />
          <button
            onClick={load}
            disabled={loading}
            className="flex items-center gap-1.5 px-3 py-1.5 text-sm bg-blue-600 text-white rounded-md hover:bg-blue-700 disabled:opacity-50 transition-colors"
          >
            <RefreshCw size={14} className={loading ? 'animate-spin' : ''} />
            Refresh
          </button>
        </div>
      </div>

      {/* Error */}
      {error && (
        <div className="rounded-lg border border-red-200 bg-red-50 p-4 flex items-start gap-2 text-sm text-red-700">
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
                : <AlertCircle size={12} className="text-amber-400" />}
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
                    budget={budgetLine?.budget ?? 0}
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
                Click a row to expand. Actuals = live GL posted transactions. Variance = Actual − Budget.
                Favourable/Unfavourable reflects income vs cost sign conventions.
              </p>
            </div>
          )}

          {/* YTD summary table */}
          {data.has_budget && data.budget_lines.length > 0 && (
            <div className="space-y-2">
              <h2 className="text-sm font-semibold text-gray-700">Year-to-date summary</h2>
              <div className="overflow-x-auto rounded-lg border border-gray-200">
                <table className="w-full text-sm">
                  <thead className="bg-gray-50 text-xs text-gray-500 uppercase tracking-wide">
                    <tr>
                      <th className="text-left px-4 py-2.5 font-medium">Line Item</th>
                      <th className="text-right px-4 py-2.5 font-medium">YTD Actual</th>
                      <th className="text-right px-4 py-2.5 font-medium">YTD Budget</th>
                      <th className="text-right px-4 py-2.5 font-medium">YTD Variance</th>
                      <th className="text-center px-4 py-2.5 font-medium">Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-gray-100">
                    {data.budget_lines.map((line, i) => {
                      const ytdVar = line.ytd_actual - line.ytd_budget;
                      const isCost = isCostLabel(line.label);
                      const fav = ytdVar === 0 ? null : (isCost ? ytdVar < 0 : ytdVar > 0);
                      const varColor = fav === true ? 'text-emerald-600' : fav === false ? 'text-red-500' : 'text-gray-500';
                      return (
                        <tr key={i} className="hover:bg-gray-50">
                          <td className="px-4 py-2.5 text-gray-800 font-medium">{line.label}</td>
                          <td className="px-4 py-2.5 text-right tabular-nums text-gray-900">{fmtAED(line.ytd_actual)}</td>
                          <td className="px-4 py-2.5 text-right tabular-nums text-gray-500">
                            {line.ytd_budget === 0 ? <span className="text-xs italic text-gray-400">No budget</span> : fmtAED(line.ytd_budget)}
                          </td>
                          <td className={`px-4 py-2.5 text-right tabular-nums font-medium ${varColor}`}>
                            {line.ytd_budget !== 0 ? fmtAED(ytdVar, true) : '—'}
                          </td>
                          <td className="px-4 py-2.5 text-center">
                            {fav === true
                              ? <span className="text-xs bg-emerald-50 text-emerald-700 px-1.5 py-0.5 rounded">Favourable</span>
                              : fav === false
                                ? <span className="text-xs bg-red-50 text-red-600 px-1.5 py-0.5 rounded">Unfavourable</span>
                                : <span className="text-xs text-gray-400">On budget</span>}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
}
