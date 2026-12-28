import { useState } from 'react';
import { agentCenterApi, type Agent, type Overview, type Trigger, type TriggerInput } from '../../services/agentCenter.service';
import { Card } from '../ai-cfo/parts';
import { ErrorBanner, errorText } from '../internal-audit/shared';
import { Empty, Modal, btn, btnPrimary, inputCls, td, th, usd, useLoad, when, words, type TabProps } from './parts';

const DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];
const hour = (h: number | null) => `${String(h ?? 0).padStart(2, '0')}:00`;

function describe(t: Trigger, events: Record<string, string>) {
  if (t.kind === 'event') return `When ${(events[t.event_type ?? ''] ?? words(t.event_type ?? '')).replace(/^A /, 'a ')}`;
  const day = t.cadence === 'weekly' ? `Every ${DAYS[t.run_day ?? 0]}` : t.cadence === 'monthly' ? `Day ${t.run_day} of each month` : 'Every day';
  return `${day} at ${hour(t.run_hour)} (${t.timezone})`;
}

export function SchedulesTab({ companyId, names, agents, overview }: TabProps & { agents: Agent[]; overview: Overview }) {
  const { data, error, reload, setError } = useLoad(() => agentCenterApi.triggers(companyId), [companyId]);
  const [adding, setAdding] = useState(false);
  const act = async (p: Promise<unknown>) => {
    try {
      await p;
      reload();
    } catch (e) {
      setError(errorText(e, 'Could not save'));
    }
  };
  return (
    <Card title="Scheduled and event-driven runs" actions={<button className={btnPrimary} onClick={() => setAdding(true)}>Add</button>}>
      <ErrorBanner message={error} />
      {data?.length === 0 && <Empty>No schedules. Agents run only when someone starts them.</Empty>}
      <ul className="divide-y divide-slate-100">
        {data?.map((t) => {
          const { id, next_run_at, last_run_at, last_error, ...input } = t;
          return (
            <li key={id} className="flex flex-wrap items-center justify-between gap-3 py-3 first:pt-0">
              <div className="text-sm">
                <p className="font-medium text-slate-900">{names[t.agent_key] ?? t.agent_key}</p>
                <p className="text-slate-600">{describe(t, overview.events)}{t.enabled ? '' : ' · paused'}</p>
                <p className="text-xs text-slate-500">{next_run_at && t.enabled ? `Next ${when(next_run_at)}, your time. ` : ''}Last {when(last_run_at)}.</p>
                {last_error && <p className="text-xs text-red-700">Did not run: {last_error}</p>}
              </div>
              <div className="flex gap-2">
                <button className={btn} onClick={() => void act(agentCenterApi.editTrigger(companyId, id, { ...input, enabled: !t.enabled }))}>{t.enabled ? 'Pause' : 'Resume'}</button>
                <button className={btn} onClick={() => window.confirm('Remove this schedule?') && void act(agentCenterApi.removeTrigger(companyId, id))}>Remove</button>
              </div>
            </li>
          );
        })}
      </ul>
      {adding && <AddTrigger {...{ companyId, agents, overview }} close={() => setAdding(false)} saved={() => { setAdding(false); reload(); }} />}
    </Card>
  );
}

