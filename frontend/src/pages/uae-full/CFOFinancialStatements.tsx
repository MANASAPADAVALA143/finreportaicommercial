/**
 * CFO Live Financial Statements — P&L, Balance Sheet, Cash Flow from live PostgreSQL GL.
 * Reads from /api/uae/full/financial-statements (no file upload required).
 */
import { useCallback, useEffect, useState } from 'react';
import { RefreshCw, ChevronDown, ChevronRight, AlertCircle } from 'lucide-react';
import { joinApiUrl } from '../../utils/backendOrigin';
import { workspaceHeaders } from '../../utils/workspaceHeaders';
import { useCompany } from '../../context/CompanyContext';
import { useWorkspace } from '../../context/WorkspaceContext';

interface PnL {
  revenue: number; cogs: number; gross_profit: number; gross_margin_pct: number | null;
  opex: number; ebitda: number; depreciation: number; other_income: number; ebit: number; finance_costs: number;
  pbt: number; tax_expense: number; pat: number; net_margin_pct: number | null;
}
interface BS {
  current_assets: Record<string, number>; total_current_assets: number;
  noncurrent_assets: Record<string, number>; total_noncurrent_assets: number;
  total_assets: number;
  current_liabilities: Record<string, number>; total_current_liabilities: number;
  noncurrent_liabilities: Record<string, number>; total_noncurrent_liabilities: number;
  total_liabilities: number;
  equity: Record<string, number>; total_equity: number;
  total_liabilities_and_equity: number;
  balance_check: { balanced: boolean; difference: number };
}
interface CashFlow {
  opening_cash: number;
  operating: { net_profit: number; add_depreciation: number; movement_ar: number; movement_ap: number; net_operating: number };
  investing: { capex: number; net_investing: number };
  financing: { net_debt_movement: number; net_financing: number };
  net_change_in_cash: number; closing_cash: number; note: string;
}
interface Statements {
  as_of: string; period: string; currency: string; source: string;
  scope: { balance_sheet: string; pnl: string }; has_data: boolean;
  income_statement: PnL; balance_sheet: BS; cash_flow: CashFlow;
  data_quality: { account_count: number; bs_account_lines: number; pl_account_lines: number; has_live_data: boolean };
}

function aed(n: number | undefined | null) {
  if (n == null) return '—';
  const abs = Math.abs(n);
  const s = abs.toLocaleString('en-AE', { minimumFractionDigits: 0, maximumFractionDigits: 0 });
  return (n < 0 ? '-' : '') + 'AED ' + s;
}
function pct(n: number | null | undefined) {
  if (n == null) return '—';
  return n.toFixed(1) + '%';
}

function Section({ title, open, toggle, children }: { title: string; open: boolean; toggle: () => void; children: React.ReactNode }) {
  return (
    <div className="bg-gray-800 border border-gray-700 rounded-xl overflow-hidden">
      <button className="w-full flex items-center justify-between px-5 py-3 border-b border-gray-700" onClick={toggle}>
        <span className="text-sm font-semibold text-white">{title}</span>
        {open ? <ChevronDown className="w-4 h-4 text-gray-400" /> : <ChevronRight className="w-4 h-4 text-gray-400" />}
      </button>
      {open && <div className="p-4">{children}</div>}
    </div>
  );
}

function StatRow({ label, value, bold, indent, positive, negative }: {
  label: string; value: string; bold?: boolean; indent?: boolean;
  positive?: boolean; negative?: boolean;
}) {
  return (
    <div className={`flex justify-between py-1 text-sm border-b border-gray-700/30 ${indent ? 'pl-6' : ''}`}>
      <span className={bold ? 'font-semibold text-white' : 'text-gray-300'}>{label}</span>
      <span className={`font-mono ${bold ? 'font-bold text-white' : positive ? 'text-emerald-400' : negative ? 'text-rose-400' : 'text-gray-200'}`}>{value}</span>
    </div>
  );
}

