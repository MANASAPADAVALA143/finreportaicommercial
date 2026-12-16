import { useEffect, useState, useCallback } from 'react';
import { RefreshCw, CheckCircle2, AlertTriangle, XCircle, ChevronDown, ChevronRight } from 'lucide-react';
import { joinApiUrl } from '../../utils/backendOrigin';
import { workspaceHeaders } from '../../utils/workspaceHeaders';
import { getMyCompany } from '../../lib/ap-invoice/companyService';

// ── Types ────────────────────────────────────────────────────────────────────

interface ReconResult {
  ok: boolean;
  as_of: string;
  company_id: string;
  workspace_id: string;
  control_account: string;
  gl_balance_3001: number;
  supporting_open_ap: number;
  difference: number;
  tolerance: number;
  supporting_items: SupportingItem[];
  exceptions: ReconException[];
  default_bank_account_code: string;
}

interface SupportingItem {
  invoice_number?: string;
  invoice_id?: string;
  vendor?: string;
  outstanding?: number;
  currency?: string;
  due_date?: string;
  status?: string;
}

interface ReconException {
  code: string;
  severity: string;
  message: string;
  journal_entry_id?: string;
  amount?: number;
}

// ── Helpers ──────────────────────────────────────────────────────────────────

function aed(n: number | undefined) {
  if (n == null) return '—';
  return 'AED ' + Math.abs(n).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function fmt(n: number | undefined) {
  if (n == null) return '—';
  const sign = n < 0 ? '-' : '';
  return sign + 'AED ' + Math.abs(n).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function StatusBadge({ ok, difference, tolerance }: { ok: boolean; difference: number; tolerance: number }) {
  if (ok) {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/15 px-3 py-1 text-xs font-semibold text-emerald-400">
        <CheckCircle2 size={12} /> RECONCILED
      </span>
    );
  }
  if (Math.abs(difference) <= tolerance * 10) {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-amber-500/15 px-3 py-1 text-xs font-semibold text-amber-400">
        <AlertTriangle size={12} /> DIFFERENCE
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 rounded-full bg-red-500/15 px-3 py-1 text-xs font-semibold text-red-400">
      <XCircle size={12} /> OUT OF BALANCE
    </span>
  );
}

function SeverityBadge({ severity }: { severity: string }) {
  const s = severity?.toLowerCase();
  if (s === 'critical') return <span className="rounded px-1.5 py-0.5 text-xs font-bold bg-red-500/20 text-red-400">critical</span>;
  if (s === 'warning') return <span className="rounded px-1.5 py-0.5 text-xs font-bold bg-amber-500/20 text-amber-400">warning</span>;
  return <span className="rounded px-1.5 py-0.5 text-xs font-bold bg-slate-500/20 text-slate-400">{severity || 'info'}</span>;
}

// ── Main component ────────────────────────────────────────────────────────────

export function APControlRecon() {
  const [result, setResult] = useState<ReconResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [companyId, setCompanyId] = useState<string>('');
  const [tolerance, setTolerance] = useState(1.0);
  const [expandItems, setExpandItems] = useState(false);
  const [expandExceptions, setExpandExceptions] = useState(true);

  // Load company on mount
  useEffect(() => {
    getMyCompany()
      .then((c) => { if (c?.id) setCompanyId(c.id); })
      .catch(() => {});
  }, []);

  const run = useCallback(async () => {
    if (!companyId) { setError('No company found — complete company setup first.'); return; }
    setLoading(true);
    setError(null);
    try {
      const url = joinApiUrl(`/api/uae/ap/control-reconciliation?company_id=${encodeURIComponent(companyId)}&tolerance=${tolerance}`);
      const res = await fetch(url, { headers: workspaceHeaders(null), credentials: 'include' });
      if (!res.ok) {
        const text = await res.text();
        throw new Error(`API ${res.status}: ${text.slice(0, 200)}`);
      }
      setResult(await res.json());
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }, [companyId, tolerance]);

  // Auto-run when company is ready
  useEffect(() => { if (companyId) run(); }, [companyId]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className="min-h-screen bg-[#0f172a] text-white p-6 space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">AP Control Reconciliation</h1>
          <p className="text-slate-400 text-sm mt-1">GL 3001 Trade Payables vs supporting open AP balances</p>
        </div>
        <div className="flex items-center gap-3">
          <label className="text-sm text-slate-400 flex items-center gap-2">
            Tolerance AED
            <input
              type="number"
              min={0}
              step={0.5}
              value={tolerance}
              onChange={(e) => setTolerance(parseFloat(e.target.value) || 0)}
              className="w-20 rounded bg-white/[0.07] border border-white/10 px-2 py-1 text-sm text-white focus:outline-none focus:ring-1 focus:ring-blue-500"
            />
          </label>
          <button
            onClick={run}
            disabled={loading}
            className="flex items-center gap-2 rounded-lg bg-blue-600 hover:bg-blue-500 disabled:opacity-50 px-4 py-2 text-sm font-medium transition-colors"
          >
            <RefreshCw size={14} className={loading ? 'animate-spin' : ''} />
            {loading ? 'Running…' : 'Refresh'}
          </button>
        </div>
      </div>

      {/* Error */}
      {error && (
        <div className="rounded-lg bg-red-900/30 border border-red-700/40 px-4 py-3 text-sm text-red-300">
          {error}
        </div>
      )}

      {/* Loading skeleton */}
      {loading && !result && (
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
          {[0, 1, 2].map((i) => (
            <div key={i} className="rounded-xl bg-white/[0.04] border border-white/10 p-5 h-28 animate-pulse" />
          ))}
        </div>
      )}

      {result && (
        <>
          {/* KPI cards */}
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            <KpiCard label="GL 3001 Balance" value={fmt(result.gl_balance_3001)} sub="Trade Payables control account" />
            <KpiCard label="Supporting Open AP" value={fmt(result.supporting_open_ap)} sub="Outstanding invoice balances" />
            <KpiCard
              label="Difference"
              value={fmt(result.difference)}
              sub={`Tolerance AED ${result.tolerance.toFixed(2)}`}
              highlight={Math.abs(result.difference) > result.tolerance ? 'warn' : 'ok'}
            />
            <div className="rounded-xl bg-white/[0.04] border border-white/10 p-5 flex flex-col gap-2">
              <span className="text-xs text-slate-400 font-medium uppercase tracking-wide">Status</span>
              <StatusBadge ok={result.ok} difference={result.difference} tolerance={result.tolerance} />
              <span className="text-xs text-slate-500 mt-auto">
                As of {new Date(result.as_of).toLocaleString()}
              </span>
            </div>
          </div>

          {/* Exceptions */}
          <section className="rounded-xl bg-white/[0.04] border border-white/10 overflow-hidden">
            <button
              onClick={() => setExpandExceptions((v) => !v)}
              className="w-full flex items-center justify-between px-5 py-4 text-sm font-semibold hover:bg-white/[0.03] transition-colors"
            >
              <span className="flex items-center gap-2">
                {result.exceptions.length > 0
                  ? <AlertTriangle size={15} className="text-amber-400" />
                  : <CheckCircle2 size={15} className="text-emerald-400" />}
                Control Exceptions ({result.exceptions.length})
              </span>
              {expandExceptions ? <ChevronDown size={15} /> : <ChevronRight size={15} />}
            </button>

            {expandExceptions && (
              result.exceptions.length === 0 ? (
                <div className="px-5 pb-4 text-sm text-emerald-400 flex items-center gap-2">
                  <CheckCircle2 size={14} /> No exceptions — control is clean.
                </div>
              ) : (
                <div className="divide-y divide-white/5">
                  {result.exceptions.map((ex, i) => (
                    <div key={i} className="px-5 py-3 flex items-start gap-3">
                      <SeverityBadge severity={ex.severity} />
                      <div className="flex-1 min-w-0">
                        <span className="font-mono text-xs text-slate-300 mr-2">{ex.code}</span>
                        <span className="text-sm text-slate-200">{ex.message}</span>
                        {ex.amount != null && (
                          <span className="ml-2 text-xs text-slate-400">{aed(ex.amount)}</span>
                        )}
                        {ex.journal_entry_id && (
                          <span className="ml-2 text-xs text-slate-500 font-mono">JE {ex.journal_entry_id.slice(0, 8)}</span>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              )
            )}
          </section>

          {/* Supporting open AP items */}
          <section className="rounded-xl bg-white/[0.04] border border-white/10 overflow-hidden">
            <button
              onClick={() => setExpandItems((v) => !v)}
              className="w-full flex items-center justify-between px-5 py-4 text-sm font-semibold hover:bg-white/[0.03] transition-colors"
            >
              <span>Supporting Open AP — {result.supporting_items.length} invoice{result.supporting_items.length !== 1 ? 's' : ''}</span>
              {expandItems ? <ChevronDown size={15} /> : <ChevronRight size={15} />}
            </button>

            {expandItems && (
              result.supporting_items.length === 0 ? (
                <div className="px-5 pb-4 text-sm text-slate-400">No open AP items on record.</div>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead>
                      <tr className="text-xs text-slate-400 uppercase tracking-wide border-b border-white/10">
                        <th className="text-left px-5 py-2.5 font-medium">Invoice #</th>
                        <th className="text-left px-5 py-2.5 font-medium">Vendor</th>
                        <th className="text-right px-5 py-2.5 font-medium">Outstanding</th>
                        <th className="text-left px-5 py-2.5 font-medium">Due</th>
                        <th className="text-left px-5 py-2.5 font-medium">Status</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-white/5">
                      {result.supporting_items.map((item, i) => (
                        <tr key={i} className="hover:bg-white/[0.03] transition-colors">
                          <td className="px-5 py-2.5 font-mono text-xs text-slate-300">{item.invoice_number || item.invoice_id?.slice(0, 8) || '—'}</td>
                          <td className="px-5 py-2.5 text-slate-200">{item.vendor || '—'}</td>
                          <td className="px-5 py-2.5 text-right font-mono text-slate-100">{aed(item.outstanding)}</td>
                          <td className="px-5 py-2.5 text-slate-400 text-xs">{item.due_date || '—'}</td>
                          <td className="px-5 py-2.5">
                            <span className={`text-xs rounded px-1.5 py-0.5 ${
                              item.status === 'approved' ? 'bg-emerald-500/15 text-emerald-400' :
                              item.status === 'pending' ? 'bg-amber-500/15 text-amber-400' :
                              'bg-slate-500/15 text-slate-400'
                            }`}>{item.status || '—'}</span>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                    <tfoot>
                      <tr className="border-t border-white/10 font-semibold text-slate-200">
                        <td colSpan={2} className="px-5 py-3 text-xs uppercase tracking-wide text-slate-400">Total</td>
                        <td className="px-5 py-3 text-right font-mono">{aed(result.supporting_open_ap)}</td>
                        <td colSpan={2} />
                      </tr>
                    </tfoot>
                  </table>
                </div>
              )
            )}
          </section>

          {/* Metadata footer */}
          <div className="text-xs text-slate-500 flex flex-wrap gap-4">
            <span>Company: <span className="text-slate-400 font-mono">{result.company_id}</span></span>
            <span>Workspace: <span className="text-slate-400 font-mono">{result.workspace_id}</span></span>
            <span>Control account: <span className="text-slate-400 font-mono">{result.control_account}</span></span>
            <span>Default bank: <span className="text-slate-400 font-mono">{result.default_bank_account_code}</span></span>
          </div>
        </>
      )}
    </div>
  );
}

function KpiCard({ label, value, sub, highlight }: { label: string; value: string; sub?: string; highlight?: 'ok' | 'warn' }) {
  return (
    <div className={`rounded-xl border p-5 ${
      highlight === 'warn' ? 'bg-amber-500/[0.07] border-amber-500/30' :
      highlight === 'ok'   ? 'bg-emerald-500/[0.07] border-emerald-500/30' :
      'bg-white/[0.04] border-white/10'
    }`}>
      <div className="text-xs text-slate-400 font-medium uppercase tracking-wide mb-1">{label}</div>
      <div className={`text-xl font-bold font-mono ${
        highlight === 'warn' ? 'text-amber-300' : highlight === 'ok' ? 'text-emerald-300' : 'text-white'
      }`}>{value}</div>
      {sub && <div className="text-xs text-slate-500 mt-1">{sub}</div>}
    </div>
  );
}

export default APControlRecon;
