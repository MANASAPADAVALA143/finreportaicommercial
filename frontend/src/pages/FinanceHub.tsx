import * as React from 'react';
import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  Upload, Landmark, Users, Banknote, ClipboardCheck, AlertTriangle,
  TrendingUp, FileText, Brain, ArrowRight, RefreshCw,
} from 'lucide-react';
import { joinApiUrl } from '../utils/backendOrigin';
import { workspaceHeaders } from '../utils/workspaceHeaders';
import { useCompany } from '../context/CompanyContext';
import { useWorkspace } from '../context/WorkspaceContext';
import { agentCenterApi, type Overview } from '../services/agentCenter.service';

interface WCSummary {
  net_working_capital: number;
  cash_position: { gl_balance: number };
  ap: { total: number; overdue: number };
  ar: { total: number; overdue: number };
  cash_runway_weeks: number | null;
}

const CARD = 'bg-white border border-gray-200 rounded-xl p-5 flex flex-col gap-3 hover:border-gray-300 transition-colors';

function aed(n: number | null | undefined) {
  if (n === null || n === undefined) return String.fromCharCode(8212);
  const abs = Math.abs(n);
  const s = abs.toLocaleString('en-AE', { minimumFractionDigits: 0, maximumFractionDigits: 0 });
  return (n < 0 ? '-' : '') + 'AED ' + s;
}

function Section(props: { title: string; to: string; icon: any; children?: React.ReactNode }) {
  const Icon = props.icon;
  return (
    <Link to={props.to} className={CARD}>
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2 font-semibold text-gray-900">
          <Icon className="w-5 h-5 text-indigo-700" />
          {props.title}
        </div>
        <ArrowRight className="w-4 h-4 text-gray-400" />
      </div>
      {props.children}
    </Link>
  );
}

export default function FinanceHub() {
  const { activeCompanyId: companyId } = useCompany();
  const { activeWorkspace } = useWorkspace();
  const workspaceId = activeWorkspace ? activeWorkspace.id : null;

  const [wc, setWc] = useState<WCSummary | null>(null);
  const [overview, setOverview] = useState<Overview | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    async function load() {
      setLoading(true); setError(null);
      try {
        const params = new URLSearchParams();
        if (companyId) params.set('company_id', companyId);
        if (workspaceId) params.set('workspace_id', workspaceId);
        const results = await Promise.all([
          fetch(joinApiUrl('/api/uae/full/working-capital?' + params.toString()), { headers: workspaceHeaders(), credentials: 'include' }),
          companyId ? agentCenterApi.overview(companyId).catch(function () { return null; }) : Promise.resolve(null),
        ]);
        const wcRes = results[0];
        const ov = results[1];
        if (cancelled) return;
        if (wcRes.ok) setWc(await wcRes.json());
        if (ov) setOverview(ov);
      } catch (e) {
        if (!cancelled) setError(e instanceof Error ? e.message : 'Failed to load');
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    load();
    return function () { cancelled = true; };
  }, [companyId, workspaceId]);

  return (
    <div className="p-6 max-w-6xl mx-auto space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-xl font-bold text-gray-900">Finance Command Centre</h1>
          <p className="text-sm text-gray-500">
            One place to reach document intake, exceptions, approvals and the live financial position.
            Each tile opens the actual working page -- nothing here is a separate copy of it.
          </p>
        </div>
        {loading && <RefreshCw className="w-4 h-4 text-gray-400 animate-spin" />}
      </div>

      {error && <div className="text-sm text-rose-700 bg-rose-50 border border-rose-200 rounded-lg p-3">{error}</div>}

      <div>
        <h2 className="text-sm font-semibold text-gray-500 uppercase tracking-wide mb-3">Document intake</h2>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <Section title="Supplier invoices (AP)" to="/ap-invoices" icon={Upload}>
            <div className="text-2xl font-bold text-gray-900">{aed(wc && wc.ap.total)}</div>
            <div className="text-xs text-gray-500">{aed(wc && wc.ap.overdue)} overdue</div>
          </Section>
          <Section title="Customer invoices (AR)" to="/uae-full/ar" icon={Upload}>
            <div className="text-2xl font-bold text-gray-900">{aed(wc && wc.ar.total)}</div>
            <div className="text-xs text-gray-500">{aed(wc && wc.ar.overdue)} overdue</div>
          </Section>
          <Section title="Bank statements" to="/uae-full/bank-recon" icon={Upload}>
            <div className="text-xs text-gray-500">Upload and reconcile bank statements</div>
          </Section>
        </div>
      </div>

      <div>
        <h2 className="text-sm font-semibold text-gray-500 uppercase tracking-wide mb-3">Processing, exceptions and approvals</h2>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <Section title="Pending approvals" to="/agent-center" icon={ClipboardCheck}>
            <div className="text-2xl font-bold text-gray-900">{overview ? overview.pending_approvals : String.fromCharCode(8212)}</div>
            <div className="text-xs text-gray-500">Agent-prepared actions awaiting a person</div>
          </Section>
          <Section title="Open exceptions" to="/agent-center" icon={AlertTriangle}>
            <div className="text-2xl font-bold text-gray-900">{overview ? overview.open_findings : String.fromCharCode(8212)}</div>
            <div className="text-xs text-gray-500">{overview ? overview.high_findings : 0} high severity</div>
          </Section>
          <Section title="Bank reconciliation status" to="/bank-recon" icon={Banknote}>
            <div className="text-xs text-gray-500">Workspaces, matches and sign-off</div>
          </Section>
        </div>
      </div>

      <div>
        <h2 className="text-sm font-semibold text-gray-500 uppercase tracking-wide mb-3">Financial position</h2>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <Section title="Working capital" to="/uae-full/working-capital" icon={TrendingUp}>
            <div className="text-2xl font-bold text-gray-900">{aed(wc && wc.net_working_capital)}</div>
            <div className="text-xs text-gray-500">
              Cash {aed(wc && wc.cash_position.gl_balance)} -- runway {wc && wc.cash_runway_weeks != null ? wc.cash_runway_weeks : String.fromCharCode(8212)} weeks
            </div>
          </Section>
          <Section title="AP / AR balances" to="/uae-full/working-capital" icon={Landmark}>
            <div className="text-xs text-gray-500">AP {aed(wc && wc.ap.total)} -- AR {aed(wc && wc.ar.total)}</div>
          </Section>
          <Section title="Month-end close" to="/close" icon={Users}>
            <div className="text-xs text-gray-500">Close checklist and status</div>
          </Section>
        </div>
      </div>

      <div>
        <h2 className="text-sm font-semibold text-gray-500 uppercase tracking-wide mb-3">Reporting and commentary</h2>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <Section title="Financial statements" to="/ifrs-generator" icon={FileText}>
            <div className="text-xs text-gray-500">IFRS statements and readiness</div>
          </Section>
          <Section title="CFO dashboard" to="/cfo-dashboard" icon={TrendingUp}>
            <div className="text-xs text-gray-500">Management accounts and metrics</div>
          </Section>
          <Section title="AI commentary" to="/ai-cfo" icon={Brain}>
            <div className="text-xs text-gray-500">Agent-generated insights and recommendations</div>
          </Section>
        </div>
      </div>
    </div>
  );
}
