import { useState } from 'react';
import { INPUTS, Mapped, NavDocument, NavException, Output, Stage, latestVersion, TbComparison, PreFeeSelection, RollForward } from './api';
import { Card, Empty, ErrorNote, Pill, Table, button, buttonPlain, input, useAction, useLoad, usePpkg, useTaskChoice } from './shared';

const EDITABLE = ['NOT_STARTED', 'IN_PROGRESS', 'REJECTED'];

export default function ProcessingPage() {
  const { api, me, nameOf } = usePpkg();
  const { task, tasks, picker } = useTaskChoice();
  const id = task?.id ?? '';
  const senior = me.role === 'MANAGER' || me.role === 'PARTNER';

  const documents = useLoad(id ? () => api.get<NavDocument[]>('/documents') : null, id);
  const stages = useLoad(id ? () => api.get<Stage[]>(`/nav-tasks/${id}/processing-stages`) : null, id);
  const mapped = useLoad(id ? () => api.get<Mapped[]>(`/nav-tasks/${id}/mapped-values`) : null, id);
  const exceptions = useLoad(id ? () => api.get<NavException[]>(`/nav-tasks/${id}/validation-exceptions`) : null, id);
  const outputs = useLoad(id ? () => api.get<Output[]>(`/nav-tasks/${id}/output-generations`) : null, id);
  const comparison = useLoad(id ? () => api.get<TbComparison>(`/nav-tasks/${id}/tb-comparison`) : null, id);
  const preFee = useLoad(id ? () => api.get<PreFeeSelection>(`/nav-tasks/${id}/pre-fee-selection`) : null, id);
  const rollForward = useLoad(id ? () => api.get<RollForward>(`/nav-tasks/${id}/roll-forward`) : null, id);
  const action = useAction(() => {
    rollForward.reload(); preFee.reload(); comparison.reload(); tasks.reload(); documents.reload(); stages.reload(); mapped.reload(); exceptions.reload(); outputs.reload();
  });
  const [comments, setComments] = useState<Record<string, string>>({});

  const mine = (documents.data ?? []).filter((d) => d.nav_task_id === id);
  const docFor = (category: string) => mine.find((d) => d.category === category);
  const allUploaded = INPUTS.every((i) => docFor(i.category));
  const setStatus = (to: string) => action.run(() => api.patch(`/nav-tasks/${id}/status`, { to_status: to }));

  return (
    <>
      {picker}
      <ErrorNote message={action.error || tasks.error || documents.error || outputs.error} />
      {!task && <Empty>Choose a NAV task. Tasks are created under Funds &amp; periods.</Empty>}
      {task && (
        <>
          <Card title="1. Source workbooks">
            <div className="grid gap-3 md:grid-cols-3">
              {INPUTS.map(({ category, label }) => {
                const version = latestVersion(docFor(category));
                return (
                  <div key={category} className="rounded-lg border border-gray-200 p-3 text-sm space-y-2">
                    <div className="flex justify-between gap-2">
                      <span className="font-medium">{label}</span>
                      <Pill value={version ? 'UPLOADED' : 'REQUIRED'} />
                    </div>
                    {version && (
                      <p className="text-xs text-gray-500 break-all">
                        {version.original_filename} · v{version.version_number} · {nameOf(version.uploaded_by_user_id)}
                      </p>
                    )}
                    <input type="file" accept=".xlsx,.xlsm" aria-label={`Upload ${label}`} className="text-xs w-full"
                      disabled={action.busy || task.status === 'COMPLETED'}
                      onChange={(e) => {
                        const file = e.target.files?.[0];
                        e.target.value = '';
                        if (file) void action.run(() => api.upload(id, category, file));
                      }} />
                  </div>
                );
              })}
            </div>
            {!['NOT_STARTED', 'IN_PROGRESS', 'COMPLETED'].includes(task.status) && (
              <p className="mt-2 text-xs text-yellow-700">Uploading a new file reopens this task and cancels its review and approval.</p>
            )}
          </Card>

          <Card title="2. Processing" actions={
            <div className="flex flex-wrap gap-2">
              <button className={button} disabled={action.busy || !mine.length || !EDITABLE.includes(task.status)}
                onClick={() => void action.run(() => api.post(`/nav-tasks/${id}/process`))}>Run processing</button>
              {task.status === 'IN_PROGRESS' && (
                <button className={button} disabled={action.busy || !allUploaded}
                  onClick={() => void setStatus('SUBMITTED')}>Submit for review</button>
              )}
              {task.status === 'REJECTED' && (
                <button className={buttonPlain} disabled={action.busy} onClick={() => void setStatus('IN_PROGRESS')}>Reopen</button>
              )}
              {task.status === 'APPROVED' && senior && (
                <button className={button} disabled={action.busy} onClick={() => void setStatus('COMPLETED')}>Mark completed</button>
              )}
            </div>
          }>
            {stages.data?.length
              ? <div className="flex flex-wrap gap-2">{stages.data.map((s) => (
                  <span key={s.id} className="text-xs text-gray-600">{s.stage.replace(/_/g, ' ').toLowerCase()} <Pill value={s.status} /></span>
                ))}</div>
              : <Empty>Not processed yet.</Empty>}
          </Card>

          {!!mapped.data?.length && (
            <Card title="Mapped values">
              <Table head={['Field', 'Status', 'Value', 'Sheet', 'Cell']} rows={mapped.data.map((m) => [
                m.field_label, <Pill value={m.status} />, m.raw_value ?? '—', m.sheet_name ?? '—', m.cell_reference ?? '—',
              ])} />
              <p className="mt-2 text-xs text-gray-500">Only these mapped cells are verified. NAV roll-up, tax and performance fee are not calculated here.</p>
            </Card>
          )}

          {comparison.data?.previous && (
            <Card title="Trial Balance changes by account">
              <p className="mb-2 text-xs text-gray-500">{comparison.data.current} compared with {comparison.data.previous}</p>
              {comparison.data.rows.length ? (
                <Table head={['Account', 'Name', 'Change', 'Previous closing', 'Current closing', 'Row']}
                  rows={comparison.data.rows.map((r) => [
                    r.account, r.name, <Pill value={r.status} />,
                    r.amounts.closing.previous || '—', r.amounts.closing.current || '—', r.current_row ?? '—',
                  ])} />
              ) : <Empty>No account differences.</Empty>}
            </Card>
          )}

          {rollForward.data && (
            <Card title="Pre-fee NAV roll-forward">
              <div className="space-y-2 text-sm">
                <p className="text-xs text-gray-500">
                  Opening NAV plus this period's movements only. Before performance fee and tax. Upload the registrar's
                  post-fee NAV of the last day of the previous period.
                </p>
                <input type="file" accept=".xlsx,.xlsm" aria-label="Upload opening NAV" className="text-xs w-full"
                  disabled={action.busy || task.status === 'COMPLETED'}
                  onChange={(e) => {
                    const file = e.target.files?.[0];
                    e.target.value = '';
                    if (file) void action.run(() => api.upload(id, 'PREVIOUS_POST_FEE_NAV', file));
                  }} />
                {latestVersion(docFor('PREVIOUS_POST_FEE_NAV')) && (
                  <p className="text-xs text-gray-500 break-all">
                    Opening file: {latestVersion(docFor('PREVIOUS_POST_FEE_NAV'))?.original_filename}
                  </p>
                )}
                <Pill value={rollForward.data.status} />
                {rollForward.data.problems.map((p) => <p key={p} className="text-rose-700 text-xs">{p}</p>)}
                {!!rollForward.data.steps?.length && (
                  <>
                    <Table head={['Step', 'Amount (INR)']} rows={[
                      ...rollForward.data.steps.map((x) => [x.label, x.amount.toLocaleString('en-IN')]),
                      [<b>Calculated pre-fee NAV</b>, <b>{rollForward.data.calculated?.toLocaleString('en-IN')}</b>],
                      ['Registrar pre-fee NAV', rollForward.data.registrar?.toLocaleString('en-IN')],
                      ['Difference', rollForward.data.difference?.toLocaleString('en-IN')],
                    ]} />
                    <p className="text-xs text-gray-500">
                      Tax provision in the opening file, not deducted here:{' '}
                      {rollForward.data.opening_tax_provision?.toLocaleString('en-IN')}
                    </p>
                  </>
                )}
              </div>
            </Card>
          )}

          {!!preFee.data?.lines.length && (
            <Card title={`Pre-fee NAV records used (${preFee.data.lines.length})`}>
              <p className="mb-2 text-xs text-gray-500">
                {preFee.data.filename}: latest record of each investor and series. Total NAV{' '}
                {preFee.data.lines.reduce((sum, x) => sum + (x.nav ?? 0), 0).toLocaleString('en-IN', { maximumFractionDigits: 0 })}
              </p>
              <Table head={['ISIN', 'Investor', 'Series', 'Date', 'Row', 'AUM / GAV', 'GAV per unit', 'NAV', 'Status']}
                rows={preFee.data.lines.map((x) => [
                  x.isin || '—', x.investor_code, x.series_code, x.date, x.row,
                  x.aum?.toLocaleString('en-IN') ?? '—', x.gav_per_unit ?? '—', x.nav?.toLocaleString('en-IN') ?? '—',
                  <Pill value={x.status} />,
                ])} />
            </Card>
          )}

          {!!exceptions.data?.length && (
            <Card title="Validation exceptions">
              <Table head={['Severity', 'Description', 'Sheet / cell', 'Status', '']} rows={exceptions.data.map((x) => [
                <Pill value={x.severity} />,
                <>{x.description}{x.resolution_comment && <span className="block text-xs text-gray-500">Resolved: {x.resolution_comment}</span>}</>,
                [x.sheet_name, x.cell_reference].filter(Boolean).join(' / ') || '—',
                <Pill value={x.status} />,
                senior && x.status === 'OPEN' ? (
                  <div className="flex gap-1">
                    <input aria-label="Resolution comment" placeholder="How was it resolved?" className={input}
                      value={comments[x.id] ?? ''} onChange={(e) => setComments({ ...comments, [x.id]: e.target.value })} />
                    <button className={buttonPlain} disabled={action.busy || !comments[x.id]?.trim()}
                      onClick={() => void action.run(() => api.patch(`/validation-exceptions/${x.id}`, {
                        status: 'RESOLVED', resolution_comment: comments[x.id],
                      }))}>Resolve</button>
                  </div>
                ) : '',
              ])} />
            </Card>
          )}

          <Card title="3. NAV output workbook" actions={
            <button className={button} disabled={action.busy || !allUploaded || !mapped.data?.length}
              onClick={() => void action.run(() => api.post(`/nav-tasks/${id}/generate-output`))}>Generate output</button>
          }>
            {outputs.data?.length ? (
              <Table head={['File', 'Status', 'Open exceptions', 'Generated', '']} rows={outputs.data.map((o) => [
                o.filename,
                <><Pill value={o.status} />{!o.is_current && <span className="block text-xs text-yellow-700">Files changed since</span>}</>,
                o.pending_field_count,
                new Date(o.created_at).toLocaleString(),
                <button className={buttonPlain} onClick={() => void action.run(() => api.download(`/output-generations/${o.id}/download`, o.filename))}>Download</button>,
              ])} />
            ) : <Empty>No output yet.</Empty>}
            <p className="mt-2 text-xs text-gray-500">Excel recalculates the reference workbook's formulas when the file is opened.</p>
          </Card>
        </>
      )}
    </>
  );
}
