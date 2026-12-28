import { useState } from 'react';
import { Activity, Bot, CalendarClock, ClipboardCheck, Coins, LayoutDashboard, RefreshCw, ScrollText, AlertTriangle } from 'lucide-react';
import { useCompany } from '../../context/CompanyContext';
import { agentCenterApi } from '../../services/agentCenter.service';
import { GOLD, NAVY } from '../ai-cfo/parts';
import { ErrorBanner } from '../internal-audit/shared';
import { AgentsTab } from './AgentsTab';
import { AuditTab, SchedulesTab, UsageTab } from './OpsTabs';
import { KillSwitchBar } from './KillSwitchBar';
import { Empty, usd, useLoad } from './parts';
import { ApprovalsTab, FindingsTab } from './ReviewTabs';
import { RunsTab } from './RunsTab';

const TABS = [
  ['agents', 'Agents', LayoutDashboard], ['approvals', 'Approvals', ClipboardCheck], ['findings', 'Exceptions', AlertTriangle],
  ['runs', 'Runs', Activity], ['schedules', 'Schedules', CalendarClock], ['usage', 'Usage and cost', Coins], ['audit', 'Audit log', ScrollText],
] as const;
type Tab = (typeof TABS)[number][0];

export default function AgentCenterPage() {
  const { activeCompanyId, activeCompany, loading } = useCompany();
  if (!activeCompanyId) return <div className="p-6"><Empty>{loading ? 'Loading companies…' : 'Select a company in the top banner to manage its agents.'}</Empty></div>;
  return <Centre key={activeCompanyId} companyId={activeCompanyId} company={activeCompany?.company_name ?? ''} currency={activeCompany?.base_currency || 'AED'} />;
}

export function Centre({ companyId, company, currency }: { companyId: string; company: string; currency: string }) {
  const [tab, setTab] = useState<Tab>('agents');
  const [runId, setRunId] = useState<number | null>(null);
  const [refresh, setRefresh] = useState(0);
  const { data, error, reload } = useLoad(async () => {
    const [overview, agents] = await Promise.all([agentCenterApi.overview(companyId), agentCenterApi.agents(companyId)]);
    return { overview, agents };
  }, [companyId]);
  const open = (t: Tab, id: number | null = null) => { setTab(t); setRunId(id); };
  const o = data?.overview;
  const props = {
    companyId, currency, changed: reload, openRun: (id: number) => open('runs', id),
    names: Object.fromEntries((data?.agents ?? []).map((a) => [a.key, a.name])),
  };
  const counts: Partial<Record<Tab, number>> = { approvals: o?.pending_approvals, findings: o?.open_findings };
  const tiles: [string, string, Tab][] = o ? [
    ['Agents enabled', `${o.agents_enabled} of ${o.agents_total}`, 'agents'],
    ['Waiting for approval', String(o.pending_approvals), 'approvals'],
    ['Open exceptions', `${o.open_findings}${o.high_findings ? `, ${o.high_findings} high` : ''}`, 'findings'],
    ['Runs in 30 days', `${o.runs_30d}${o.failed_30d ? `, ${o.failed_30d} failed` : ''}`, 'runs'],
    ['Cost in 30 days', usd(o.cost_30d_usd), 'usage'],
  ] : [];
  return (
    <div className="min-h-screen bg-slate-50">
      <div className="px-6 py-5" style={{ background: NAVY }}>
        <div className="flex items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg" style={{ background: `${GOLD}26` }}><Bot className="h-5 w-5" style={{ color: GOLD }} /></div>
            <div><h1 className="text-lg font-semibold text-white">Agent Management Centre</h1><p className="text-xs text-slate-300">{company}</p></div>
          </div>
          <button aria-label="Refresh" className="rounded-md border border-white/20 p-2 text-slate-200 hover:bg-white/10" onClick={() => { reload(); setRefresh((n) => n + 1); }}><RefreshCw className="h-4 w-4" /></button>
        </div>
        <nav className="mt-4 flex flex-wrap gap-1" role="tablist">
          {TABS.map(([value, label, Icon]) => (
            <button key={value} role="tab" aria-selected={tab === value} onClick={() => open(value)}
              className={`flex items-center gap-1.5 rounded-md px-3 py-1.5 text-sm font-medium ${tab === value ? 'text-slate-900' : 'text-slate-300 hover:bg-white/10 hover:text-white'}`}
              style={tab === value ? { background: GOLD } : undefined}>
              <Icon className="h-3.5 w-3.5" /> {label}{counts[value] ? ` (${counts[value]})` : ''}
            </button>
          ))}
        </nav>
      </div>
      <main className="space-y-4 p-6">
        <ErrorBanner message={error} />
        {o && <KillSwitchBar companyId={companyId} state={o.kill_switch} changed={reload} />}
        {o && !o.provider.configured && <p className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900">No AI provider is set up on the server, so agents cannot run yet. You can still configure them.</p>}
        {o?.provider.mocked && <p className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900">Test mode: agents use mocked AI responses. No AI model is called.</p>}
        {!data && !error && <Empty>Loading…</Empty>}
        {data && o && (
          <>
            {tab === 'agents' && (
              <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
                {tiles.map(([label, value, to]) => (
                  <button key={label} onClick={() => open(to)} className="rounded-xl border border-slate-200 bg-white p-4 text-left shadow-sm hover:border-slate-400">
                    <span className="block text-xs text-slate-500">{label}</span><span className="mt-1 block text-lg font-semibold text-slate-900">{value}</span>
                  </button>
                ))}
              </div>
            )}
            <div key={refresh}>
              {tab === 'agents' && <AgentsTab {...props} overview={o} agents={data.agents} />}
              {tab === 'approvals' && <ApprovalsTab {...props} overview={o} />}
              {tab === 'findings' && <FindingsTab {...props} />}
              {tab === 'runs' && <RunsTab {...props} runId={runId} close={() => setRunId(null)} />}
              {tab === 'schedules' && <SchedulesTab {...props} overview={o} agents={data.agents} />}
              {tab === 'usage' && <UsageTab {...props} />}
              {tab === 'audit' && <AuditTab {...props} />}
            </div>
          </>
        )}
      </main>
    </div>
  );
}
