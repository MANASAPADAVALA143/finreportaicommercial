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
interface ForecastRow {
  week: number; week_start: string; inflow: number; outflow: number; closing_cash: number;
  source: string; contains_assumptions?: boolean;
}
interface Scenario { weeks: ForecastRow[]; runway_weeks: number | null; assumption: string }
type ScenarioKey = 'conservative' | 'base' | 'optimistic';

interface WCResult {
  as_of: string;
  current_assets: number;
  current_liabilities: number;
  net_working_capital: number;
  nwc_ratio: number | null;
  cash_position: { gl_balance: number; statement_balance: number; bank_accounts: Array<{ account_name: string; balance: number; as_of: string | null }> };
  ap: { total: number; overdue: number; due_within_30_days: number; invoice_count: number };
  ar: { total: number; unapplied_cash: number; net_total: number; overdue: number; collectible_within_30_days: number; invoice_count: number };
  forecast_13w: ForecastRow[];
  forecast_scenarios?: { optimistic: Scenario; conservative: Scenario };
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

// The app's theme replaces red/green/amber/blue with single colours, so use rose/emerald/yellow/indigo.
const SEV: Record<string, string> = {
  critical: 'bg-rose-100 text-rose-900 border-rose-400',
  high:     'bg-rose-50 text-rose-800 border-rose-300',
  medium:   'bg-yellow-50 text-yellow-800 border-yellow-300',
  low:      'bg-indigo-50 text-indigo-800 border-indigo-300',
};

const CARD = 'bg-white border border-gray-200 rounded-xl';

export default function WorkingCapital() {
  const { activeCompanyId: companyId } = useCompany();
  const { activeWorkspace } = useWorkspace();
  const workspaceId = activeWorkspace?.id ?? null;

  const [data, setData] = useState<WCResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [showForecast, setShowForecast] = useState(false);
  const [showBanks, setShowBanks] = useState(false);
  const [scenario, setScenario] = useState<ScenarioKey>('base');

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
  const chosen = scenario === 'base' ? undefined : data?.forecast_scenarios?.[scenario];
  const forecast = chosen?.weeks ?? data?.forecast_13w ?? [];

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-xl font-bold text-gray-900">Working Capital Intelligence</h1>
          <p className="text-sm text-gray-500">Live AP · AR · Bank cash position from PostgreSQL GL</p>
        </div>
        <button onClick={load} disabled={loading}
          className="flex items-center gap-2 px-4 py-2 bg-indigo-600 hover:bg-indigo-500 text-white rounded-lg text-sm font-medium disabled:opacity-50">
          <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
          {loading ? 'Loading…' : 'Refresh'}
        </button>
      </div>

      {error && <div className="bg-rose-50 border border-rose-300 rounded-xl p-4 text-rose-800 text-sm">{error}</div>}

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
              <div key={c.label} className={`${CARD} p-4`}>
                <div className="text-xs text-gray-500 mb-1">{c.label}</div>
                <div className={`text-lg font-bold ${c.ok ? 'text-gray-900' : 'text-rose-700'}`}>{c.value}</div>
                {c.sub && <div className="text-xs text-gray-500 mt-1">{c.sub}</div>}
              </div>
            ))}
          </div>

          <p className="text-xs text-gray-500">
            Net working capital = net receivables + ledger cash − payables. VAT and other current items are not included.
          </p>

          {/* AP / AR breakdown */}
          <div className="grid grid-cols-2 gap-4">
            {/* AR */}
            <div className={`${CARD} p-4 space-y-3`}>
              <div className="flex items-center gap-2">
                <TrendingUp className="w-4 h-4 text-emerald-700" />
                <span className="text-sm font-medium text-gray-900">Accounts Receivable</span>
              </div>
              <div className="space-y-1 text-sm">
                <div className="flex justify-between"><span className="text-gray-500">Total outstanding</span><span className="text-gray-900">{aed(data.ar.total)}</span></div>
                {data.ar.unapplied_cash > 0 && (
                  <>
                    <div className="flex justify-between"><span className="text-gray-500">Less receipts not yet applied</span><span className="text-gray-900">{aed(-data.ar.unapplied_cash)}</span></div>
                    <div className="flex justify-between font-medium"><span className="text-gray-500">Net receivables</span><span className="text-gray-900">{aed(data.ar.net_total)}</span></div>
                  </>
                )}
                <div className="flex justify-between"><span className="text-gray-500">Overdue</span><span className="text-rose-700">{aed(data.ar.overdue)}</span></div>
                <div className="flex justify-between"><span className="text-gray-500">Collectible ≤30 days</span><span className="text-emerald-700">{aed(data.ar.collectible_within_30_days)}</span></div>
              </div>
            </div>
            {/* AP */}
            <div className={`${CARD} p-4 space-y-3`}>
              <div className="flex items-center gap-2">
                <TrendingDown className="w-4 h-4 text-rose-700" />
                <span className="text-sm font-medium text-gray-900">Accounts Payable</span>
              </div>
              <div className="space-y-1 text-sm">
                <div className="flex justify-between"><span className="text-gray-500">Total outstanding</span><span className="text-gray-900">{aed(data.ap.total)}</span></div>
                <div className="flex justify-between"><span className="text-gray-500">Overdue</span><span className="text-rose-700">{aed(data.ap.overdue)}</span></div>
                <div className="flex justify-between"><span className="text-gray-500">Due ≤30 days</span><span className="text-yellow-700">{aed(data.ap.due_within_30_days)}</span></div>
              </div>
            </div>
          </div>

          {/* Cash runway */}
          {data.cash_runway_weeks != null && (
            <div className={`rounded-xl border p-4 flex items-center gap-4 ${
              data.cash_runway_weeks >= 13 ? 'bg-emerald-50 border-emerald-300' :
              data.cash_runway_weeks >= 6  ? 'bg-yellow-50 border-yellow-300' :
              'bg-rose-50 border-rose-300'}`}>
              <DollarSign className="w-6 h-6 shrink-0" />
              <div>
                <div className="text-sm font-medium text-gray-900">
                  Cash runway: {data.cash_runway_weeks >= 13 ? '13+ weeks' : `${data.cash_runway_weeks} weeks`}
                </div>
                <div className="text-xs text-gray-500">Base forecast: today's ledger cash and open invoices by due date</div>
              </div>
            </div>
          )}

          {/* Bank accounts */}
          {data.cash_position.bank_accounts.length > 0 && (
            <div className={`${CARD} overflow-hidden`}>
              <button className="w-full px-5 py-3 border-b border-gray-200 flex items-center justify-between"
                onClick={() => setShowBanks(p => !p)}>
                <span className="text-sm font-medium text-gray-900">Bank Accounts ({data.cash_position.bank_accounts.length})</span>
                {showBanks ? <ChevronDown className="w-4 h-4 text-gray-500" /> : <ChevronRight className="w-4 h-4 text-gray-500" />}
              </button>
              {showBanks && (
                <table className="w-full text-sm">
                  <thead><tr className="text-xs text-gray-500 border-b border-gray-200">
                    <th className="px-5 py-2 text-left">Account</th>
                    <th className="px-5 py-2 text-right">Balance</th>
                    <th className="px-5 py-2 text-left">Statement Date</th>
                  </tr></thead>
                  <tbody>
                    {data.cash_position.bank_accounts.map((ba, i) => (
                      <tr key={i} className="border-b border-gray-100">
                        <td className="px-5 py-2 text-gray-800">{ba.account_name}</td>
                        <td className="px-5 py-2 text-right text-gray-900">{aed(ba.balance)}</td>
                        <td className="px-5 py-2 text-gray-500 text-xs">{ba.as_of ?? '—'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
          )}

          {/* 13-week forecast */}
          <div className={`${CARD} overflow-hidden`}>
            <button className="w-full px-5 py-3 border-b border-gray-200 flex items-center justify-between"
              onClick={() => setShowForecast(p => !p)}>
              <span className="text-sm font-medium text-gray-900">13-Week Cash Forecast</span>
              {showForecast ? <ChevronDown className="w-4 h-4 text-gray-500" /> : <ChevronRight className="w-4 h-4 text-gray-500" />}
            </button>
            {showForecast && (
              <div className="overflow-x-auto">
                {data.forecast_scenarios && (
                  <div className="flex flex-wrap items-center gap-2 px-4 py-3 border-b border-gray-200">
                    {(['conservative', 'base', 'optimistic'] as ScenarioKey[]).map(key => (
                      <button key={key} onClick={() => setScenario(key)} aria-pressed={scenario === key}
                        className={`px-3 py-1 rounded-lg border text-xs font-medium capitalize ${scenario === key
                          ? 'bg-indigo-600 border-indigo-600 text-white' : 'border-gray-300 text-gray-700'}`}>
                        {key}
                      </button>
                    ))}
                    <span className="text-xs text-gray-500">{chosen?.assumption ?? 'Open invoices on their due dates.'}</span>
                  </div>
                )}
                <table className="w-full text-sm">
                  <thead><tr className="text-xs text-gray-500 border-b border-gray-200">
                    <th className="px-4 py-2 text-left">Week</th>
                    <th className="px-4 py-2 text-left">Start</th>
                    <th className="px-4 py-2 text-right">Inflow</th>
                    <th className="px-4 py-2 text-right">Outflow</th>
                    <th className="px-4 py-2 text-right">Closing Cash</th>
                    <th className="px-4 py-2 text-left">Source</th>
                  </tr></thead>
                  <tbody>
                    {forecast.map(row => (
                      <tr key={row.week} className={`border-b border-gray-100 ${row.closing_cash < 0 ? 'bg-rose-50' : ''}`}>
                        <td className="px-4 py-2 text-gray-500">W{row.week}</td>
                        <td className="px-4 py-2 text-gray-500 text-xs">{row.week_start}</td>
                        <td className="px-4 py-2 text-right text-emerald-700">{aed(row.inflow)}</td>
                        <td className="px-4 py-2 text-right text-rose-700">{aed(row.outflow)}</td>
                        <td className={`px-4 py-2 text-right font-medium ${row.closing_cash < 0 ? 'text-rose-700' : 'text-gray-900'}`}>{aed(row.closing_cash)}</td>
                        <td className="px-4 py-2 text-xs text-gray-500">{row.source === 'ASSUMPTION' ? 'Scenario' : row.contains_assumptions ? 'Invoices (some dates assumed)' : 'Invoices'}</td>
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
