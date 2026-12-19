/**
 * Working Capital Intelligence — live AP + AR + Bank cash position.
 * Reads from /api/uae/full/working-capital (PostgreSQL GL — no mock data).
 */
import { useCallback, useEffect, useState } from 'react';
import { RefreshCw, TrendingUp, TrendingDown, AlertTriangle, DollarSign, ChevronDown, ChevronRight } from 'lucide-react';
import { joinApiUrl } from '../../utils/backendOrigin';
import { workspaceHeaders } from '../../utils/workspaceHeaders';
import { useCompany } from '../../context/CompanyContext';
import { useWorkspace } from '../../context/WorkspaceContext';

interface Alert { code: string; severity: string; message: string }
interface ForecastRow { week: number; week_start: string; inflow: number; outflow: number; closing_cash: number; source: string }

interface WCResult {
  as_of: string;
  current_assets: number;
  current_liabilities: number;
  net_working_capital: number;
  nwc_ratio: number | null;
  cash_position: { gl_balance: number; statement_balance: number; bank_accounts: Array<{ account_name: string; balance: number; as_of: string | null }> };
  ap: { total: number; overdue: number; due_within_30_days: number; invoice_count: number };
  ar: { total: number; overdue: number; collectible_within_30_days: number; invoice_count: number };
  forecast_13w: ForecastRow[];
  cash_runway_weeks: number | null;
  alerts: Alert[];
  data_quality: { has_live_data: boolean; gl_cash_lines: number; ap_invoices: number; ar_invoices: number };
}

function aed(n: number | undefined | null) {
  if (n == null) return '—';
  const abs = Math.abs(n);
  const s = abs.toLocaleString('en-AE', { minimumFractionDigits: 0, maximumFractionDigits: 0 });
  return (n < 0 ? '-' : '') + 'AED ' + s;
}

const SEV: Record<string, string> = {
  critical: 'bg-red-900/60 text-red-200 border-red-600',
  high:     'bg-red-900/40 text-red-300 border-red-700',
  medium:   'bg-amber-900/40 text-amber-300 border-amber-700',
  low:      'bg-blue-900/40 text-blue-300 border-blue-700',
};

