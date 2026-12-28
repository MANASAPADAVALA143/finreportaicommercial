import { useState } from 'react';
import { agentCenterApi, type AgentFinding, type Approval, type Overview } from '../../services/agentCenter.service';
import { Card, SeverityBadge, StatusPill } from '../ai-cfo/parts';
import { ErrorBanner, errorText } from '../internal-audit/shared';
import { Empty, amount, btn, btnPrimary, inputCls, useLoad, when, type TabProps } from './parts';

function Filter({ value, set, options }: { value: string; set: (v: string) => void; options: [string, string][] }) {
  return (
    <select aria-label="Show" className="rounded-md border border-slate-300 px-2 py-1 text-sm" value={value} onChange={(e) => set(e.target.value)}>
      {options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
    </select>
  );
}

export function ApprovalsTab({ companyId, currency, changed, openRun, names, overview }: TabProps & { overview: Overview }) {
  const [status, setStatus] = useState('pending');
  const { data, error, reload } = useLoad(() => agentCenterApi.approvals(companyId, status), [companyId, status]);
  return (
    <Card title="Approvals" actions={<Filter value={status} set={setStatus} options={[['pending', 'Waiting'], ['all', 'All']]} />}>
      <ErrorBanner message={error} />
      {data?.length === 0 && <Empty>{status === 'pending' ? 'Nothing is waiting for approval.' : 'No requests yet.'}</Empty>}
      <ul className="space-y-4">
        {data?.map((a) => <ApprovalItem key={a.id} a={a} {...{ companyId, currency, openRun, names }} effect={overview.action_types[a.action_type]?.effect ?? ''} done={() => { reload(); changed(); }} />)}
      </ul>
    </Card>
  );
}

function ApprovalItem({ a, companyId, currency, openRun, names, effect, done }: Omit<TabProps, 'changed'> & { a: Approval; effect: string; done: () => void }) {
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const decide = async (d: 'approve' | 'reject') => {
    setBusy(true);
    setError('');
    try {
      await agentCenterApi.decide(companyId, a.id, d, note);
      done();
    } catch (e) {
      setError(errorText(e, 'Could not record the decision'));
      setBusy(false);
    }
  };
  const failed = a.status === 'failed' ? String(a.result_json?.error ?? '') : '';
  return (
    <li className="rounded-lg border border-slate-200 p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <h4 className="text-sm font-semibold text-slate-900">{a.title}</h4>
        <div className="flex items-center gap-3 text-sm tabular-nums">{amount(a.amount, currency)}<StatusPill value={a.status} /></div>
      </div>
      <p className="mt-2 text-sm text-slate-700">{a.rationale}</p>
      <Payload a={a} currency={currency} />
      <p className="mt-3 text-sm text-slate-600"><span className="font-medium">If approved:</span> {effect}</p>
      <p className="mt-1 text-xs text-slate-500">
        From {names[a.agent_key] ?? a.agent_key}, {when(a.created_at)}.{' '}
        {a.execution_id && <button className="text-blue-700 underline" onClick={() => openRun(a.execution_id!)}>See the evidence</button>}
        {a.status === 'pending' ? ` Expires ${when(a.expires_at)}.` : a.decided_by ? ` Decided by ${a.decided_by}, ${when(a.decided_at)}.` : ''}
      </p>
      <div className="mt-3 space-y-3 empty:hidden">
        <ErrorBanner message={error || failed} />
        {a.status === 'pending' && (
          <div className="flex flex-wrap items-center gap-2">
            <input aria-label="Note" placeholder="Note (optional)" maxLength={1000} className={`${inputCls} max-w-sm`} value={note} onChange={(e) => setNote(e.target.value)} />
            <button className={btnPrimary} disabled={busy || a.own_request} onClick={() => void decide('approve')}>Approve</button>
            <button className={btn} disabled={busy} onClick={() => void decide('reject')}>Reject</button>
            {a.own_request && <span className="text-sm text-slate-600">You requested this, so someone else must approve it.</span>}
          </div>
        )}
      </div>
    </li>
  );
}

type Line = { invoice_number: string; amount: number; vendor_name?: string; due_date?: string };

function Payload({ a, currency }: { a: Approval; currency: string }) {
  const p = a.payload_json as Record<string, string | number | null> & { invoices?: Line[]; allocations?: Line[] };
  const lines = p.invoices ?? p.allocations;
  if (a.action_type === 'send_collection_email')
    return (
      <div className="mt-3 rounded-lg bg-slate-50 p-3 text-sm text-slate-800">
        <p>To: {p.to}</p><p>Subject: {p.subject}</p>
        <p className="mt-2 whitespace-pre-wrap">{p.body}</p>
      </div>
    );
  if (a.action_type === 'confirm_bank_match')
    return (
      <dl className="mt-3 grid gap-3 rounded-lg bg-slate-50 p-3 text-sm text-slate-800 sm:grid-cols-2">
        <div><dt className="font-medium">Bank statement</dt><dd>{p.bank_date} · {p.bank_description}</dd></div>
        <div><dt className="font-medium">Ledger {p.ledger_entry}</dt><dd>{p.ledger_date} · {p.ledger_description}</dd></div>
      </dl>
    );
  if (!lines) return null;
  return (
    <ul className="mt-3 rounded-lg bg-slate-50 p-3 text-sm text-slate-800">
      {lines.map((l) => <li key={l.invoice_number} className="flex justify-between gap-3"><span>{l.invoice_number}{l.vendor_name ? ` · ${l.vendor_name}` : ''}{l.due_date ? ` · due ${l.due_date}` : ''}</span><span className="tabular-nums">{amount(l.amount, currency)}</span></li>)}
    </ul>
  );
}

export function FindingsTab({ companyId, currency, changed, openRun, names }: TabProps) {
  const [status, setStatus] = useState('open');
  const { data, error, reload, setError } = useLoad(() => agentCenterApi.findings(companyId, status), [companyId, status]);
  const set = async (f: AgentFinding, s: AgentFinding['status']) => {
    try {
      await agentCenterApi.triage(companyId, f.id, s);
      reload();
      changed();
    } catch (e) {
      setError(errorText(e, 'Could not save'));
    }
  };
  return (
    <Card title="Exceptions and recommendations" actions={<Filter value={status} set={setStatus} options={[['open', 'Open'], ['accepted', 'Accepted'], ['dismissed', 'Dismissed'], ['all', 'All']]} />}>
      <ErrorBanner message={error} />
      {data?.length === 0 && <Empty>Nothing here.</Empty>}
      <ul className="divide-y divide-slate-100">
        {data?.map((f) => (
          <li key={f.id} className="flex flex-wrap gap-4 py-4 first:pt-0">
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2"><SeverityBadge severity={f.severity} /><span className="text-sm font-medium text-slate-900">{f.title}</span></div>
              <p className="mt-1 text-sm text-slate-600">{f.detail}</p>
              {!f.verified && <p className="mt-1 text-sm text-red-700">Evidence not confirmed. Check the records before acting.</p>}
              <p className="mt-1 text-xs text-slate-500">
                {f.kind === 'exception' ? 'Exception' : 'Recommendation'} from {names[f.agent_key] ?? f.agent_key}, {when(f.created_at)}.{' '}
                <button className="text-blue-700 underline" onClick={() => openRun(f.execution_id)}>See the evidence</button>
              </p>
            </div>
            <div className="flex flex-col items-end gap-2">
              <span className="text-sm tabular-nums">{amount(f.amount, currency)}</span>
              {f.status === 'open'
                ? <div className="flex gap-2"><button className={btn} onClick={() => void set(f, 'accepted')}>Accept</button><button className={btn} onClick={() => void set(f, 'dismissed')}>Dismiss</button></div>
                : <button className={btn} onClick={() => void set(f, 'open')}>Reopen</button>}
            </div>
          </li>
        ))}
      </ul>
    </Card>
  );
}
