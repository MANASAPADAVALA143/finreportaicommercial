import { useState } from 'react';
import { agentCenterApi, type Agent, type AgentTool, type Overview } from '../../services/agentCenter.service';
import { Card, StatusPill } from '../ai-cfo/parts';
import { ErrorBanner, errorText } from '../internal-audit/shared';
import { Modal, btn, btnPrimary, inputCls, usd, when, words } from './parts';

const ACCESS: Record<AgentTool['action_class'], { label: string; tone: string }> = {
  read: { label: 'Reads', tone: 'bg-slate-100 text-slate-700' },
  analyse: { label: 'Calculates', tone: 'bg-blue-50 text-blue-700' },
  prepare: { label: 'Asks for approval', tone: 'bg-amber-50 text-amber-800' },
  delegate: { label: 'Asks another agent', tone: 'bg-violet-50 text-violet-700' },
  finish: { label: 'Reports', tone: 'bg-slate-100 text-slate-700' },
};

type Props = { companyId: string; overview: Overview; agents: Agent[]; changed: () => void; openRun: (id: number) => void };

export function AgentsTab({ companyId, overview, agents, changed, openRun }: Props) {
  const [configuring, setConfiguring] = useState<Agent | null>(null);
  const [running, setRunning] = useState<Agent | null>(null);
  return (
    <>
      <div className="grid gap-4 lg:grid-cols-2">
        {agents.map((a) => (
          <Card key={a.key} title={a.name} actions={<StatusPill value={a.config.enabled ? 'ready' : 'off'} />}>
            <p className="text-sm text-slate-700">{a.description}</p>
            <dl className="mt-3 grid grid-cols-3 gap-3 text-sm">
              <div><dt className="text-xs text-slate-500">Runs today</dt><dd>{a.runs_today} of {a.config.daily_run_limit}</dd></div>
              <div><dt className="text-xs text-slate-500">Cost today</dt><dd>{usd(a.cost_today_usd)} of {usd(a.config.daily_cost_limit_usd)}</dd></div>
              <div>
                <dt className="text-xs text-slate-500">Last run</dt>
                <dd>{a.last_run ? <button className="text-blue-700 underline" onClick={() => openRun(a.last_run!.id)}>{when(a.last_run.created_at)}</button> : 'Never'}</dd>
              </div>
            </dl>
            <div className="mt-4 flex gap-2">
              <button className={btnPrimary} disabled={!a.config.enabled || !overview.provider.configured || overview.kill_switch.halted} onClick={() => setRunning(a)}>Run</button>
              <button className={btn} onClick={() => setConfiguring(a)}>Configure</button>
            </div>
          </Card>
        ))}
      </div>
      {configuring && <ConfigModal agent={configuring} companyId={companyId} overview={overview} close={() => setConfiguring(null)} saved={() => { setConfiguring(null); changed(); }} />}
      {running && <RunModal agent={running} companyId={companyId} close={() => setRunning(null)} started={(id) => { setRunning(null); changed(); openRun(id); }} />}
    </>
  );
}

function RunModal({ agent, companyId, close, started }: { agent: Agent; companyId: string; close: () => void; started: (id: number) => void }) {
  const [text, setText] = useState(agent.default_request);
  const [key] = useState(() => crypto.randomUUID()); // a double click cannot start two runs
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const run = async () => {
    setBusy(true);
    setError('');
    try {
      started((await agentCenterApi.run(companyId, agent.key, text, key)).id);
    } catch (e) {
      setError(errorText(e, 'Could not start the run'));
      setBusy(false);
    }
  };
  return (
    <Modal title={`Run ${agent.name}`} onClose={close} footer={<><button className={btn} onClick={close}>Cancel</button><button className={btnPrimary} disabled={busy || !text.trim()} onClick={() => void run()}>{busy ? 'Starting…' : 'Run'}</button></>}>
      <div className="space-y-3 p-6">
        <ErrorBanner message={error} />
        <label className="block text-sm font-medium text-slate-700" htmlFor="agent-request">What should it look at?</label>
        <textarea id="agent-request" rows={4} maxLength={4000} className={inputCls} value={text} onChange={(e) => setText(e.target.value)} />
        <p className="text-sm text-slate-600">It can spend up to {usd(agent.config.max_cost_usd)}. It cannot post journals, pay anyone or send email.</p>
      </div>
    </Modal>
  );
}