export default function WorkingCapital() {
  const { activeCompanyId: companyId } = useCompany();
  const { activeWorkspace } = useWorkspace();
  const workspaceId = activeWorkspace?.id ?? null;

  const [data, setData] = useState<WCResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [showForecast, setShowForecast] = useState(false);
  const [showBanks, setShowBanks] = useState(false);

  const load = useCallback(async () => {
    setLoading(true); setError(null);
    try {
      const params = new URLSearchParams();
      if (companyId) params.set('company_id', companyId);
      if (workspaceId) params.set('workspace_id', workspaceId);
      const res = await fetch(joinApiUrl(`/api/uae/full/working-capital?${params}`),
        { headers: workspaceHeaders(), credentials: 'include' });
      if (!res.ok) throw new Error(await res.text());
      setData(await res.json());
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Failed to load');
    } finally { setLoading(false); }
  }, [companyId, workspaceId]);

  useEffect(() => { load(); }, [load]);

  const nwcPositive = (data?.net_working_capital ?? 0) >= 0;

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-xl font-bold text-white">Working Capital Intelligence</h1>
          <p className="text-sm text-gray-400">Live AP · AR · Bank cash position from PostgreSQL GL</p>
        </div>
        <button onClick={load} disabled={loading}
          className="flex items-center gap-2 px-4 py-2 bg-blue-600 hover:bg-blue-500 text-white rounded-lg text-sm font-medium disabled:opacity-50">
          <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
          {loading ? 'Loading…' : 'Refresh'}
        </button>
      </div>

      {error && <div className="bg-red-900/30 border border-red-700 rounded-xl p-4 text-red-300 text-sm">{error}</div>}

      {data && (
        <>
          {/* Alerts */}
          {data.alerts.length > 0 && (
            <div className="space-y-2">
              {data.alerts.map((a, i) => (
                <div key={i} className={`flex items-start gap-3 rounded-xl border p-3 ${SEV[a.severity] ?? SEV.low}`}>
                  <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
                  <div className="text-sm">{a.message}</div>
                </div>
              ))}
            </div>
          )}

          {/* KPI row */}
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
            {[
              { label: 'Net Working Capital', value: aed(data.net_working_capital),
                ok: nwcPositive, sub: data.nwc_ratio ? `Ratio ${data.nwc_ratio.toFixed(2)}x` : '' },
              { label: 'GL Cash Balance', value: aed(data.cash_position.gl_balance),
                ok: data.cash_position.gl_balance >= 0, sub: `${data.data_quality.gl_cash_lines} GL lines` },
              { label: 'AR Outstanding', value: aed(data.ar.total),
                ok: true, sub: `${data.ar.invoice_count} invoices` },
              { label: 'AP Outstanding', value: aed(data.ap.total),
                ok: true, sub: `${data.ap.invoice_count} invoices` },
            ].map(c => (
              <div key={c.label} className="bg-gray-800 border border-gray-700 rounded-xl p-4">
                <div className="text-xs text-gray-400 mb-1">{c.label}</div>
                <div className={`text-lg font-bold ${c.ok ? 'text-white' : 'text-red-300'}`}>{c.value}</div>
                {c.sub && <div className="text-xs text-gray-500 mt-1">{c.sub}</div>}
              </div>
            ))}
          </div>

          {/* AP / AR breakdown */}
          <div className="grid grid-cols-2 gap-4">
            {/* AR */}
            <div className="bg-gray-800 border border-gray-700 rounded-xl p-4 space-y-3">
              <div className="flex items-center gap-2">
                <TrendingUp className="w-4 h-4 text-green-400" />
                <span className="text-sm font-medium text-white">Accounts Receivable</span>
              </div>
              <div className="space-y-1 text-sm">
                <div className="flex justify-between"><span className="text-gray-400">Total outstanding</span><span className="text-white">{aed(data.ar.total)}</span></div>
                <div className="flex justify-between"><span className="text-gray-400">Overdue</span><span className="text-red-400">{aed(data.ar.overdue)}</span></div>
                <div className="flex justify-between"><span className="text-gray-400">Collectible ≤30 days</span><span className="text-green-400">{aed(data.ar.collectible_within_30_days)}</span></div>
              </div>
            </div>
            {/* AP */}
            <div className="bg-gray-800 border border-gray-700 rounded-xl p-4 space-y-3">
              <div className="flex items-center gap-2">
                <TrendingDown className="w-4 h-4 text-red-400" />
                <span className="text-sm font-medium text-white">Accounts Payable</span>
              </div>
              <div className="space-y-1 text-sm">
                <div className="flex justify-between"><span className="text-gray-400">Total outstanding</span><span className="text-white">{aed(data.ap.total)}</span></div>
                <div className="flex justify-between"><span className="text-gray-400">Overdue</span><span className="text-red-400">{aed(data.ap.overdue)}</span></div>
                <div className="flex justify-between"><span className="text-gray-400">Due ≤30 days</span><span className="text-amber-400">{aed(data.ap.due_within_30_days)}</span></div>
              </div>
            </div>
          </div>

          {/* Cash runway */}
          {data.cash_runway_weeks != null && (
            <div className={`rounded-xl border p-4 flex items-center gap-4 ${
              data.cash_runway_weeks >= 13 ? 'bg-green-900/20 border-green-700' :
              data.cash_runway_weeks >= 6  ? 'bg-amber-900/20 border-amber-700' :
              'bg-red-900/30 border-red-700'}`}>
              <DollarSign className="w-6 h-6 shrink-0" />
              <div>
                <div className="text-sm font-medium text-white">
                  Cash runway: {data.cash_runway_weeks >= 13 ? '13+ weeks' : `${data.cash_runway_weeks} weeks`}
                </div>
                <div className="text-xs text-gray-400">Based on current AP/AR run rate at today's cash balance</div>
              </div>
            </div>
          )}

          {/* Bank accounts */}
          {data.cash_position.bank_accounts.length > 0 && (
            <div className="bg-gray-800 border border-gray-700 rounded-xl overflow-hidden">
              <button className="w-full px-5 py-3 border-b border-gray-700 flex items-center justify-between"
                onClick={() => setShowBanks(p => !p)}>
                <span className="text-sm font-medium text-white">Bank Accounts ({data.cash_position.bank_accounts.length})</span>
                {showBanks ? <ChevronDown className="w-4 h-4 text-gray-400" /> : <ChevronRight className="w-4 h-4 text-gray-400" />}
              </button>
              {showBanks && (
                <table className="w-full text-sm">
                  <thead><tr className="text-xs text-gray-400 border-b border-gray-700">
                    <th className="px-5 py-2 text-left">Account</th>
                    <th className="px-5 py-2 text-right">Balance</th>
                    <th className="px-5 py-2 text-left">Statement Date</th>
                  </tr></thead>
                  <tbody>
                    {data.cash_position.bank_accounts.map((ba, i) => (
                      <tr key={i} className="border-b border-gray-700/40">
                        <td className="px-5 py-2 text-gray-200">{ba.account_name}</td>
                        <td className="px-5 py-2 text-right text-white">{aed(ba.balance)}</td>
                        <td className="px-5 py-2 text-gray-400 text-xs">{ba.as_of ?? '—'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
          )}

          {/* 13-week forecast */}
          <div className="bg-gray-800 border border-gray-700 rounded-xl overflow-hidden">
            <button className="w-full px-5 py-3 border-b border-gray-700 flex items-center justify-between"
              onClick={() => setShowForecast(p => !p)}>
              <span className="text-sm font-medium text-white">13-Week Cash Forecast</span>
              {showForecast ? <ChevronDown className="w-4 h-4 text-gray-400" /> : <ChevronRight className="w-4 h-4 text-gray-400" />}
            </button>
            {showForecast && (
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead><tr className="text-xs text-gray-400 border-b border-gray-700">
                    <th className="px-4 py-2 text-left">Week</th>
                    <th className="px-4 py-2 text-left">Start</th>
                    <th className="px-4 py-2 text-right">Inflow</th>
                    <th className="px-4 py-2 text-right">Outflow</th>
                    <th className="px-4 py-2 text-right">Closing Cash</th>
                    <th className="px-4 py-2 text-left">Source</th>
                  </tr></thead>
                  <tbody>
                    {data.forecast_13w.map(row => (
                      <tr key={row.week} className={`border-b border-gray-700/40 ${row.closing_cash < 0 ? 'bg-red-900/20' : ''}`}>
                        <td className="px-4 py-2 text-gray-400">W{row.week}</td>
                        <td className="px-4 py-2 text-gray-400 text-xs">{row.week_start}</td>
                        <td className="px-4 py-2 text-right text-green-400">{aed(row.inflow)}</td>
                        <td className="px-4 py-2 text-right text-red-400">{aed(row.outflow)}</td>
                        <td className={`px-4 py-2 text-right font-medium ${row.closing_cash < 0 ? 'text-red-300' : 'text-white'}`}>{aed(row.closing_cash)}</td>
                        <td className="px-4 py-2 text-xs text-gray-500">{row.source === 'ACTUAL_AR_AP' ? 'Actual' : 'Run rate'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {!data.data_quality.has_live_data && (
            <div className="text-center text-gray-500 py-4 text-sm">
              No posted GL transactions found for this tenant/company. Post invoices and journal entries to see live working capital.
            </div>
          )}
        </>
      )}
    </div>
  );
}
