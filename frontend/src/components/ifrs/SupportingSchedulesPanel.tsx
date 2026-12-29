import { useEffect, useState } from "react";
import toast from "react-hot-toast";
import { ifrsService } from "../../services/ifrs.service";

type ScheduleRow = {
  category: string;
  currency: string;
  opening_balance: number;
  closing_balance: number;
  net_movement: number;
  movement_type: "net";
  note: string;
};

type Props = {
  trialBalanceId: number;
};

function fmt(n: number): string {
  return n.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

export default function SupportingSchedulesPanel({ trialBalanceId }: Props) {
  const [loading, setLoading] = useState(false);
  const [hasComparative, setHasComparative] = useState(false);
  const [priorPeriodEnd, setPriorPeriodEnd] = useState<string | null>(null);
  const [rows, setRows] = useState<ScheduleRow[]>([]);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    ifrsService
      .getSupportingSchedules(trialBalanceId)
      .then((data) => {
        if (cancelled) return;
        setHasComparative(data.has_comparative);
        setPriorPeriodEnd(data.prior_period_end);
        setRows(data.schedules as ScheduleRow[]);
      })
      .catch((e: unknown) => {
        const err = e as { response?: { data?: { detail?: string } } };
        toast.error(err?.response?.data?.detail || "Failed to load supporting schedules");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [trialBalanceId]);

  if (loading) {
    return <div className="rounded-xl border bg-white p-5 text-sm text-slate-500">Loading supporting schedules…</div>;
  }

  if (!hasComparative) {
    return (
      <div className="rounded-xl border bg-amber-50 p-5 text-sm text-amber-950 ring-1 ring-amber-200">
        <p className="font-semibold">No comparative period on file</p>
        <p className="mt-1">
          Supporting schedules show the movement between this trial balance and a linked prior-period trial
          balance. This trial balance has no prior period linked, so no movement schedule can be shown — not
          the same as a confirmed zero movement.
        </p>
      </div>
    );
  }

  return (
    <div className="rounded-xl border bg-white p-5 shadow-sm">
      <div className="flex items-center justify-between">
        <h2 className="text-lg font-semibold text-slate-900">Supporting schedules — net movement</h2>
        {priorPeriodEnd && <span className="text-xs text-slate-500">vs. period ended {priorPeriodEnd}</span>}
      </div>
      <p className="mt-1 text-xs text-slate-500">
        Opening and closing balances come from this trial balance and its linked comparative period. Only the
        net movement is shown — a trial balance has no transaction-level detail, so a breakdown into specific
        causes (additions vs. disposals, new borrowings vs. repayments, etc.) is not available and is never
        estimated.
      </p>
      {rows.length === 0 ? (
        <p className="mt-4 text-sm text-slate-400">No category had any balance in either period.</p>
      ) : (
        <div className="mt-4 overflow-x-auto text-sm">
          <table className="w-full border-collapse text-left">
            <thead>
              <tr className="border-b text-slate-500">
                <th className="py-2 pr-4">Category</th>
                <th className="py-2 pr-4 text-right">Opening</th>
                <th className="py-2 pr-4 text-right">Closing</th>
                <th className="py-2 pr-4 text-right">Net movement</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.category} className="border-b border-slate-100" title={r.note}>
                  <td className="py-2 pr-4 font-medium text-slate-800">{r.category}</td>
                  <td className="py-2 pr-4 text-right tabular-nums">
                    {r.currency} {fmt(r.opening_balance)}
                  </td>
                  <td className="py-2 pr-4 text-right tabular-nums">
                    {r.currency} {fmt(r.closing_balance)}
                  </td>
                  <td
                    className={`py-2 pr-4 text-right tabular-nums font-semibold ${
                      r.net_movement > 0 ? "text-emerald-700" : r.net_movement < 0 ? "text-red-700" : "text-slate-500"
                    }`}
                  >
                    {r.net_movement > 0 ? "+" : ""}
                    {fmt(r.net_movement)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
