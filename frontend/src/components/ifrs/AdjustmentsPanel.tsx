import { useEffect, useMemo, useState } from "react";
import toast from "react-hot-toast";
import {
  AdjustedTbJournalLine,
  AdjustedTrialBalance,
  AdjustmentCategory,
  AdjustmentJournal,
  AdjustmentJournalLineInput,
  AdjustmentStatus,
  ifrsService,
} from "../../services/ifrs.service";
import { formatApiError } from "../../utils/apiError";

type Props = {
  trialBalanceId: number;
};

const CATEGORIES: AdjustmentCategory[] = [
  "accrual",
  "prepayment",
  "provision",
  "depreciation",
  "amortisation",
  "reclassification",
  "error_correction",
  "tax",
  "fx",
  "other",
];

const STATUS_BADGE: Record<AdjustmentStatus, string> = {
  draft: "bg-slate-100 text-slate-700 ring-slate-200",
  submitted: "bg-amber-100 text-amber-800 ring-amber-200",
  approved: "bg-emerald-100 text-emerald-800 ring-emerald-200",
  rejected: "bg-rose-100 text-rose-800 ring-rose-200",
  reversed: "bg-violet-100 text-violet-800 ring-violet-200",
};

function money(n: number): string {
  return n.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

type DraftLine = AdjustmentJournalLineInput & { _key: string };

function emptyLine(): DraftLine {
  return { _key: Math.random().toString(36).slice(2), gl_code: "", debit_amount: 0, credit_amount: 0 };
}

function NewJournalForm({
  trialBalanceId,
  onCreated,
  onCancel,
}: {
  trialBalanceId: number;
  onCreated: () => Promise<void>;
  onCancel: () => void;
}) {
  const [reference, setReference] = useState("");
  const [category, setCategory] = useState<AdjustmentCategory>("accrual");
  const [description, setDescription] = useState("");
  const [rationale, setRationale] = useState("");
  const [supportingEvidence, setSupportingEvidence] = useState("");
  const [preparedBy, setPreparedBy] = useState("");
  const [lines, setLines] = useState<DraftLine[]>([emptyLine(), emptyLine()]);
  const [saving, setSaving] = useState(false);

  const totalDebit = useMemo(() => lines.reduce((s, l) => s + (Number(l.debit_amount) || 0), 0), [lines]);
  const totalCredit = useMemo(() => lines.reduce((s, l) => s + (Number(l.credit_amount) || 0), 0), [lines]);
  const balanced = Math.abs(totalDebit - totalCredit) <= 0.01 && totalDebit > 0;

  const updateLine = (key: string, patch: Partial<DraftLine>) => {
    setLines((prev) => prev.map((l) => (l._key === key ? { ...l, ...patch } : l)));
  };

  const removeLine = (key: string) => setLines((prev) => prev.filter((l) => l._key !== key));

  const canSubmit =
    balanced &&
    reference.trim().length > 0 &&
    description.trim().length > 0 &&
    preparedBy.trim().length > 0 &&
    lines.filter((l) => l.gl_code.trim().length > 0).length >= 2;

  const handleCreate = async () => {
    setSaving(true);
    try {
      await ifrsService.createAdjustmentJournal(trialBalanceId, {
        reference: reference.trim(),
        category,
        description: description.trim(),
        prepared_by: preparedBy.trim(),
        rationale: rationale.trim() || undefined,
        supporting_evidence: supportingEvidence.trim() || undefined,
        lines: lines
          .filter((l) => l.gl_code.trim().length > 0)
          .map((l) => ({
            gl_code: l.gl_code.trim(),
            debit_amount: Number(l.debit_amount) || 0,
            credit_amount: Number(l.credit_amount) || 0,
            gl_description: l.gl_description?.trim() || undefined,
            ifrs_statement: l.ifrs_statement || undefined,
            ifrs_line_item: l.ifrs_line_item?.trim() || undefined,
            ifrs_section: l.ifrs_section?.trim() || undefined,
          })),
      });
      toast.success("Draft adjustment journal created");
      await onCreated();
    } catch (e: unknown) {
      toast.error(formatApiError(e) || "Failed to create adjustment journal");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-4 rounded-xl border bg-white p-5">
      <h3 className="text-base font-bold text-slate-900">New Adjustment Journal</h3>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <label className="text-sm">
          <span className="font-medium text-slate-700">Reference</span>
          <input
            value={reference}
            onChange={(e) => setReference(e.target.value)}
            placeholder="ADJ-2026-001"
            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
          />
        </label>
        <label className="text-sm">
          <span className="font-medium text-slate-700">Category</span>
          <select
            value={category}
            onChange={(e) => setCategory(e.target.value as AdjustmentCategory)}
            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
          >
            {CATEGORIES.map((c) => (
              <option key={c} value={c}>
                {c.replace("_", " ")}
              </option>
            ))}
          </select>
        </label>
      </div>
      <label className="block text-sm">
        <span className="font-medium text-slate-700">Description</span>
        <input
          value={description}
          onChange={(e) => setDescription(e.target.value)}
          className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
        />
      </label>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <label className="text-sm">
          <span className="font-medium text-slate-700">Rationale (advanced, optional)</span>
          <textarea
            value={rationale}
            onChange={(e) => setRationale(e.target.value)}
            rows={2}
            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
          />
        </label>
        <label className="text-sm">
          <span className="font-medium text-slate-700">Supporting evidence (advanced, optional)</span>
          <textarea
            value={supportingEvidence}
            onChange={(e) => setSupportingEvidence(e.target.value)}
            rows={2}
            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
          />
        </label>
      </div>
      <label className="block text-sm sm:w-1/2">
        <span className="font-medium text-slate-700">Prepared by</span>
        <input
          value={preparedBy}
          onChange={(e) => setPreparedBy(e.target.value)}
          placeholder="Your name"
          className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
        />
      </label>

      <div className="rounded-lg border border-slate-200 p-3">
        <div className="mb-2 flex items-center justify-between">
          <p className="text-sm font-semibold text-slate-800">Lines</p>
          <button
            type="button"
            onClick={() => setLines((prev) => [...prev, emptyLine()])}
            className="rounded-lg bg-slate-100 px-3 py-1 text-xs font-semibold text-slate-700 hover:bg-slate-200"
          >
            + Add line
          </button>
        </div>
        <div className="space-y-2">
          {lines.map((line) => (
            <div key={line._key} className="rounded-lg border border-slate-200 bg-slate-50/60 p-2">
              <div className="grid grid-cols-2 gap-2 sm:grid-cols-6">
                <input
                  value={line.gl_code}
                  onChange={(e) => updateLine(line._key, { gl_code: e.target.value })}
                  placeholder="GL code"
                  className="rounded border border-slate-300 px-2 py-1 text-xs sm:col-span-1"
                />
                <input
                  value={line.gl_description ?? ""}
                  onChange={(e) => updateLine(line._key, { gl_description: e.target.value })}
                  placeholder="Description (optional)"
                  className="rounded border border-slate-300 px-2 py-1 text-xs sm:col-span-2"
                />
                <input
                  type="number"
                  value={line.debit_amount || ""}
                  onChange={(e) => updateLine(line._key, { debit_amount: Number(e.target.value), credit_amount: 0 })}
                  placeholder="Debit"
                  className="rounded border border-slate-300 px-2 py-1 text-xs"
                />
                <input
                  type="number"
                  value={line.credit_amount || ""}
                  onChange={(e) => updateLine(line._key, { credit_amount: Number(e.target.value), debit_amount: 0 })}
                  placeholder="Credit"
                  className="rounded border border-slate-300 px-2 py-1 text-xs"
                />
                <button
                  type="button"
                  onClick={() => removeLine(line._key)}
                  disabled={lines.length <= 1}
                  className="rounded bg-rose-50 px-2 py-1 text-xs font-semibold text-rose-700 ring-1 ring-rose-200 disabled:opacity-40"
                >
                  Remove
                </button>
              </div>
              <details className="mt-1">
                <summary className="cursor-pointer text-[11px] text-slate-500">Advanced: IFRS mapping overrides</summary>
                <div className="mt-1 grid grid-cols-1 gap-2 sm:grid-cols-3">
                  <select
                    value={line.ifrs_statement ?? ""}
                    onChange={(e) => updateLine(line._key, { ifrs_statement: e.target.value || null })}
                    className="rounded border border-slate-300 px-2 py-1 text-xs"
                  >
                    <option value="">IFRS statement (auto)</option>
                    <option value="financial_position">Financial Position</option>
                    <option value="profit_loss">Profit or Loss</option>
                    <option value="cash_flows">Cash Flows</option>
                    <option value="equity">Equity</option>
                    <option value="other_comprehensive_income">Other Comprehensive Income</option>
                  </select>
                  <input
                    value={line.ifrs_line_item ?? ""}
                    onChange={(e) => updateLine(line._key, { ifrs_line_item: e.target.value })}
                    placeholder="IFRS line item"
                    className="rounded border border-slate-300 px-2 py-1 text-xs"
                  />
                  <input
                    value={line.ifrs_section ?? ""}
                    onChange={(e) => updateLine(line._key, { ifrs_section: e.target.value })}
                    placeholder="IFRS section"
                    className="rounded border border-slate-300 px-2 py-1 text-xs"
                  />
                </div>
              </details>
            </div>
          ))}
        </div>
      </div>

      <div
        className={`rounded-lg border px-4 py-3 text-sm font-semibold ${
          balanced ? "border-emerald-200 bg-emerald-50 text-emerald-900" : "border-rose-200 bg-rose-50 text-rose-900"
        }`}
      >
        Debits: {money(totalDebit)} &nbsp;|&nbsp; Credits: {money(totalCredit)} &nbsp;—&nbsp;
        {balanced ? " ✅ Balanced" : " ❌ NOT balanced"}
      </div>

      <div className="flex gap-2">
        <button
          type="button"
          disabled={!canSubmit || saving}
          onClick={() => void handleCreate()}
          className="rounded-lg bg-indigo-700 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-800 disabled:opacity-50"
        >
          {saving ? "Saving…" : "Save as Draft"}
        </button>
        <button
          type="button"
          onClick={onCancel}
          className="rounded-lg bg-slate-100 px-4 py-2 text-sm font-semibold text-slate-700"
        >
          Cancel
        </button>
      </div>
    </div>
  );
}

function ActorPrompt({
  label,
  confirmLabel,
  needsReason,
  onConfirm,
  onCancel,
}: {
  label: string;
  confirmLabel: string;
  needsReason?: boolean;
  onConfirm: (actor: string, reasonOrRef: string) => Promise<void>;
  onCancel: () => void;
}) {
  const [actor, setActor] = useState("");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  return (
    <div className="mt-2 space-y-2 rounded-lg border border-slate-200 bg-slate-50 p-3">
      <p className="text-xs font-semibold text-slate-700">{label}</p>
      <input
        value={actor}
        onChange={(e) => setActor(e.target.value)}
        placeholder="Actor name"
        className="w-full rounded border border-slate-300 px-2 py-1 text-xs"
      />
      {needsReason !== undefined && (
        <input
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          placeholder={needsReason ? "Reason" : "Reversal reference"}
          className="w-full rounded border border-slate-300 px-2 py-1 text-xs"
        />
      )}
      <div className="flex gap-2">
        <button
          type="button"
          disabled={!actor.trim() || busy}
          onClick={async () => {
            setBusy(true);
            try {
              await onConfirm(actor.trim(), reason.trim());
            } finally {
              setBusy(false);
            }
          }}
          className="rounded bg-slate-900 px-3 py-1 text-xs font-semibold text-white disabled:opacity-50"
        >
          {busy ? "Working…" : confirmLabel}
        </button>
        <button type="button" onClick={onCancel} className="rounded bg-white px-3 py-1 text-xs font-semibold text-slate-700 ring-1 ring-slate-200">
          Cancel
        </button>
      </div>
    </div>
  );
}

function JournalRow({
  journal,
  onRefresh,
  onSelect,
}: {
  journal: AdjustmentJournal;
  onRefresh: () => Promise<void>;
  onSelect: () => void;
}) {
  const [action, setAction] = useState<"submit" | "approve" | "reject" | "reverse" | null>(null);

  const run = async (fn: () => Promise<unknown>, successMsg: string) => {
    try {
      await fn();
      toast.success(successMsg);
      setAction(null);
      await onRefresh();
    } catch (e: unknown) {
      toast.error(formatApiError(e) || "Action failed");
    }
  };

  return (
    <div className="rounded-lg border border-slate-200 bg-white p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <button type="button" onClick={onSelect} className="text-left">
          <p className="text-sm font-semibold text-slate-900 hover:underline">{journal.reference}</p>
          <p className="text-xs text-slate-500">
            {journal.category.replace("_", " ")} · {journal.description}
          </p>
        </button>
        <div className="flex items-center gap-2">
          <span className={`rounded-full px-2 py-0.5 text-xs font-semibold ring-1 ${STATUS_BADGE[journal.status]}`}>
            {journal.status.toUpperCase()}
          </span>
          {journal.is_reversed && (
            <span className="rounded-full bg-violet-100 px-2 py-0.5 text-xs font-semibold text-violet-800 ring-1 ring-violet-200">
              REVERSED
            </span>
          )}
          {journal.status === "draft" && (
            <button onClick={() => setAction("submit")} className="rounded bg-blue-600 px-2 py-1 text-xs font-semibold text-white">
              Submit
            </button>
          )}
          {journal.status === "submitted" && (
            <>
              <button onClick={() => setAction("approve")} className="rounded bg-emerald-600 px-2 py-1 text-xs font-semibold text-white">
                Approve
              </button>
              <button onClick={() => setAction("reject")} className="rounded bg-rose-600 px-2 py-1 text-xs font-semibold text-white">
                Reject
              </button>
            </>
          )}
          {journal.status === "approved" && !journal.is_reversed && (
            <button onClick={() => setAction("reverse")} className="rounded bg-violet-600 px-2 py-1 text-xs font-semibold text-white">
              Reverse
            </button>
          )}
        </div>
      </div>
      <p className="mt-1 text-xs text-slate-500">
        Debit: {money(journal.lines.reduce((s, l) => s + l.debit_amount, 0))} · Credit:{" "}
        {money(journal.lines.reduce((s, l) => s + l.credit_amount, 0))}
      </p>

      {action === "submit" && (
        <ActorPrompt
          label="Submit for approval"
          confirmLabel="Submit"
          onConfirm={(actor) => run(() => ifrsService.submitAdjustmentJournal(journal.id, actor), "Journal submitted")}
          onCancel={() => setAction(null)}
        />
      )}
      {action === "approve" && (
        <ActorPrompt
          label="Approve (must differ from preparer/submitter)"
          confirmLabel="Approve"
          onConfirm={(actor) => run(() => ifrsService.approveAdjustmentJournal(journal.id, actor), "Journal approved")}
          onCancel={() => setAction(null)}
        />
      )}
      {action === "reject" && (
        <ActorPrompt
          label="Reject"
          confirmLabel="Reject"
          needsReason
          onConfirm={(actor, reason) => run(() => ifrsService.rejectAdjustmentJournal(journal.id, actor, reason), "Journal rejected")}
          onCancel={() => setAction(null)}
        />
      )}
      {action === "reverse" && (
        <ActorPrompt
          label="Reverse (creates an offsetting journal)"
          confirmLabel="Reverse"
          needsReason={false}
          onConfirm={(actor, ref) => run(() => ifrsService.reverseAdjustmentJournal(journal.id, actor, ref || `${journal.reference}-REV`), "Reversal journal created")}
          onCancel={() => setAction(null)}
        />
      )}
    </div>
  );
}

function JournalDetail({ journal, onClose }: { journal: AdjustmentJournal; onClose: () => void }) {
  return (
    <div className="rounded-xl border border-indigo-200 bg-indigo-50/40 p-4">
      <div className="flex items-center justify-between">
        <h4 className="text-sm font-bold text-slate-900">Journal {journal.reference} — audit view</h4>
        <button onClick={onClose} className="text-xs font-semibold text-slate-500 hover:text-slate-800">
          Close
        </button>
      </div>
      <div className="mt-2 grid grid-cols-1 gap-x-6 gap-y-1 text-xs text-slate-700 sm:grid-cols-2">
        <p>Prepared by: {journal.prepared_by}</p>
        <p>Submitted by: {journal.submitted_by ?? "—"}</p>
        <p>Approved by: {journal.approved_by ?? "—"}</p>
        <p>Rejected by: {journal.rejected_by ?? "—"}</p>
        {journal.rejection_reason && <p className="sm:col-span-2">Rejection reason: {journal.rejection_reason}</p>}
        <p>Reversed by: {journal.reversed_by ?? "—"}</p>
        <p>Reversal of journal: {journal.reversal_of_id ?? "—"}</p>
        <p>Is reversed: {journal.is_reversed ? "Yes" : "No"}</p>
      </div>
      <table className="mt-3 w-full text-xs">
        <thead>
          <tr className="text-left text-slate-500">
            <th className="py-1">GL Code</th>
            <th className="py-1">IFRS Line Item</th>
            <th className="py-1 text-right">Debit</th>
            <th className="py-1 text-right">Credit</th>
          </tr>
        </thead>
        <tbody>
          {journal.lines.map((l, i) => (
            <tr key={i} className="border-t border-indigo-100">
              <td className="py-1 font-mono">{l.gl_code}</td>
              <td className="py-1">{l.ifrs_line_item ?? "—"}</td>
              <td className="py-1 text-right">{l.debit_amount ? money(l.debit_amount) : ""}</td>
              <td className="py-1 text-right">{l.credit_amount ? money(l.credit_amount) : ""}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function AdjustedTrialBalanceView({ trialBalanceId }: { trialBalanceId: number }) {
  const [atb, setAtb] = useState<AdjustedTrialBalance | null>(null);
  const [loading, setLoading] = useState(false);
  const [q, setQ] = useState("");
  const [drilldownCode, setDrilldownCode] = useState<string | null>(null);
  const [drilldownLines, setDrilldownLines] = useState<AdjustedTbJournalLine[] | null>(null);
  const [exporting, setExporting] = useState(false);

  const load = async () => {
    setLoading(true);
    try {
      const data = await ifrsService.getAdjustedTrialBalance(trialBalanceId);
      setAtb(data);
    } catch (e: unknown) {
      toast.error(formatApiError(e) || "Failed to load Adjusted Trial Balance");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [trialBalanceId]);

  const rows = useMemo(() => {
    if (!atb) return [];
    const needle = q.trim().toLowerCase();
    if (!needle) return atb.rows;
    return atb.rows.filter(
      (r) =>
        r.account_code.toLowerCase().includes(needle) ||
        (r.ifrs_line_item ?? "").toLowerCase().includes(needle) ||
        (r.account_description ?? "").toLowerCase().includes(needle)
    );
  }, [atb, q]);

  const openDrilldown = async (code: string) => {
    setDrilldownCode(code);
    setDrilldownLines(null);
    try {
      const data = await ifrsService.getAdjustedTbDrilldown(trialBalanceId, code);
      setDrilldownLines(data.journal_lines);
    } catch (e: unknown) {
      toast.error(formatApiError(e) || "Failed to load drill-down");
    }
  };

  const handleExport = async () => {
    setExporting(true);
    try {
      await ifrsService.downloadAdjustedTrialBalanceExcel(trialBalanceId);
      toast.success("Adjusted Trial Balance exported");
    } catch (e: unknown) {
      toast.error(formatApiError(e) || "Export failed");
    } finally {
      setExporting(false);
    }
  };

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <input
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="Search account code or mapping…"
          className="w-full max-w-xs rounded-lg border border-slate-300 px-3 py-2 text-sm"
        />
        <div className="flex gap-2">
          <button onClick={() => void load()} className="rounded-lg bg-slate-100 px-3 py-2 text-xs font-semibold text-slate-700">
            Refresh
          </button>
          <button
            onClick={() => void handleExport()}
            disabled={exporting}
            className="rounded-lg bg-slate-900 px-3 py-2 text-xs font-semibold text-white disabled:opacity-50"
          >
            {exporting ? "Exporting…" : "Export to Excel"}
          </button>
        </div>
      </div>

      {loading && <p className="text-sm text-slate-500">Loading…</p>}

      {atb && (
        <div className="overflow-x-auto rounded-xl border bg-white">
          <table className="w-full min-w-[900px] text-xs">
            <thead className="bg-slate-50 text-slate-600">
              <tr>
                <th className="px-2 py-2 text-left">Account Code</th>
                <th className="px-2 py-2 text-left">Account Description</th>
                <th className="px-2 py-2 text-left">FS Mapping</th>
                <th className="px-2 py-2 text-right">Orig. Dr</th>
                <th className="px-2 py-2 text-right">Orig. Cr</th>
                <th className="px-2 py-2 text-right">Adj. Dr</th>
                <th className="px-2 py-2 text-right">Adj. Cr</th>
                <th className="px-2 py-2 text-right">Adjusted Dr</th>
                <th className="px-2 py-2 text-right">Adjusted Cr</th>
                <th className="px-2 py-2"></th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.account_code} className="border-t border-slate-100 hover:bg-slate-50">
                  <td className="px-2 py-1.5 font-mono">{r.account_code}</td>
                  <td className="px-2 py-1.5">{r.account_description ?? "—"}</td>
                  <td className="px-2 py-1.5">{r.ifrs_line_item ?? "—"}</td>
                  <td className="px-2 py-1.5 text-right">{r.original_debit ? money(r.original_debit) : ""}</td>
                  <td className="px-2 py-1.5 text-right">{r.original_credit ? money(r.original_credit) : ""}</td>
                  <td className="px-2 py-1.5 text-right text-amber-800">{r.adjustment_debit ? money(r.adjustment_debit) : ""}</td>
                  <td className="px-2 py-1.5 text-right text-amber-800">{r.adjustment_credit ? money(r.adjustment_credit) : ""}</td>
                  <td className="px-2 py-1.5 text-right font-semibold">{r.adjusted_debit ? money(r.adjusted_debit) : ""}</td>
                  <td className="px-2 py-1.5 text-right font-semibold">{r.adjusted_credit ? money(r.adjusted_credit) : ""}</td>
                  <td className="px-2 py-1.5">
                    <button
                      onClick={() => void openDrilldown(r.account_code)}
                      className="rounded bg-indigo-50 px-2 py-0.5 text-[11px] font-semibold text-indigo-700 ring-1 ring-indigo-200"
                    >
                      Drill-down
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
            <tfoot>
              <tr className="border-t-2 border-slate-300 bg-slate-50 font-bold">
                <td className="px-2 py-2" colSpan={3}>
                  Totals
                </td>
                <td className="px-2 py-2 text-right">{money(atb.totals.original_debit)}</td>
                <td className="px-2 py-2 text-right">{money(atb.totals.original_credit)}</td>
                <td className="px-2 py-2 text-right">{money(atb.totals.adjustment_debit)}</td>
                <td className="px-2 py-2 text-right">{money(atb.totals.adjustment_credit)}</td>
                <td className="px-2 py-2 text-right">{money(atb.totals.adjusted_debit)}</td>
                <td className="px-2 py-2 text-right">{money(atb.totals.adjusted_credit)}</td>
                <td></td>
              </tr>
            </tfoot>
          </table>
        </div>
      )}

      {drilldownCode && (
        <div className="rounded-xl border border-indigo-200 bg-indigo-50/40 p-4">
          <div className="flex items-center justify-between">
            <h4 className="text-sm font-bold text-slate-900">Drill-down — account {drilldownCode}</h4>
            <button onClick={() => setDrilldownCode(null)} className="text-xs font-semibold text-slate-500 hover:text-slate-800">
              Close
            </button>
          </div>
          {drilldownLines === null ? (
            <p className="mt-2 text-xs text-slate-500">Loading…</p>
          ) : drilldownLines.length === 0 ? (
            <p className="mt-2 text-xs text-slate-500">No approved adjustment lines for this account.</p>
          ) : (
            <table className="mt-3 w-full text-xs">
              <thead>
                <tr className="text-left text-slate-500">
                  <th className="py-1">Journal</th>
                  <th className="py-1">Category</th>
                  <th className="py-1">Status</th>
                  <th className="py-1">Approved by / at</th>
                  <th className="py-1 text-right">Debit</th>
                  <th className="py-1 text-right">Credit</th>
                </tr>
              </thead>
              <tbody>
                {drilldownLines.map((l, i) => (
                  <tr key={i} className="border-t border-indigo-100">
                    <td className="py-1">
                      {l.reference} {l.is_reversed && <span className="text-violet-700">(reversed)</span>}
                      {l.reversal_of_id && <span className="text-slate-500"> ↩ of #{l.reversal_of_id}</span>}
                    </td>
                    <td className="py-1">{l.category.replace("_", " ")}</td>
                    <td className="py-1">{l.status}</td>
                    <td className="py-1">
                      {l.approved_by ?? "—"} {l.approved_at ? `/ ${new Date(l.approved_at).toLocaleString()}` : ""}
                    </td>
                    <td className="py-1 text-right">{l.debit_amount ? money(l.debit_amount) : ""}</td>
                    <td className="py-1 text-right">{l.credit_amount ? money(l.credit_amount) : ""}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}
    </div>
  );
}

export default function AdjustmentsPanel({ trialBalanceId }: Props) {
  const [journals, setJournals] = useState<AdjustmentJournal[]>([]);
  const [loading, setLoading] = useState(false);
  const [showNewForm, setShowNewForm] = useState(false);
  const [statusFilter, setStatusFilter] = useState<AdjustmentStatus | "all">("all");
  const [categoryFilter, setCategoryFilter] = useState<AdjustmentCategory | "all">("all");
  const [q, setQ] = useState("");
  const [selected, setSelected] = useState<AdjustmentJournal | null>(null);
  const [tab, setTab] = useState<"journals" | "atb">("journals");

  const load = async () => {
    setLoading(true);
    try {
      const data = await ifrsService.getAdjustmentJournals(trialBalanceId);
      setJournals(data.journals);
    } catch (e: unknown) {
      toast.error(formatApiError(e) || "Failed to load adjustment journals");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [trialBalanceId]);

  const counts = useMemo(() => {
    const c: Record<AdjustmentStatus, number> = { draft: 0, submitted: 0, approved: 0, rejected: 0, reversed: 0 };
    for (const j of journals) c[j.status] += 1;
    return c;
  }, [journals]);

  const filtered = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return journals.filter((j) => {
      if (statusFilter !== "all" && j.status !== statusFilter) return false;
      if (categoryFilter !== "all" && j.category !== categoryFilter) return false;
      if (needle && !(j.reference.toLowerCase().includes(needle) || j.description.toLowerCase().includes(needle))) return false;
      return true;
    });
  }, [journals, statusFilter, categoryFilter, q]);

  return (
    <div className="space-y-4">
      <div className="flex gap-2">
        <button
          onClick={() => setTab("journals")}
          className={`rounded-lg px-3 py-2 text-sm font-semibold ${tab === "journals" ? "bg-blue-600 text-white" : "bg-slate-100 text-slate-700"}`}
        >
          Adjustment Journals
        </button>
        <button
          onClick={() => setTab("atb")}
          className={`rounded-lg px-3 py-2 text-sm font-semibold ${tab === "atb" ? "bg-blue-600 text-white" : "bg-slate-100 text-slate-700"}`}
        >
          Adjusted Trial Balance
        </button>
      </div>

      {tab === "journals" && (
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-5">
            {(Object.keys(counts) as AdjustmentStatus[]).map((s) => (
              <div key={s} className={`rounded-lg px-3 py-2 text-center ring-1 ${STATUS_BADGE[s]}`}>
                <p className="text-lg font-bold">{counts[s]}</p>
                <p className="text-[11px] uppercase tracking-wide">{s}</p>
              </div>
            ))}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <input
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder="Search reference or description…"
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value as AdjustmentStatus | "all")}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            >
              <option value="all">All statuses</option>
              {(["draft", "submitted", "approved", "rejected", "reversed"] as AdjustmentStatus[]).map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
            <select
              value={categoryFilter}
              onChange={(e) => setCategoryFilter(e.target.value as AdjustmentCategory | "all")}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            >
              <option value="all">All categories</option>
              {CATEGORIES.map((c) => (
                <option key={c} value={c}>
                  {c.replace("_", " ")}
                </option>
              ))}
            </select>
            <button
              onClick={() => setShowNewForm((v) => !v)}
              className="ml-auto rounded-lg bg-indigo-700 px-3 py-2 text-sm font-semibold text-white hover:bg-indigo-800"
            >
              + New adjustment
            </button>
          </div>

          {showNewForm && (
            <NewJournalForm
              trialBalanceId={trialBalanceId}
              onCreated={async () => {
                setShowNewForm(false);
                await load();
              }}
              onCancel={() => setShowNewForm(false)}
            />
          )}

          {loading && <p className="text-sm text-slate-500">Loading…</p>}
          {!loading && filtered.length === 0 && <p className="text-sm text-slate-500">No adjustment journals match.</p>}
          <div className="space-y-2">
            {filtered.map((j) => (
              <JournalRow key={j.id} journal={j} onRefresh={load} onSelect={() => setSelected(j)} />
            ))}
          </div>

          {selected && <JournalDetail journal={selected} onClose={() => setSelected(null)} />}
        </div>
      )}

      {tab === "atb" && <AdjustedTrialBalanceView trialBalanceId={trialBalanceId} />}
    </div>
  );
}