function AddTrigger({ companyId, agents, overview, close, saved }: { companyId: string; agents: Agent[]; overview: Overview; close: () => void; saved: () => void }) {
  const [t, setT] = useState<TriggerInput>({ agent_key: agents[0].key, kind: 'schedule', event_type: null, cadence: 'daily', run_day: null, run_hour: 7, timezone: 'Asia/Dubai', request_text: null, enabled: true });
  const [error, setError] = useState('');
  const agent = agents.find((a) => a.key === t.agent_key)!;
  const when_ = t.kind === 'event' ? `event:${t.event_type}` : t.cadence!;
  const pick = (v: string) =>
    v.startsWith('event:')
      ? setT({ ...t, kind: 'event', event_type: v.slice(6), cadence: null, run_day: null, run_hour: null })
      : setT({ ...t, kind: 'schedule', event_type: null, cadence: v as TriggerInput['cadence'], run_day: v === 'weekly' ? 0 : v === 'monthly' ? 1 : null, run_hour: t.run_hour ?? 7 });
  const save = () => agentCenterApi.addTrigger(companyId, t).then(saved, (e) => setError(errorText(e, 'Could not save')));
  return (
    <Modal title="Add a schedule" onClose={close} footer={<><button className={btn} onClick={close}>Cancel</button><button className={btnPrimary} onClick={() => void save()}>Add</button></>}>
      <div className="grid gap-4 p-6 text-sm text-slate-700 sm:grid-cols-2">
        <div className="sm:col-span-2 empty:hidden"><ErrorBanner message={error} /></div>
        <label>Agent<select className={`${inputCls} mt-1`} value={t.agent_key} onChange={(e) => setT({ ...t, agent_key: e.target.value })}>{agents.map((a) => <option key={a.key} value={a.key}>{a.name}</option>)}</select></label>
        <label>Runs<select className={`${inputCls} mt-1`} value={when_} onChange={(e) => pick(e.target.value)}>
          <option value="daily">Every day</option><option value="weekly">Every week</option><option value="monthly">Every month</option>
          {Object.entries(overview.events).map(([k, l]) => <option key={k} value={`event:${k}`}>When {l.replace(/^A /, 'a ')}</option>)}
        </select></label>
        {t.cadence === 'weekly' && <label>Day<select className={`${inputCls} mt-1`} value={t.run_day ?? 0} onChange={(e) => setT({ ...t, run_day: Number(e.target.value) })}>{DAYS.map((d, i) => <option key={d} value={i}>{d}</option>)}</select></label>}
        {t.cadence === 'monthly' && <label>Day of the month<select className={`${inputCls} mt-1`} value={t.run_day ?? 1} onChange={(e) => setT({ ...t, run_day: Number(e.target.value) })}>{Array.from({ length: 28 }, (_, i) => <option key={i}>{i + 1}</option>)}</select></label>}
        {t.kind === 'schedule' && <>
          <label>Hour<select className={`${inputCls} mt-1`} value={t.run_hour ?? 7} onChange={(e) => setT({ ...t, run_hour: Number(e.target.value) })}>{Array.from({ length: 24 }, (_, i) => <option key={i} value={i}>{hour(i)}</option>)}</select></label>
          <label>Time zone<input className={`${inputCls} mt-1`} value={t.timezone} onChange={(e) => setT({ ...t, timezone: e.target.value })} /></label>
        </>}
        <label className="sm:col-span-2">Request<textarea rows={3} className={`${inputCls} mt-1`} placeholder={agent.default_request} value={t.request_text ?? ''} onChange={(e) => setT({ ...t, request_text: e.target.value })} /></label>
        {!agent.config.enabled && <p className="text-amber-800 sm:col-span-2">{agent.name} is off for this company, so this will not run until you enable it.</p>}
      </div>
    </Modal>
  );
}

export function UsageTab({ companyId, names }: TabProps) {
  const { data: u, error } = useLoad(() => agentCenterApi.usage(companyId), [companyId]);
  if (!u) return <><ErrorBanner message={error} />{!error && <Empty>Loading…</Empty>}</>;
  const table = (title: string, first: string, rows: { label: string; runs: number; input_tokens: number; output_tokens: number; cost_usd: number }[]) => (
    <Card title={title}>
      {rows.length === 0 ? <Empty>No runs in the last {u.days} days.</Empty> : (
        <div className="overflow-x-auto"><table className="w-full">
          <thead><tr className="border-b border-slate-200"><th className={th}>{first}</th>{['Runs', 'Tokens in', 'Tokens out', 'Cost'].map((h) => <th key={h} className={`${th} !text-right`}>{h}</th>)}</tr></thead>
          <tbody>{rows.map((r) => <tr key={r.label} className="border-b border-slate-100"><td className={td}>{r.label}</td>{[r.runs.toLocaleString(), r.input_tokens.toLocaleString(), r.output_tokens.toLocaleString(), usd(r.cost_usd)].map((v, i) => <td key={i} className={`${td} text-right tabular-nums`}>{v}</td>)}</tr>)}</tbody>
        </table></div>
      )}
    </Card>
  );
  return (
    <div className="space-y-4">
      {table(`By agent, last ${u.days} days`, 'Agent', [...u.by_agent.map((r) => ({ ...r, label: names[r.agent_key] ?? r.agent_key })), ...(u.by_agent.length ? [{ ...u.total, label: 'Total' }] : [])])}
      {table('By model', 'Model', u.by_model.map((r) => ({ ...r, label: r.model ?? 'Not started' })))}
      {table('By day', 'Day', u.by_day.map((r) => ({ ...r, label: r.day })))}
      <p className="text-xs text-slate-500">{u.prices_note}{u.has_estimates ? ' Some runs used a model with no listed price and are charged here at the highest rate.' : ''}</p>
    </div>
  );
}

export function AuditTab({ companyId }: TabProps) {
  const { data, error } = useLoad(() => agentCenterApi.audit(companyId), [companyId]);
  return (
    <Card title="Audit log">
      <ErrorBanner message={error} />
      {data?.length === 0 && <Empty>No agent activity yet.</Empty>}
      {!!data?.length && (
        <div className="overflow-x-auto"><table className="w-full">
          <thead><tr className="border-b border-slate-200">{['When', 'Who', 'What', 'Details'].map((h) => <th key={h} className={th}>{h}</th>)}</tr></thead>
          <tbody>{data.map((a) => (
            <tr key={a.id} className="border-b border-slate-100">
              <td className={`${td} whitespace-nowrap`}>{when(a.created_at)}</td><td className={td}>{a.user_email ?? 'System'}</td>
              <td className={td}>{words(a.action.replace(/^agent\./, '').replace(/\./g, ' '))} {a.entity_id && `#${a.entity_id}`}</td>
              <td className={`${td} max-w-md break-all text-xs`}>{JSON.stringify(a.details)}</td>
            </tr>
          ))}</tbody>
        </table></div>
      )}
    </Card>
  );
}
