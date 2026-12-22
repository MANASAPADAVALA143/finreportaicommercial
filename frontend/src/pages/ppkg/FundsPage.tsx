import { FormEvent, useState } from 'react';
import { Link } from 'react-router-dom';
import type { Fund, Period, Person, Role, Task } from './api';
import { Card, Empty, ErrorNote, Pill, Table, button, input, useAction, useLoad, usePpkg } from './shared';

export default function FundsPage() {
  const { api, me, members, reloadMembers } = usePpkg();
  const senior = me.role === 'MANAGER' || me.role === 'PARTNER';
  const funds = useLoad(me.role ? () => api.get<Fund[]>('/funds') : null, 'funds');
  const periods = useLoad(me.role ? () => api.get<Period[]>('/nav-periods') : null, 'periods');
  const tasks = useLoad(me.role ? () => api.get<Task[]>('/nav-tasks') : null, 'tasks');
  const people = useLoad(me.is_owner ? () => api.get<Person[]>('/members/candidates') : null, 'people');
  const action = useAction(() => { funds.reload(); periods.reload(); tasks.reload(); reloadMembers(); });

  const [fund, setFund] = useState({ name: '', code: '' });
  const [period, setPeriod] = useState({ fund_id: '', period_start_date: '', period_end_date: '' });
  const [task, setTask] = useState({ nav_period_id: '', title: '' });

  const fundOf = (id: string) => funds.data?.find((f) => f.id === id);
  const periodLabel = (p: Period) => `${fundOf(p.fund_id)?.code ?? ''}: ${p.period_start_date} to ${p.period_end_date}`;

  const submit = (e: FormEvent, work: () => Promise<unknown>, reset: () => void) => {
    e.preventDefault();
    void action.run(work).then((ok) => { if (ok) reset(); });
  };

  return (
    <>
      <ErrorNote message={action.error || funds.error || periods.error || tasks.error || people.error} />

      {me.is_owner && (
        <Card title="Who can use PPKG">
          <Table head={['Person', 'Email', 'PPKG role']} rows={(people.data ?? []).map((p) => [
            p.name,
            p.email,
            <select aria-label={`PPKG role for ${p.name}`} className={input} disabled={action.busy}
              value={members.find((m) => m.user_id === p.user_id)?.role ?? ''}
              onChange={(e) => void action.run(() => api.put('/members', { user_id: p.user_id, role: e.target.value as Role }))}>
              <option value="" disabled>No access</option>
              <option value="EMPLOYEE">Employee</option>
              <option value="MANAGER">Manager</option>
              <option value="PARTNER">Partner</option>
            </select>,
          ])} />
        </Card>
      )}

      {me.role && (
        <>
          <Card title="Funds">
            {funds.data?.length ? (
              <Table head={['Code', 'Name', 'Currency']} rows={funds.data.map((f) => [f.code, f.name, f.base_currency])} />
            ) : <Empty>No funds yet.</Empty>}
            {senior && (
              <form className="mt-3 flex flex-wrap gap-2"
                onSubmit={(e) => submit(e, () => api.post('/funds', fund), () => setFund({ name: '', code: '' }))}>
                <input required aria-label="Fund code" placeholder="Fund code" className={input} value={fund.code}
                  onChange={(e) => setFund({ ...fund, code: e.target.value })} />
                <input required aria-label="Fund name" placeholder="Fund name" className={`${input} min-w-64`} value={fund.name}
                  onChange={(e) => setFund({ ...fund, name: e.target.value })} />
                <button className={button} disabled={action.busy}>Add fund</button>
              </form>
            )}
          </Card>

          <Card title="NAV periods">
            {periods.data?.length ? (
              <Table head={['Fund', 'From', 'To']} rows={periods.data.map((p) => [fundOf(p.fund_id)?.name ?? '', p.period_start_date, p.period_end_date])} />
            ) : <Empty>No periods yet.</Empty>}
            {senior && (
              <form className="mt-3 flex flex-wrap items-center gap-2"
                onSubmit={(e) => submit(e, () => api.post('/nav-periods', period), () => setPeriod({ fund_id: '', period_start_date: '', period_end_date: '' }))}>
                <select required aria-label="Fund for period" className={input} value={period.fund_id}
                  onChange={(e) => setPeriod({ ...period, fund_id: e.target.value })}>
                  <option value="">Fund…</option>
                  {funds.data?.map((f) => <option key={f.id} value={f.id}>{f.code}</option>)}
                </select>
                <input required type="date" aria-label="Period start" className={input} value={period.period_start_date}
                  onChange={(e) => setPeriod({ ...period, period_start_date: e.target.value })} />
                <input required type="date" aria-label="Period end" className={input} value={period.period_end_date}
                  onChange={(e) => setPeriod({ ...period, period_end_date: e.target.value })} />
                <button className={button} disabled={action.busy}>Add period</button>
              </form>
            )}
          </Card>

          <Card title="NAV tasks">
            {tasks.data?.length ? (
              <Table head={['Task', 'Fund', 'Status', '']} rows={tasks.data.map((t) => [
                t.title,
                fundOf(t.fund_id)?.code ?? '',
                <Pill value={t.status} />,
                <Link className="text-indigo-700 hover:underline" to={`/ppkg/processing?task=${t.id}`}>Open</Link>,
              ])} />
            ) : <Empty>No NAV tasks yet.</Empty>}
            <form className="mt-3 flex flex-wrap gap-2"
              onSubmit={(e) => submit(e, () => api.post('/nav-tasks', {
                ...task, fund_id: periods.data?.find((p) => p.id === task.nav_period_id)?.fund_id,
              }), () => setTask({ nav_period_id: '', title: '' }))}>
              <select required aria-label="Period for task" className={input} value={task.nav_period_id}
                onChange={(e) => setTask({ ...task, nav_period_id: e.target.value })}>
                <option value="">NAV period…</option>
                {periods.data?.map((p) => <option key={p.id} value={p.id}>{periodLabel(p)}</option>)}
              </select>
              <input required aria-label="Task title" placeholder="Task title" className={`${input} min-w-64`} value={task.title}
                onChange={(e) => setTask({ ...task, title: e.target.value })} />
              <button className={button} disabled={action.busy}>Add task</button>
            </form>
          </Card>
        </>
      )}
    </>
  );
}
