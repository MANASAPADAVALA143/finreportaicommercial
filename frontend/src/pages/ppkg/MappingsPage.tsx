import { useState } from 'react';
import type { TbMappingMaster } from './api';
import { Card, Empty, ErrorNote, Pill, Table, button, buttonPlain, input, useAction, useLoad, usePpkg } from './shared';

export default function MappingsPage() {
  const { api, me, nameOf } = usePpkg();
  const master = useLoad(() => api.get<TbMappingMaster>('/tb-mappings'), 'mappings');
  const action = useAction(master.reload);
  const [picked, setPicked] = useState<string[]>([]);
  const [note, setNote] = useState('');
  const partner = me.role === 'PARTNER';

  const accounts = master.data?.accounts ?? [];
  const mapped = accounts.filter((a) => a.field_key);
  const unresolved = accounts.filter((a) => !a.field_key);
  const approved = mapped.filter((a) => a.approval_status === 'APPROVED').length;

  const decide = (decision: 'APPROVED' | 'REJECTED') =>
    void action.run(() => api.post('/tb-mappings/decisions', {
      decision,
      note: note || null,
      items: mapped.filter((a) => picked.includes(a.account)).map((a) => ({ account: a.account, signature: a.signature })),
    })).then((ok) => { if (ok) { setPicked([]); setNote(''); } });

  return (
    <>
      <ErrorNote message={action.error || master.error} />
      <Card title={`Accounts mapped to a NAV line (${approved} of ${mapped.length} approved)`} actions={partner && (
        <div className="flex flex-wrap items-center gap-2">
          <button className={buttonPlain} onClick={() => setPicked(picked.length === mapped.length ? [] : mapped.map((a) => a.account))}>
            {picked.length === mapped.length ? 'Clear selection' : 'Select all'}
          </button>
          <input aria-label="Decision note" placeholder="Note (required to reject)" className={input} value={note}
            onChange={(e) => setNote(e.target.value)} />
          <button className={button} disabled={action.busy || !picked.length} onClick={() => decide('APPROVED')}>Approve {picked.length || ''}</button>
          <button className={buttonPlain} disabled={action.busy || !picked.length || !note.trim()} onClick={() => decide('REJECTED')}>Reject</button>
        </div>
      )}>
        {!partner && <Empty>Only a partner can approve or reject mappings.</Empty>}
        <Table head={['', 'Account', 'NAV line', 'Tax treatment', 'Investor allocation', 'Evidence', 'Status']}
          rows={mapped.map((a) => [
            partner ? (
              <input type="checkbox" aria-label={`Select account ${a.account}`} checked={picked.includes(a.account)}
                onChange={(e) => setPicked(e.target.checked ? [...picked, a.account] : picked.filter((x) => x !== a.account))} />
            ) : '',
            <>{a.account}<span className="block text-xs text-gray-500">{a.name} · {a.type} · {a.side}</span></>,
            a.nav_line, a.tax_treatment, a.investor_allocation,
            <span className="text-xs text-gray-600">{a.source}</span>,
            <><Pill value={a.approval_status} />
              {a.decided_by && <span className="block text-xs text-gray-500">{nameOf(a.decided_by)}, {new Date(a.decided_at!).toLocaleDateString()}{a.note ? `: ${a.note}` : ''}</span>}</>,
          ])} />
      </Card>
      <Card title={`Not used in the NAV (${unresolved.length})`}>
        <p className="mb-2 text-xs text-gray-500">No monthly sheet reads these accounts. Their treatment is still to be decided.</p>
        <Table head={['Account', 'Name', 'Fund accounting type']} rows={unresolved.map((a) => [a.account, a.name, a.type])} />
      </Card>
    </>
  );
}