function ConfigModal({ agent, companyId, overview, close, saved }: { agent: Agent; companyId: string; overview: Overview; close: () => void; saved: () => void }) {
  const { assigned: _a, updated_by, updated_at, ...initial } = agent.config;
  const [c, setC] = useState(initial);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    try {
      await agentCenterApi.setConfig(companyId, agent.key, c);
      saved();
    } catch (e) {
      setError(errorText(e, 'Could not save'));
      setBusy(false);
    }
  };
  const num = (label: string, k: 'max_steps' | 'max_cost_usd' | 'daily_cost_limit_usd' | 'daily_run_limit', step: number) => (
    <label className="block text-sm text-slate-700">
      {label}
      <input type="number" min={step} step={step} className={`${inputCls} mt-1`} value={c[k]} onChange={(e) => setC({ ...c, [k]: Number(e.target.value) })} />
    </label>
  );
  return (
    <Modal title={`Configure ${agent.name}`} onClose={close} footer={<><button className={btn} onClick={close}>Cancel</button><button className={btnPrimary} disabled={busy} onClick={() => void save()}>Save</button></>}>
      <div className="space-y-5 p-6">
        <ErrorBanner message={error} />
        <label className="flex items-center gap-2 text-sm font-medium text-slate-900">
          <input type="checkbox" checked={c.enabled} onChange={(e) => setC({ ...c, enabled: e.target.checked })} />
          Enabled for this company
        </label>
        <div className="grid grid-cols-2 gap-4">
          {num('Cost limit per run (USD)', 'max_cost_usd', 0.01)}
          {num('Cost limit per day (USD)', 'daily_cost_limit_usd', 0.01)}
          {num('Runs per day', 'daily_run_limit', 1)}
          {num('Steps per run', 'max_steps', 1)}
        </div>
        <label className="block text-sm text-slate-700">
          AI model
          <select className={`${inputCls} mt-1`} value={c.model ?? ''} onChange={(e) => setC({ ...c, model: e.target.value || null })}>
            <option value="">Server default ({overview.provider.default_model})</option>
            {overview.models.map((m) => <option key={m}>{m}</option>)}
          </select>
        </label>
        <fieldset>
          <legend className="text-sm font-semibold text-slate-900">Tools it may use</legend>
          <ul className="mt-2 divide-y divide-slate-100 rounded-lg border border-slate-200">
            {agent.tools.map((t) => {
              const fixed = t.action_class === 'finish';
              return (
                <li key={t.name} className="px-3 py-2">
                  <label className="flex items-start gap-3">
                    <input type="checkbox" className="mt-1" disabled={fixed} checked={!c.disabled_tools.includes(t.name)}
                      onChange={(e) => setC({ ...c, disabled_tools: e.target.checked ? c.disabled_tools.filter((x) => x !== t.name) : [...c.disabled_tools, t.name] })} />
                    <span className="min-w-0 flex-1 text-sm">
                      <span className="font-medium text-slate-900">{words(t.name)}</span>
                      <span className={`ml-2 whitespace-nowrap rounded px-1.5 py-0.5 text-xs ${ACCESS[t.action_class].tone}`}>{ACCESS[t.action_class].label}</span>
                      <span className="block text-slate-600">{t.description}</span>
                    </span>
                  </label>
                </li>
              );
            })}
          </ul>
        </fieldset>
        <details>
          <summary className="cursor-pointer text-sm font-semibold text-slate-900">Instructions, version {agent.instructions_version}</summary>
          <p className="mt-2 text-sm text-slate-600">Kept in version control, so they change only with a reviewed release.</p>
          <pre className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap rounded-lg bg-slate-50 p-3 text-xs text-slate-700">{agent.instructions}</pre>
        </details>
        {updated_at && <p className="text-xs text-slate-500">Last changed {when(updated_at)} by {updated_by ?? 'unknown'}</p>}
      </div>
    </Modal>
  );
}