export default function CFOFinancialStatements() {
  const { activeCompanyId: companyId } = useCompany();
  const { activeWorkspace } = useWorkspace();
  const workspaceId = activeWorkspace?.id ?? null;

  const [period, setPeriod] = useState<string>(''); // YYYY-MM; empty = current month (server default)
  const [data, setData] = useState<Statements | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [openSections, setOpenSections] = useState({ pnl: true, bs: true, cf: false });
  const toggle = (k: keyof typeof openSections) => setOpenSections(p => ({ ...p, [k]: !p[k] }));

  const load = useCallback(async () => {
    setLoading(true); setError(null);
    try {
      const params = new URLSearchParams();
      if (companyId) params.set('company_id', companyId);
      if (workspaceId) params.set('workspace_id', workspaceId);
      if (period) params.set('period', period);
      const res = await fetch(joinApiUrl(`/api/uae/full/financial-statements?${params}`),
        { headers: workspaceHeaders(), credentials: 'include' });
      if (!res.ok) throw new Error(await res.text());
      setData(await res.json());
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Failed to load');
    } finally { setLoading(false); }
  }, [companyId, workspaceId, period]);

  useEffect(() => { load(); }, [load]);

  const pnl = data?.income_statement;
  const bs = data?.balance_sheet;
  const cf = data?.cash_flow;

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-xl font-bold text-gray-900">Financial Statements</h1>
          <p className="text-sm text-gray-600">
            Live GL · {data ? `P&L: ${data.period} · BS: cumulative · as of ${data.as_of}` : 'P&L period-scoped · BS cumulative'}
          </p>
        </div>
        <div className="flex items-center gap-3">
        <label className="text-xs text-gray-600 flex items-center gap-2">Period
          <input type="month" value={period || (data?.period ?? '')} onChange={e => setPeriod(e.target.value)}
            className="bg-gray-800 border border-gray-600 text-white rounded px-2 py-1 text-sm" />
        </label>
        <button onClick={load} disabled={loading}
          className="flex items-center gap-2 px-4 py-2 bg-indigo-600 hover:bg-indigo-500 text-white rounded-lg text-sm font-medium disabled:opacity-50">
          <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
          {loading ? 'Loading…' : 'Refresh'}
        </button>
        </div>
      </div>

      {error && (
        <div className="flex items-start gap-3 bg-rose-900/30 border border-rose-700 rounded-xl p-4 text-rose-300 text-sm">
          <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
          {error}
        </div>
      )}

      {data && !data.has_data && (
        <div className="text-center py-8 text-gray-500 text-sm">
          No posted GL transactions found. Post journal entries to see live financial statements.
        </div>
      )}

      {data && data.has_data && pnl && (
        <>
          {/* KPI strip */}
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
            {[
              { label: 'Revenue', value: aed(pnl.revenue) },
              { label: 'Gross Profit', value: aed(pnl.gross_profit), sub: pct(pnl.gross_margin_pct) },
              { label: 'EBITDA', value: aed(pnl.ebitda) },
              { label: 'Net Profit', value: aed(pnl.pat), sub: pct(pnl.net_margin_pct), ok: pnl.pat >= 0 },
            ].map(c => (
              <div key={c.label} className="bg-gray-800 border border-gray-700 rounded-xl p-4">
                <div className="text-xs text-gray-400 mb-1">{c.label}</div>
                <div className={`text-lg font-bold ${'ok' in c ? (c.ok ? 'text-white' : 'text-rose-300') : 'text-white'}`}>{c.value}</div>
                {'sub' in c && c.sub && <div className="text-xs text-gray-500 mt-1">{c.sub}</div>}
              </div>
            ))}
          </div>

          {/* P&L */}
          <Section title="Income Statement (P&L)" open={openSections.pnl} toggle={() => toggle('pnl')}>
            <StatRow label="Revenue" value={aed(pnl.revenue)} bold positive />
            <StatRow label="Cost of Goods Sold" indent value={aed(-pnl.cogs)} negative={pnl.cogs > 0} />
            <StatRow label="Gross Profit" value={aed(pnl.gross_profit)} bold positive={pnl.gross_profit > 0} />
            <StatRow label="Gross Margin %" indent value={pct(pnl.gross_margin_pct)} />
            <StatRow label="Operating Expenses" indent value={aed(-pnl.opex)} negative={pnl.opex > 0} />
            <StatRow label="EBITDA" value={aed(pnl.ebitda)} bold positive={pnl.ebitda > 0} negative={pnl.ebitda < 0} />
            <StatRow label="Depreciation" indent value={aed(-pnl.depreciation)} negative={pnl.depreciation > 0} />
            <StatRow label="Other Income" indent value={aed(pnl.other_income)} />
            <StatRow label="Finance Costs" indent value={aed(-pnl.finance_costs)} negative={pnl.finance_costs > 0} />
            <StatRow label="Profit Before Tax" value={aed(pnl.pbt)} bold positive={pnl.pbt > 0} negative={pnl.pbt < 0} />
            <StatRow label="Tax Expense" indent value={aed(-pnl.tax_expense)} negative={pnl.tax_expense > 0} />
            <StatRow label="Net Profit (PAT)" value={aed(pnl.pat)} bold positive={pnl.pat > 0} negative={pnl.pat < 0} />
          </Section>

          {bs && (
            <Section title="Balance Sheet" open={openSections.bs} toggle={() => toggle('bs')}>
              <div className="text-xs text-gray-500 mb-3">Balance sheet accounts: cumulative all periods · as of {data.as_of}</div>
              {/* Current Assets */}
              <div className="text-xs font-medium text-gray-400 mt-2 mb-1 uppercase tracking-wide">Current Assets</div>
              {Object.entries(bs.current_assets).map(([k, v]) => (
                <StatRow key={k} indent label={k} value={aed(v)} />
              ))}
              <StatRow label="Total Current Assets" value={aed(bs.total_current_assets)} bold />
              {/* Non-current Assets */}
              <div className="text-xs font-medium text-gray-400 mt-3 mb-1 uppercase tracking-wide">Non-current Assets</div>
              {Object.entries(bs.noncurrent_assets).map(([k, v]) => (
                <StatRow key={k} indent label={k} value={aed(v)} />
              ))}
              <StatRow label="Total Non-current Assets" value={aed(bs.total_noncurrent_assets)} bold />
              <StatRow label="TOTAL ASSETS" value={aed(bs.total_assets)} bold />
              {/* Current Liabilities */}
              <div className="text-xs font-medium text-gray-400 mt-4 mb-1 uppercase tracking-wide">Current Liabilities</div>
              {Object.entries(bs.current_liabilities).map(([k, v]) => (
                <StatRow key={k} indent label={k} value={aed(v)} />
              ))}
              <StatRow label="Total Current Liabilities" value={aed(bs.total_current_liabilities)} bold />
              {/* Non-current Liabilities */}
              <div className="text-xs font-medium text-gray-400 mt-3 mb-1 uppercase tracking-wide">Non-current Liabilities</div>
              {Object.entries(bs.noncurrent_liabilities).map(([k, v]) => (
                <StatRow key={k} indent label={k} value={aed(v)} />
              ))}
              <StatRow label="Total Liabilities" value={aed(bs.total_liabilities)} bold />
              {/* Equity */}
              <div className="text-xs font-medium text-gray-400 mt-3 mb-1 uppercase tracking-wide">Equity</div>
              {Object.entries(bs.equity).map(([k, v]) => (
                <StatRow key={k} indent label={k} value={aed(v)} />
              ))}
              <StatRow label="Total Equity" value={aed(bs.total_equity)} bold />
              <StatRow label="TOTAL LIABILITIES & EQUITY" value={aed(bs.total_liabilities_and_equity)} bold />
              {!bs.balance_check.balanced && (
                <div className="mt-2 text-xs text-yellow-400 flex items-center gap-1">
                  <AlertCircle className="w-3 h-3" />
                  Balance difference: {aed(bs.balance_check.difference)} — check for unposted JEs or missing opening balances
                </div>
              )}
            </Section>
          )}

          {cf && (
            <Section title="Cash Flow Statement (IAS 7 Indirect)" open={openSections.cf} toggle={() => toggle('cf')}>
              <div className="text-xs text-gray-500 mb-3">{cf.note}</div>
              <div className="text-xs font-medium text-gray-400 mb-1 uppercase tracking-wide">Operating Activities</div>
              <StatRow label="Net Profit" indent value={aed(cf.operating.net_profit)} positive={cf.operating.net_profit > 0} />
              <StatRow label="Add: Depreciation" indent value={aed(cf.operating.add_depreciation)} />
              <StatRow label="Movement in AR" indent value={aed(cf.operating.movement_ar)} />
              <StatRow label="Movement in AP" indent value={aed(cf.operating.movement_ap)} />
              <StatRow label="Net Cash from Operations" value={aed(cf.operating.net_operating)} bold positive={cf.operating.net_operating > 0} negative={cf.operating.net_operating < 0} />
              <div className="text-xs font-medium text-gray-400 mt-3 mb-1 uppercase tracking-wide">Investing Activities</div>
              <StatRow label="Capital Expenditure" indent value={aed(cf.investing.capex)} />
              <StatRow label="Net Cash from Investing" value={aed(cf.investing.net_investing)} bold />
              <div className="text-xs font-medium text-gray-400 mt-3 mb-1 uppercase tracking-wide">Financing Activities</div>
              <StatRow label="Net Debt Movement" indent value={aed(cf.financing.net_debt_movement)} />
              <StatRow label="Net Cash from Financing" value={aed(cf.financing.net_financing)} bold />
              <div className="mt-3 pt-2 border-t border-gray-700">
                <StatRow label="Opening Cash" value={aed(cf.opening_cash)} />
                <StatRow label="Net Change in Cash" value={aed(cf.net_change_in_cash)} bold positive={cf.net_change_in_cash >= 0} negative={cf.net_change_in_cash < 0} />
                <StatRow label="Closing Cash" value={aed(cf.closing_cash)} bold positive={cf.closing_cash >= 0} negative={cf.closing_cash < 0} />
              </div>
            </Section>
          )}

          {/* Data quality footer */}
          <div className="text-xs text-gray-600 text-right">
            {data.data_quality.account_count} accounts · {data.data_quality.bs_account_lines} BS lines · {data.data_quality.pl_account_lines} P&L lines · source: {data.source}
          </div>
        </>
      )}
    </div>
  );
}
