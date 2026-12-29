import { useCallback, useEffect, useState } from "react";
import toast from "react-hot-toast";
import { ifrsService, GeneratedStatementPayload } from "../../services/ifrs.service";

type Props = {
  trialBalanceId: number;
};

const STATEMENT_LABELS: Record<string, string> = {
  financial_position: "Statement of Financial Position",
  profit_loss: "Statement of Profit or Loss",
  cash_flows: "Statement of Cash Flows",
  equity: "Statement of Changes in Equity",
  other_comprehensive_income: "Other Comprehensive Income",
};

function ActorPrompt({
  label,
  confirmLabel,
  onConfirm,
  onCancel,
}: {
  label: string;
  confirmLabel: string;
  onConfirm: (actor: string) => Promise<void>;
  onCancel: () => void;
}) {
  const [actor, setActor] = useState("");
  const [busy, setBusy] = useState(false);
  return (
    <div className="mt-2 space-y-2 rounded-lg border border-slate-200 bg-slate-50 p-3">
      <p className="text-xs font-semibold text-slate-700">{label}</p>
      <input
        value={actor}
        onChange={(e) => setActor(e.target.value)}
        placeholder="Your name or email"
        className="w-full rounded border border-slate-300 px-2 py-1 text-xs"
        autoFocus
      />
      <div className="flex gap-2">
        <button
          type="button"
          disabled={!actor.trim() || busy}
          onClick={async () => {
            setBusy(true);
            try {
              await onConfirm(actor.trim());
            } finally {
              setBusy(false);
            }
          }}
          className="rounded bg-emerald-700 px-3 py-1 text-xs font-semibold text-white disabled:opacity-50"
        >
          {confirmLabel}
        </button>
        <button type="button" onClick={onCancel} className="rounded bg-slate-200 px-3 py-1 text-xs font-semibold text-slate-700">
          Cancel
        </button>
      </div>
    </div>
  );
}

export default function ApprovalPanel({ trialBalanceId }: Props) {
  const [loading, setLoading] = useState(false);
  const [statements, setStatements] = useState<Record<string, GeneratedStatementPayload>>({});
  const [activeAction, setActiveAction] = useState<{ statementId: number; kind: "review" | "approve" } | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const data = await ifrsService.getStatements(trialBalanceId);
      setStatements(data.statements || {});
    } catch (e: unknown) {
      const err = e as { response?: { data?: { detail?: string } } };
      toast.error(err?.response?.data?.detail || "Failed to load statements");
    } finally {
      setLoading(false);
    }
  }, [trialBalanceId]);

  useEffect(() => {
    void load();
  }, [load]);

  const entries = Object.entries(statements);

  if (loading) {
    return <div className="rounded-xl border bg-white p-5 text-sm text-slate-500">Loading approval status…</div>;
  }

  if (entries.length === 0) {
    return (
      <div className="rounded-xl border bg-amber-50 p-5 text-sm text-amber-950 ring-1 ring-amber-200">
        No statements have been generated for this trial balance yet. Generate statements before review/approval.
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs text-slate-600">
        Review and approval enforce separation of duties: the person who reviews a statement cannot also approve
        it. Once a statement is approved, it is locked — it is never overwritten or deleted by a later
        regeneration; a new version is created instead.
      </div>
      {entries.map(([type, stmt]) => {
        const label = STATEMENT_LABELS[type] || type;
        const canReview = !stmt.is_locked;
        const canApprove = !stmt.is_locked && !!stmt.reviewed_by;
        return (
          <div key={stmt.statement_id} className="rounded-xl border bg-white p-5 shadow-sm">
            <div className="flex items-center justify-between">
              <div>
                <h3 className="text-sm font-semibold text-slate-900">{label}</h3>
                <p className="text-xs text-slate-500">
                  v{stmt.version ?? 1} · {stmt.status}
                  {stmt.is_locked ? " · locked" : ""}
                </p>
              </div>
              <div className="flex gap-2">
                {canReview && (
                  <button
                    type="button"
                    onClick={() => setActiveAction({ statementId: stmt.statement_id, kind: "review" })}
                    className="rounded bg-blue-600 px-3 py-1.5 text-xs font-semibold text-white"
                  >
                    Mark reviewed
                  </button>
                )}
                {canApprove && (
                  <button
                    type="button"
                    onClick={() => setActiveAction({ statementId: stmt.statement_id, kind: "approve" })}
                    className="rounded bg-emerald-700 px-3 py-1.5 text-xs font-semibold text-white"
                  >
                    Approve
                  </button>
                )}
                {stmt.is_locked && stmt.status === "approved" && (
                  <span className="rounded bg-emerald-100 px-3 py-1.5 text-xs font-semibold text-emerald-800">
                    ✅ Approved
                  </span>
                )}
              </div>
            </div>

            <div className="mt-3 grid grid-cols-2 gap-3 text-xs text-slate-600">
              <div>
                <span className="font-medium text-slate-700">Reviewed by:</span> {stmt.reviewed_by || "—"}
                {stmt.reviewed_at && <span className="text-slate-400"> ({new Date(stmt.reviewed_at).toLocaleString()})</span>}
              </div>
              <div>
                <span className="font-medium text-slate-700">Approved by:</span> {stmt.approved_by || "—"}
                {stmt.approved_at && <span className="text-slate-400"> ({new Date(stmt.approved_at).toLocaleString()})</span>}
              </div>
            </div>

            {activeAction?.statementId === stmt.statement_id && activeAction.kind === "review" && (
              <ActorPrompt
                label="Mark this statement reviewed (locks it against being overwritten by regeneration)"
                confirmLabel="Mark reviewed"
                onConfirm={async (actor) => {
                  try {
                    await ifrsService.reviewStatement(stmt.statement_id, actor);
                    toast.success("Statement marked reviewed");
                    setActiveAction(null);
                    await load();
                  } catch (e: unknown) {
                    const err = e as { response?: { data?: { detail?: string } } };
                    toast.error(err?.response?.data?.detail || "Failed to mark reviewed");
                  }
                }}
                onCancel={() => setActiveAction(null)}
              />
            )}
            {activeAction?.statementId === stmt.statement_id && activeAction.kind === "approve" && (
              <ActorPrompt
                label="Approve this statement (must be a different person from the reviewer)"
                confirmLabel="Approve"
                onConfirm={async (actor) => {
                  try {
                    await ifrsService.approveStatement(stmt.statement_id, actor);
                    toast.success("Statement approved");
                    setActiveAction(null);
                    await load();
                  } catch (e: unknown) {
                    const err = e as { response?: { data?: { detail?: string } } };
                    toast.error(err?.response?.data?.detail || "Failed to approve — reviewer and approver cannot be the same person");
                  }
                }}
                onCancel={() => setActiveAction(null)}
              />
            )}
          </div>
        );
      })}
    </div>
  );
}
