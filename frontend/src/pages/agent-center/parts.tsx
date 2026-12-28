import { useCallback, useEffect, useState, type ReactNode } from 'react';
import { errorText } from '../internal-audit/shared';

export const btn = 'rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50';
export const btnPrimary = 'rounded-md bg-slate-900 px-3 py-1.5 text-sm font-medium text-white hover:bg-slate-700 disabled:cursor-not-allowed disabled:opacity-50';
export const inputCls = 'w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:outline-none focus:ring-2 focus:ring-blue-500';
export const th = 'px-3 py-2 text-left text-xs font-semibold text-slate-600';
export const td = 'px-3 py-2 align-top text-sm text-slate-700';

export const when = (iso: string | null | undefined) => {
  if (!iso) return '—';
  const d = new Date(/[zZ]|[+-]\d\d:\d\d$/.test(iso) ? iso : `${iso}Z`);
  return d.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' });
};
export const usd = (n: number) => `$${n.toFixed(n && n < 1 ? 4 : 2)}`;
export const amount = (n: number | null, currency: string) =>
  n == null ? '—' : `${currency} ${n.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
export const words = (s: string) => s.replace(/_/g, ' ');

export function Empty({ children }: { children: ReactNode }) {
  return <p className="py-8 text-center text-sm text-slate-500">{children}</p>;
}

/** Loads data, reloads on demand, and polls while `busy(data)` is true. */
export function useLoad<T>(load: () => Promise<T>, deps: unknown[], busy?: (d: T) => boolean) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState('');
  const [n, setN] = useState(0);
  const reload = useCallback(() => setN((x) => x + 1), []);
  useEffect(() => setData(null), deps); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    let live = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const tick = () =>
      load().then(
        (d) => {
          if (!live) return;
          setData(d);
          setError('');
          if (busy?.(d)) timer = setTimeout(tick, 2500);
        },
        (e) => live && setError(errorText(e, 'Could not load')),
      );
    void tick();
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [...deps, n]); // eslint-disable-line react-hooks/exhaustive-deps
  return { data, error, reload, setError };
}

export type TabProps = { companyId: string; currency: string; changed: () => void; openRun: (id: number) => void; names: Record<string, string> };

/** Light dialog: the shared internal-audit Modal follows the dark card theme, which this page does not use. */
export function Modal({ title, onClose, children, footer }: { title: string; onClose: () => void; children: ReactNode; footer: ReactNode }) {
  useEffect(() => {
    const esc = (e: KeyboardEvent) => e.key === 'Escape' && onClose();
    window.addEventListener('keydown', esc);
    return () => window.removeEventListener('keydown', esc);
  }, [onClose]);
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4" role="dialog" aria-modal="true" aria-label={title}>
      <div className="flex max-h-[90vh] w-full max-w-2xl flex-col rounded-xl border border-slate-200 bg-white shadow-xl">
        <h3 className="border-b border-slate-200 px-6 py-4 font-semibold text-slate-900">{title}</h3>
        <div className="overflow-y-auto">{children}</div>
        <div className="flex justify-end gap-2 border-t border-slate-200 px-6 py-4">{footer}</div>
      </div>
    </div>
  );
}
