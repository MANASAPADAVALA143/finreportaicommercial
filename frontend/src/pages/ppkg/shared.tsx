import { ReactNode, useCallback, useEffect, useState } from 'react';
import { useOutletContext, useSearchParams } from 'react-router-dom';
import type { Fund, Me, Member, PpkgApi, Task } from './api';

export interface PpkgContext {
  api: PpkgApi;
  me: Me;
  nameOf: (userId: string | null) => string;
  members: Member[];
  reloadMembers: () => void;
}

export const usePpkg = () => useOutletContext<PpkgContext>();

/** Load on mount and whenever `key` changes; stale responses are ignored. */
export function useLoad<T>(load: (() => Promise<T>) | null, key: string) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState('');
  const [tick, setTick] = useState(0);
  const [loadedKey, setLoadedKey] = useState(key);
  if (loadedKey !== key) {
    setLoadedKey(key);
    setData(null);
    setError('');
  }
  useEffect(() => {
    let live = true;
    if (load) {
      load().then(
        (d) => { if (live) { setData(d); setError(''); } },
        (e: Error) => { if (live) setError(e.message); },
      );
    }
    return () => { live = false; };
    // `load` is a fresh closure each render; `key` says when it really changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, tick]);
  const reload = useCallback(() => setTick((t) => t + 1), []);
  return { data, error, reload };
}

/** Run a change, show its error, then refresh. */
export function useAction(after: () => void) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const run = useCallback(async (work: () => Promise<unknown>) => {
    setBusy(true);
    setError('');
    try {
      await work();
      return true;
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      return false;
    } finally {
      setBusy(false);
      after();
    }
  }, [after]);
  return { busy, error, run };
}

export const button =
  'rounded-md px-3 py-1.5 text-sm font-medium bg-indigo-600 text-white hover:bg-indigo-700 disabled:opacity-40 disabled:cursor-not-allowed';
export const buttonPlain =
  'rounded-md px-3 py-1.5 text-sm font-medium border border-gray-300 bg-white text-gray-800 hover:bg-gray-50 disabled:opacity-40 disabled:cursor-not-allowed';
export const input = 'rounded-md border border-gray-300 bg-white text-gray-900 px-2.5 py-1.5 text-sm';

export function Card({ title, actions, children }: { title: string; actions?: ReactNode; children: ReactNode }) {
  return (
    <section className="rounded-xl border border-gray-200 bg-white text-gray-900 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
        <h2 className="text-sm font-semibold">{title}</h2>
        {actions}
      </div>
      {children}
    </section>
  );
}

export const ErrorNote = ({ message }: { message: string }) =>
  message ? <div role="alert" className="rounded-md border border-rose-300 bg-rose-50 text-rose-800 text-sm px-3 py-2">{message}</div> : null;

export const Empty = ({ children }: { children: ReactNode }) => <p className="text-sm text-gray-500">{children}</p>;

export const Pill = ({ value }: { value: string }) => {
  const tone = /APPROVED|COMPLETE$|COMPLETED|EXTRACTED|RESOLVED/.test(value)
    ? 'bg-emerald-50 text-emerald-800 border-emerald-300'
    : /ERROR|REJECTED/.test(value)
      ? 'bg-rose-50 text-rose-800 border-rose-300'
      : /WARNING|PENDING|DRAFT|AWAITING|REVIEW|SUBMITTED/.test(value)
        ? 'bg-yellow-50 text-yellow-800 border-yellow-300'
        : 'bg-gray-50 text-gray-700 border-gray-300';
  return <span className={`inline-block rounded-full border px-2 py-0.5 text-xs whitespace-nowrap ${tone}`}>{value.replace(/_/g, ' ')}</span>;
};

export function Table({ head, rows }: { head: string[]; rows: ReactNode[][] }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="text-left text-xs text-gray-500 border-b border-gray-200">
            {head.map((h, i) => <th key={i} className="py-2 pr-3 font-medium">{h}</th>)}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            <tr key={i} className="border-b border-gray-100 align-top">
              {row.map((cell, j) => <td key={j} className="py-2 pr-3">{cell}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** NAV task picker; the choice lives in ?task= so it survives moving between pages. */
export function useTaskChoice() {
  const { api } = usePpkg();
  const [params, setParams] = useSearchParams();
  const tasks = useLoad(() => api.get<Task[]>('/nav-tasks'), 'tasks');
  const funds = useLoad(() => api.get<Fund[]>('/funds'), 'funds');
  const taskId = params.get('task') ?? '';
  const task = tasks.data?.find((t) => t.id === taskId);
  const label = (t: Task) => `${funds.data?.find((f) => f.id === t.fund_id)?.code ?? ''} — ${t.title}`;
  const picker = (
    <div className="flex flex-wrap items-center gap-2">
      <label className="text-sm text-gray-600" htmlFor="ppkg-task">NAV task</label>
      <select id="ppkg-task" className={`${input} min-w-72`} value={task ? taskId : ''}
        onChange={(e) => setParams(e.target.value ? { task: e.target.value } : {})}>
        <option value="">Choose a task…</option>
        {tasks.data?.map((t) => <option key={t.id} value={t.id}>{label(t)}</option>)}
      </select>
      {task && <Pill value={task.status} />}
    </div>
  );
  return { task, tasks, picker, label };
}
