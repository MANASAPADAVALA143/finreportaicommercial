/**
 * AR Control Reconciliation — GL 1100 vs open sales invoice subledger.
 * Mirrors APControlRecon.tsx pattern.
 */
import { useCallback, useEffect, useState } from 'react';
import { RefreshCw, CheckCircle2, AlertTriangle, XCircle, ChevronDown, ChevronRight } from 'lucide-react';
import { joinApiUrl } from '../../utils/backendOrigin';
import { workspaceHeaders } from '../../utils/workspaceHeaders';
import { useCompany } from '../../context/CompanyContext';
import { useWorkspace } from '../../context/WorkspaceContext';

interface ReconResult {
  gl_1100: number;
  subledger_total: number;
  difference: number;
  tolerance: number;
  status: 'RECONCILED' | 'EXCEPTION';
  exceptions: ReconException[];
  supporting_ar: { total_outstanding: number; items: ARItem[] };
  metadata: {
    open_invoice_count: number;
    unposted_count: number;
    partial_post_count: number;
    exception_count: number;
  };
}

interface ARItem {
  invoice_id: string;
  invoice_number?: string;
  customer_id?: string;
  outstanding: number;
  total_amount: number;
  status: string;
  due_date?: string | null;
  journal_entry_id?: string | null;
}

interface ReconException {
  code: string;
  severity: string;
  message: string;
  gl_1100?: number;
  subledger_outstanding?: number;
  difference?: number;
  count?: number;
  invoices?: ARItem[];
}

