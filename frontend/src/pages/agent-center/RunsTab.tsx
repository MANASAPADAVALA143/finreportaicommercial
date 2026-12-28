import { useState } from 'react';
import { agentCenterApi, type Run, type RunDetail } from '../../services/agentCenter.service';
import { Card, SeverityBadge, StatusPill } from '../ai-cfo/parts';
import { ErrorBanner, errorText } from '../internal-audit/shared';
import { Empty, amount, btn, td, th, usd, useLoad, when, words, type TabProps } from './parts';

const active = (r: { status: string }) => r.status === 'queued' || r.status === 'running';
const STARTED: Record<Run['trigger'], string> = { manual: 'By a person', schedule: 'On schedule', event: 'By an event', agent: 'By the CFO agent' };

export function RunsTab({ companyId, currency, changed, names, openRun, runId, close }: TabProps & { runId: number | null; close: () => void }) {
  const { data, error } = useLoad(() => agentCenterApi.runs(companyId), [companyId, runId], (d) => d.some(active));
  if (runId != null) return <RunView key={runId} id={runId} {...{ companyId, currency, changed, names, openRun, close }} />;
  return (
    <Card title="Execution history">
      <ErrorBanner message={error} />
      {data?.length === 0 && <Empty>No runs yet. Enable an agent, then run it.</Empty>}
      {!!data?.length && (
        <div className="overflow-x-auto">
          <table className="w-full">
            <thead><tr className="border-b border-slate-200">{['Agent', 'Request', 'Started', 'How', 'Status', 'Cost'].map((h) => <th key={h} className={th}>{h}</th>)}</tr></thead>
            <tbody>
              {data.map((r) => (
                <tr key={r.id} className="border-b border-slate-100">
                  <td className={td}><button className="text-left text-blue-700 underline" onClick={() => openRun(r.id)}>{names[r.agent_key] ?? r.agent_key}</button></td>
                  <td className={`${td} max-w-md`}><span className="line-clamp-2">{r.request_text}</span></td>
                  <td className={`${td} whitespace-nowrap`}>{when(r.created_at)}</td>
                  <td className={`${td} whitespace-nowrap`}>{STARTED[r.trigger]}</td>
                  <td className={td}><StatusPill value={r.status} />{r.error && <span className="mt-1 block text-xs text-red-700">{r.error}</span>}</td>
                  <td className={`${td} text-right tabular-nums`}>{r.provider === 'mock' ? 'Mocked' : usd(r.cost_usd)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}

function RunView({ id, companyId, currency, changed, names, openRun, close }: TabProps & { id: number; close: () => void }) {
  const { data: r, error, reload, setError } = useLoad<RunDetail>(async () => {
    const d = await agentCenterApi.runDetail(companyId, id);
    if (!active(d)) changed();
    return d;
  }, [companyId, id], active);
  const [stopping, setStopping] = useState(false);
  const stop = async () => {
    setStopping(true);
    try {
      await agentCenterApi.cancel(companyId, id);
      reload();
    } catch (e) {
      setError(errorText(e, 'Could not stop the run'));
    }
  };
  if (!r) return <><ErrorBanner message={error} /><Empty>{error ? '' : 'Loading…'}</Empty></>;
  const tokens = r.input_tokens + r.cache_read_tokens + r.cache_write_tokens;
  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <button className={btn} onClick={close}>All runs</button>
        {active(r) && <button className={btn} disabled={stopping} onClick={() => void stop()}>{stopping ? 'Stopping…' : 'Stop'}</button>}
      </div>
      <ErrorBanner message={error || r.error || ''} />
      {r.provider === 'mock' && <p className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900">Mocked run. No AI model was called; this only shows that the framework works.</p>}
      <Card title={names[r.agent_key] ?? r.agent_key} actions={<StatusPill value={r.status} />}>
        <p className="text-sm text-slate-600">{r.request_text}</p>
        {active(r) && <p className="mt-4 text-sm text-slate-700">Working. {r.steps} tool calls so far.</p>}
        {r.output_json && <p className="mt-4 max-w-3xl whitespace-pre-wrap text-base leading-relaxed text-slate-900">{r.output_json.summary}</p>}
        {r.verification_json && !r.verification_json.ok && (
          <p className="mt-4 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-800">
            Check before use. Some of this answer does not match the records it read{r.verification_json.figures.length ? `: ${r.verification_json.figures.join(', ')}` : ''}.
          </p>
        )}
        {!!r.output_json?.limitations.length && (
          <div className="mt-4 text-sm text-slate-700"><h4 className="font-semibold">Limits of this answer</h4><ul className="list-disc pl-5">{r.output_json.limitations.map((l) => <li key={l}>{l}</li>)}</ul></div>
        )}
      </Card>
      {!!r.findings.length && (
        <Card title="Findings and recommendations">
          <ul className="divide-y divide-slate-100">
            {r.findings.map((f) => (
              <li key={f.id} className="py-3 first:pt-0 last:pb-0">
                <div className="flex flex-wrap items-center gap-2"><SeverityBadge severity={f.severity} /><span className="text-sm font-medium text-slate-900">{f.title}</span><span className="ml-auto text-sm tabular-nums">{amount(f.amount, currency)}</span></div>
                <p className="mt-1 text-sm text-slate-600">{f.detail}</p>
                {!f.verified && <p className="mt-1 text-sm text-red-700">Evidence not confirmed</p>}
              </li>
            ))}
          </ul>
        </Card>
      )}
      {!!r.approvals.length && <Card title="Requests for approval"><ul className="space-y-2 text-sm">{r.approvals.map((a) => <li key={a.id} className="flex justify-between gap-3">{a.title}<StatusPill value={a.status} /></li>)}</ul></Card>}
      {!!r.children.length && <Card title="Specialists consulted"><ul className="space-y-2 text-sm">{r.children.map((c) => <li key={c.id} className="flex justify-between gap-3"><button className="text-blue-700 underline" onClick={() => openRun(c.id)}>{names[c.agent_key] ?? c.agent_key}</button><StatusPill value={c.status} /></li>)}</ul></Card>}
      <Card title="What it did">
        <ol className="divide-y divide-slate-100">
          {r.tool_calls.map((t) => (
            <li key={t.id} className="py-2">
              <details>
                <summary className="cursor-pointer text-sm text-slate-800">
                  {t.step}. {words(t.tool_name)}
                  {t.outcome !== 'ok' && <span className="ml-2 rounded bg-red-50 px-1.5 py-0.5 text-xs text-red-700">{t.outcome === 'denied' ? 'Refused' : 'Error'}</span>}
                </summary>
                <pre className="mt-2 max-h-60 overflow-auto whitespace-pre-wrap break-all rounded bg-slate-50 p-3 text-xs text-slate-700">{JSON.stringify(t.input_json)}{'\n\n'}{t.output_summary}</pre>
              </details>
            </li>
          ))}
        </ol>
        <p className="mt-3 text-xs text-slate-500">
          Requested by {r.requested_by ?? 'unknown'}. Started {when(r.started_at)}, finished {when(r.finished_at)}. Model {r.model ?? '—'}, instructions {r.instructions_version ?? '—'}. {tokens.toLocaleString()} tokens in, {r.output_tokens.toLocaleString()} out, {usd(r.cost_usd)}{r.cost_estimated ? ' (estimated)' : ''}.
        </p>
      </Card>
    </div>
  );
}
