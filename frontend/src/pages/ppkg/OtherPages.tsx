import { Link } from 'react-router-dom';
import { AuditEntry, NavDocument, NavException, Overview, latestVersion } from './api';
import { Card, Empty, ErrorNote, Pill, Table, buttonPlain, useAction, useLoad, usePpkg, useTaskChoice } from './shared';

const money = (v: number | null) => (v === null ? 'Not available' : v.toLocaleString(undefined, { maximumFractionDigits: 2 }));

export function OverviewPage() {
  const { api } = usePpkg();
  const { task, picker } = useTaskChoice();
  const id = task?.id ?? '';
  const overview = useLoad(id ? () => api.get<Overview>(`/nav-tasks/${id}/fund-overview`) : null, id);
  const d = overview.data;
  return (
    <>
      {picker}
      <ErrorNote message={overview.error} />
      {!task && <Empty>Choose a NAV task.</Empty>}
      {d && (
        <>
          {d.warnings.map((w) => <p key={w} className="text-sm text-yellow-700">{w}</p>)}
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {([
              ['Total income', d.total_income], ['Total expenses', d.total_expenses],
              ['Unrealised gain', d.total_unrealised_gain], ['Realised gain / loss', d.realised_gain_loss],
              ['Total investments', d.total_investments], ['Total liabilities', d.total_liabilities],
              ['Performance fee (TB)', d.performance_fee_tb_sourced],
              ['Performance fee (pre-fee NAV)', d.performance_fee_prefee_nav_sourced],
            ] as [string, number | null][]).map(([label, value]) => (
              <div key={label} className="rounded-xl border border-gray-200 bg-white p-4">
                <p className="text-xs text-gray-500">{label}</p>
                <p className="text-lg font-semibold">{money(value)}</p>
              </div>
            ))}
          </div>
          {d.performance_fee_mismatch && (
            <ErrorNote message="The performance fee in the trial balance does not match the pre-fee NAV report. Check both source files." />
          )}
          <Card title="Portfolio allocation">
            {d.portfolio_allocation.length ? (
              <Table head={['Section', 'Cost', 'Market value', 'Unrealised gain']} rows={d.portfolio_allocation.map((s) => [
                s.section, money(s.total_cost), money(s.market_value), money(s.unrealised_gain),
              ])} />
            ) : <Empty>Not available.</Empty>}
          </Card>
          <Card title="Pre-fee NAV totals">
            <Table head={['Column', 'Total', 'Rows']} rows={d.pre_fee_nav_columns.map((c) => [c.label, money(c.total), c.row_count])} />
          </Card>
        </>
      )}
    </>
  );
}

export function ReconciliationPage() {
  const { api } = usePpkg();
  const { tasks, label } = useTaskChoice();
  const exceptions = useLoad(() => api.get<NavException[]>('/validation-exceptions?limit=500'), 'exceptions');
  return (
    <Card title="Open validation exceptions">
      <ErrorNote message={exceptions.error} />
      {exceptions.data?.length ? (
        <Table head={['Task', 'Severity', 'Description', 'Sheet / cell']} rows={exceptions.data.map((x) => {
          const task = tasks.data?.find((t) => t.id === x.nav_task_id);
          return [
            <Link className="text-indigo-700 hover:underline" to={`/ppkg/processing?task=${x.nav_task_id}`}>{task ? label(task) : 'Open task'}</Link>,
            <Pill value={x.severity} />,
            x.description,
            [x.sheet_name, x.cell_reference].filter(Boolean).join(' / ') || '—',
          ];
        })} />
      ) : <Empty>No open exceptions.</Empty>}
    </Card>
  );
}

export function DocumentsPage() {
  const { api, nameOf } = usePpkg();
  const { tasks, label } = useTaskChoice();
  const documents = useLoad(() => api.get<NavDocument[]>('/documents'), 'documents');
  const action = useAction(documents.reload);
  return (
    <Card title="Source documents">
      <ErrorNote message={action.error || documents.error} />
      {documents.data?.length ? (
        <Table head={['Task', 'Type', 'Latest file', 'Version', 'Uploaded by', '']} rows={documents.data.map((d) => {
          const v = latestVersion(d);
          const task = tasks.data?.find((t) => t.id === d.nav_task_id);
          return [
            task ? label(task) : '',
            d.category.replace(/_/g, ' ').toLowerCase(),
            v?.original_filename ?? '—',
            v?.version_number ?? '—',
            v ? nameOf(v.uploaded_by_user_id) : '—',
            v ? <button className={buttonPlain} onClick={() => void action.run(() => api.download(`/documents/${d.id}/download`, v.original_filename))}>Download</button> : '',
          ];
        })} />
      ) : <Empty>No documents yet.</Empty>}
    </Card>
  );
}

export function HistoryPage() {
  const { api, me, nameOf } = usePpkg();
  const senior = me.role === 'MANAGER' || me.role === 'PARTNER';
  const logs = useLoad(senior ? () => api.get<AuditEntry[]>('/audit-logs?limit=300') : null, 'logs');
  if (!senior) return <Empty>History is visible to managers and partners.</Empty>;
  return (
    <Card title="Processing history">
      <ErrorNote message={logs.error} />
      {logs.data?.length ? (
        <Table head={['When', 'Who', 'Action', 'Record']} rows={logs.data.map((l) => [
          new Date(l.created_at).toLocaleString(), nameOf(l.user_id), l.action.replace(/_/g, ' ').toLowerCase(), l.entity_type.replace(/_/g, ' '),
        ])} />
      ) : <Empty>Nothing recorded yet.</Empty>}
    </Card>
  );
}