function aed(n: number | undefined) {
  if (n == null) return '—';
  return 'AED ' + Math.abs(n).toLocaleString('en-AE', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

const SEV: Record<string, string> = {
  high:   'bg-red-900/50 text-red-300 border-red-700',
  medium: 'bg-amber-900/40 text-amber-300 border-amber-700',
  low:    'bg-blue-900/40 text-blue-300 border-blue-700',
};

export default function ARControlRecon() {
  const { activeCompanyId: companyId } = useCompany();
  const { activeWorkspace } = useWorkspace();
  const workspaceId = activeWorkspace?.id ?? null;

  const [result, setResult] = useState<ReconResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});
  const [showItems, setShowItems] = useState(false);
  const [asOf, setAsOf] = useState<string | null>(null);

  const run = useCallback(async () => {
    if (!companyId) return;
    setLoading(true); setError(null);
    try {
      const url = joinApiUrl(`/api/uae/ar/control-reconciliation?company_id=${encodeURIComponent(companyId)}&workspace_id=${encodeURIComponent(workspaceId || '')}`);
      const res = await fetch(url, { headers: workspaceHeaders(), credentials: 'include' });
      if (!res.ok) throw new Error(await res.text());
      setResult(await res.json());
      setAsOf(new Date().toLocaleString('en-AE'));
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Failed to load');
    } finally {
      setLoading(false);
    }
  }, [companyId, workspaceId]);

  useEffect(() => { run(); }, [run]);

  const toggle = (k: string) => setExpanded(p => ({ ...p, [k]: !p[k] }));

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-xl font-bold text-white">AR Control Reconciliation</h1>
          <p className="text-sm text-gray-400">GL 1100 (Trade Receivables) vs open sales invoice subledger</p>
        </div>
        <button
          onClick={run}
          disabled={loading}
          className="flex items-center gap-2 px-4 py-2 bg-blue-600 hover:bg-blue-500 text-white rounded-lg text-sm font-medium disabled:opacity-50"
        >
          <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
          {loading ? 'Running…' : 'Run Recon'}
        </button>
      </div>

      {error && (
        <div className="bg-red-900/30 border border-red-700 rounded-xl p-4 text-red-300 text-sm">{error}</div>
      )}

      {result && (
        <>
          {/* Status banner */}
          <div className={`rounded-xl border p-5 flex items-center gap-4
            ${result.status === 'RECONCILED'
              ? 'bg-green-900/30 border-green-700'
              : 'bg-red-900/30 border-red-700'}`}>
            {result.status === 'RECONCILED'
              ? <CheckCircle2 className="w-7 h-7 text-green-400 shrink-0" />
              : <XCircle className="w-7 h-7 text-red-400 shrink-0" />}
            <div>
              <div className={`text-lg font-bold ${result.status === 'RECONCILED' ? 'text-green-300' : 'text-red-300'}`}>
                {result.status === 'RECONCILED' ? 'Reconciled' : `Exception — ${result.metadata.exception_count} issue(s)`}
              </div>
              {asOf && <div className="text-xs text-gray-400">As of {asOf}</div>}
            </div>
          </div>

          {/* KPI cards */}
          <div className="grid grid-cols-3 gap-4">
            {[
              { label: 'GL 1100 Balance', value: aed(result.gl_1100), sub: 'Net debit on Trade Receivables' },
              { label: 'AR Subledger', value: aed(result.subledger_total), sub: `${result.metadata.open_invoice_count} open invoices` },
              {
                label: 'Difference',
                value: result.difference === 0 ? 'Nil' : aed(result.difference),
                sub: `Tolerance ±AED ${result.tolerance.toFixed(2)}`,
                highlight: Math.abs(result.difference) >= result.tolerance,
              },
            ].map(c => (
              <div key={c.label} className={`bg-gray-800 rounded-xl border p-4
                ${c.highlight ? 'border-red-700' : 'border-gray-700'}`}>
                <div className="text-xs text-gray-400 mb-1">{c.label}</div>
                <div className={`text-xl font-bold ${c.highlight ? 'text-red-300' : 'text-white'}`}>{c.value}</div>
                <div className="text-xs text-gray-500 mt-1">{c.sub}</div>
              </div>
            ))}
          </div>

          {/* Exceptions */}
          {result.exceptions.length > 0 && (
            <div className="bg-gray-800 rounded-xl border border-gray-700 overflow-hidden">
              <div className="px-5 py-3 border-b border-gray-700 font-medium text-white">
                Exceptions ({result.exceptions.length})
              </div>
              <div className="divide-y divide-gray-700">
                {result.exceptions.map((ex, i) => (
                  <div key={i} className="p-4">
                    <div className="flex items-start gap-3">
                      <AlertTriangle className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
                      <div className="flex-1 min-w-0">
                        <div className="flex items-center gap-2 mb-1">
                          <span className={`text-xs px-2 py-0.5 rounded-full border font-medium ${SEV[ex.severity] ?? SEV.low}`}>
                            {ex.severity.toUpperCase()}
                          </span>
                          <span className="text-xs font-mono text-gray-400">{ex.code}</span>
                        </div>
                        <div className="text-sm text-gray-200">{ex.message}</div>
                        {ex.invoices && ex.invoices.length > 0 && (
                          <button
                            onClick={() => toggle(`ex-${i}`)}
                            className="mt-2 flex items-center gap-1 text-xs text-blue-400 hover:text-blue-300"
                          >
                            {expanded[`ex-${i}`] ? <ChevronDown className="w-3 h-3" /> : <ChevronRight className="w-3 h-3" />}
                            {ex.invoices.length} invoice(s)
                          </button>
                        )}
                        {expanded[`ex-${i}`] && ex.invoices && (
                          <div className="mt-2 overflow-x-auto">
                            <table className="text-xs w-full">
                              <thead>
                                <tr className="text-gray-500 border-b border-gray-700">
                                  <th className="text-left pb-1 pr-4">Invoice</th>
                                  <th className="text-right pb-1 pr-4">Outstanding</th>
                                  <th className="text-left pb-1">Status</th>
                                </tr>
                              </thead>
                              <tbody>
                                {ex.invoices.map((inv) => (
                                  <tr key={inv.invoice_id} className="border-b border-gray-700/40">
                                    <td className="py-1 pr-4 text-gray-300 font-mono">{inv.invoice_number || inv.invoice_id.slice(0,8)+'…'}</td>
                                    <td className="py-1 pr-4 text-right text-white">{aed(inv.outstanding)}</td>
                                    <td className="py-1 text-gray-400">{inv.status}</td>
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          </div>
                        )}
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Supporting AR table */}
          <div className="bg-gray-800 rounded-xl border border-gray-700 overflow-hidden">
            <button
              className="w-full px-5 py-3 border-b border-gray-700 flex items-center justify-between"
              onClick={() => setShowItems(p => !p)}
            >
              <span className="font-medium text-white text-sm">
                Supporting Open AR ({result.metadata.open_invoice_count} invoices · {aed(result.subledger_total)})
              </span>
              {showItems ? <ChevronDown className="w-4 h-4 text-gray-400" /> : <ChevronRight className="w-4 h-4 text-gray-400" />}
            </button>
            {showItems && (
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="text-xs text-gray-400 border-b border-gray-700">
                      <th className="px-4 py-2 text-left">Invoice #</th>
                      <th className="px-4 py-2 text-left">Customer</th>
                      <th className="px-4 py-2 text-right">Outstanding</th>
                      <th className="px-4 py-2 text-right">Total</th>
                      <th className="px-4 py-2 text-left">Status</th>
                      <th className="px-4 py-2 text-left">Due</th>
                    </tr>
                  </thead>
                  <tbody>
                    {result.supporting_ar.items.map((inv) => (
                      <tr key={inv.invoice_id} className="border-b border-gray-700/40 hover:bg-gray-700/30">
                        <td className="px-4 py-2 font-mono text-xs text-gray-300">{inv.invoice_number || inv.invoice_id.slice(0,8)+'…'}</td>
                        <td className="px-4 py-2 text-xs text-gray-400">{inv.customer_id?.slice(0,12)+'…'}</td>
                        <td className="px-4 py-2 text-right text-white font-medium">{aed(inv.outstanding)}</td>
                        <td className="px-4 py-2 text-right text-gray-400">{aed(inv.total_amount)}</td>
                        <td className="px-4 py-2">
                          <span className={`text-xs px-2 py-0.5 rounded-full border
                            ${inv.status === 'paid' ? 'bg-green-900/40 text-green-400 border-green-700' :
                              inv.status === 'partial' ? 'bg-amber-900/40 text-amber-400 border-amber-700' :
                              inv.status === 'overdue' ? 'bg-red-900/40 text-red-400 border-red-700' :
                              'bg-blue-900/40 text-blue-400 border-blue-700'}`}>
                            {inv.status}
                          </span>
                        </td>
                        <td className="px-4 py-2 text-xs text-gray-400">{inv.due_date ?? '—'}</td>
                      </tr>
                    ))}
                    {result.supporting_ar.items.length === 0 && (
                      <tr><td colSpan={6} className="px-4 py-6 text-center text-gray-500">No open invoices</td></tr>
                    )}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </>
      )}

      {!result && !loading && !error && (
        <div className="text-center text-gray-500 py-16">Select a company and click Run Recon</div>
      )}
    </div>
  );
}
