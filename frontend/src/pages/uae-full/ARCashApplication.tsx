/**
 * AR Cash Application — apply a posted receipt JE to one or more invoices.
 *
 * Flow:
 *   Step 1 — Post unallocated receipt (DR bank / CR 1100) → get receipt_je_id
 *   Step 2 — Select open invoices and enter allocation amounts
 *   Step 3 — Submit → see per-invoice result
 */
import { useEffect, useState } from 'react';
import { format, parseISO } from 'date-fns';
import toast from 'react-hot-toast';
import { DollarSign, Plus, Trash2, RefreshCw, ChevronRight, CheckCircle2 } from 'lucide-react';
import { useCompany } from '../../context/CompanyContext';
import { useWorkspace } from '../../context/WorkspaceContext';
import {
  listARInvoices,
  postUnallocatedReceipt,
  applyCash,
  getReceiptSummary,
  type ARInvoice,
  type AllocationResult,
  type ReceiptSummary,
} from '../../services/arService';
import { listAccounts } from '../../services/uaeFullAccounting.service';

function fmtAED(n: number) {
  return `AED ${n.toLocaleString('en-AE', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}
function fmtDate(d: string | null) {
  if (!d) return '—';
  try { return format(parseISO(d), 'dd MMM yyyy'); } catch { return d; }
}

interface BankAccount { code: string; name: string }

export default function ARCashApplication() {
  const { activeCompanyId: companyId } = useCompany();
  const { activeWorkspace } = useWorkspace();
  const workspaceId = activeWorkspace?.id ?? null;

  // Step tracking: 1 = post receipt, 2 = allocate, 3 = done
  const [step, setStep] = useState<1 | 2 | 3>(1);
  const [busy, setBusy] = useState(false);

  // ── Step 1 state ─────────────────────────────────────────────────────────
  const [receiptAmount, setReceiptAmount] = useState('');
  const [paymentDate, setPaymentDate] = useState(format(new Date(), 'yyyy-MM-dd'));
  const [bankCode, setBankCode] = useState('1002');
  const [customerId, setCustomerId] = useState('');
  const [receiptRef, setReceiptRef] = useState('');
  const [bankAccounts, setBankAccounts] = useState<BankAccount[]>([]);

  const [receiptJeId, setReceiptJeId] = useState('');
  const [receiptTotal, setReceiptTotal] = useState(0);

  // ── Step 2 state ─────────────────────────────────────────────────────────
  const [openInvoices, setOpenInvoices] = useState<ARInvoice[]>([]);
  const [summary, setSummary] = useState<ReceiptSummary | null>(null);
  const [allocLines, setAllocLines] = useState<Array<{ invoice_id: string; amount: string }>>([
    { invoice_id: '', amount: '' },
  ]);
  const [allocDate, setAllocDate] = useState(format(new Date(), 'yyyy-MM-dd'));

  // ── Step 3 state ─────────────────────────────────────────────────────────
  const [results, setResults] = useState<AllocationResult[]>([]);
  const [finalSummary, setFinalSummary] = useState<ReceiptSummary | null>(null);

  // Load bank accounts
  useEffect(() => {
    if (!companyId) return;
    listAccounts()
      .then(({ accounts: accts }) => {
        const banks = (accts as unknown as Array<{ type?: string; code: string; name: string }>).filter((a: { type?: string; code: string; name: string }) =>
          a.type === 'bank' || a.code?.startsWith('11') || a.code?.startsWith('10')
        );
        setBankAccounts(banks.length ? banks : [{ code: '1002', name: 'Bank Account' }]);
      })
      .catch(() => setBankAccounts([{ code: '1002', name: 'Bank Account' }]));
  }, [companyId]);

  // Load open invoices when entering step 2
  useEffect(() => {
    if (step !== 2 || !companyId) return;
    listARInvoices()
      .then(({ invoices: invs }) => setOpenInvoices(invs.filter((i) => i.status === 'sent' || i.status === 'partial' || i.status === 'overdue')))
      .catch(() => toast.error('Failed to load open invoices'));
  }, [step, companyId]);

  // ── Post unallocated receipt ──────────────────────────────────────────────
  async function handlePostReceipt() {
    const amt = parseFloat(receiptAmount);
    if (!amt || amt <= 0) { toast.error('Enter a valid receipt amount'); return; }
    if (!customerId.trim()) { toast.error('Customer ID is required'); return; }
    setBusy(true);
    try {
      const res = await postUnallocatedReceipt({
        company_id: companyId!,
        customer_id: customerId.trim(),
        amount: amt,
        payment_date: paymentDate,
        bank_account_code: bankCode,
        reference: receiptRef || undefined,
      });
      setReceiptJeId(res.receipt_je_id);
      setReceiptTotal(res.unallocated_amount ?? amt);
      // Load summary
      const s = await getReceiptSummary(res.receipt_je_id, companyId!);
      setSummary(s);
      setStep(2);
      toast.success(res.idempotent_replay ? 'Receipt already posted — continuing' : 'Receipt posted');
    } catch (e: unknown) {
      toast.error(e instanceof Error ? e.message : 'Failed to post receipt');
    } finally {
      setBusy(false);
    }
  }

  // ── Reload receipt summary ────────────────────────────────────────────────
  async function refreshSummary() {
    if (!receiptJeId) return;
    try {
      const s = await getReceiptSummary(receiptJeId, companyId!);
      setSummary(s);
      setReceiptTotal(s.unallocated);
    } catch { /* ignore */ }
  }

  // ── Apply cash ────────────────────────────────────────────────────────────
  async function handleApply() {
    const valid = allocLines.filter((l) => l.invoice_id && parseFloat(l.amount) > 0);
    if (!valid.length) { toast.error('Add at least one allocation line'); return; }
    const totalAlloc = valid.reduce((s, l) => s + parseFloat(l.amount), 0);
    const unalloc = summary?.unallocated ?? receiptTotal;
    if (totalAlloc > unalloc + 0.01) {
      toast.error(`Total allocation (${fmtAED(totalAlloc)}) exceeds unallocated balance (${fmtAED(unalloc)})`);
      return;
    }
    setBusy(true);
    try {
      const res = await applyCash({
        company_id: companyId!,
        receipt_je_id: receiptJeId,
        allocation_date: allocDate,
        allocations: valid.map((l) => ({ invoice_id: l.invoice_id, amount: parseFloat(l.amount) })),
      });
      setResults(res.allocations);
      const fs = await getReceiptSummary(receiptJeId, companyId!);
      setFinalSummary(fs);
      setStep(3);
      toast.success(`Applied ${fmtAED(res.allocated_this_call)} across ${res.allocations.length} invoice(s)`);
    } catch (e: unknown) {
      toast.error(e instanceof Error ? e.message : 'Failed to apply cash');
    } finally {
      setBusy(false);
    }
  }

  function resetAll() {
    setStep(1);
    setReceiptAmount('');
    setReceiptRef('');
    setCustomerId('');
    setReceiptJeId('');
    setAllocLines([{ invoice_id: '', amount: '' }]);
    setResults([]);
    setFinalSummary(null);
    setSummary(null);
  }

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex items-center gap-3">
        <DollarSign className="w-6 h-6 text-blue-400" />
        <div>
          <h1 className="text-xl font-bold text-white">Cash Application</h1>
          <p className="text-sm text-gray-400">Apply receipts to outstanding invoices</p>
        </div>
      </div>

      {/* Stepper */}
      <div className="flex items-center gap-2 text-sm">
        {(['Post Receipt', 'Allocate', 'Done'] as const).map((label, i) => (
          <div key={label} className="flex items-center gap-2">
            <span className={`w-7 h-7 rounded-full flex items-center justify-center font-bold text-xs border
              ${step === i + 1 ? 'bg-blue-600 border-blue-500 text-white' :
                step > i + 1 ? 'bg-green-700 border-green-600 text-white' : 'border-gray-600 text-gray-500'}`}>
              {step > i + 1 ? <CheckCircle2 className="w-4 h-4" /> : i + 1}
            </span>
            <span className={step === i + 1 ? 'text-blue-300 font-medium' : step > i + 1 ? 'text-green-400' : 'text-gray-500'}>
              {label}
            </span>
            {i < 2 && <ChevronRight className="w-4 h-4 text-gray-600" />}
          </div>
        ))}
      </div>

      {/* Step 1: Post Receipt */}
      {step === 1 && (
        <div className="bg-gray-800 rounded-xl border border-gray-700 p-6 space-y-4">
          <h2 className="text-white font-semibold">Step 1 — Post Unallocated Receipt</h2>
          <p className="text-gray-400 text-sm">
            Post the bank credit (DR bank / CR 1100) before allocating it to invoices.
          </p>

          <div className="grid grid-cols-2 gap-4">
            <div>
              <label className="block text-xs text-gray-400 mb-1">Customer ID *</label>
              <input
                className="w-full bg-gray-700 border border-gray-600 rounded-lg px-3 py-2 text-white text-sm"
                placeholder="customer UUID"
                value={customerId}
                onChange={(e) => setCustomerId(e.target.value)}
              />
            </div>
            <div>
              <label className="block text-xs text-gray-400 mb-1">Amount (AED) *</label>
              <input
                type="number"
                className="w-full bg-gray-700 border border-gray-600 rounded-lg px-3 py-2 text-white text-sm"
                placeholder="0.00"
                value={receiptAmount}
                onChange={(e) => setReceiptAmount(e.target.value)}
              />
            </div>
            <div>
              <label className="block text-xs text-gray-400 mb-1">Payment Date *</label>
              <input
                type="date"
                className="w-full bg-gray-700 border border-gray-600 rounded-lg px-3 py-2 text-white text-sm"
                value={paymentDate}
                onChange={(e) => setPaymentDate(e.target.value)}
              />
            </div>
            <div>
              <label className="block text-xs text-gray-400 mb-1">Bank Account</label>
              <select
                className="w-full bg-gray-700 border border-gray-600 rounded-lg px-3 py-2 text-white text-sm"
                value={bankCode}
                onChange={(e) => setBankCode(e.target.value)}
              >
                {bankAccounts.map((b) => (
                  <option key={b.code} value={b.code}>{b.code} — {b.name}</option>
                ))}
              </select>
            </div>
            <div className="col-span-2">
              <label className="block text-xs text-gray-400 mb-1">Reference</label>
              <input
                className="w-full bg-gray-700 border border-gray-600 rounded-lg px-3 py-2 text-white text-sm"
                placeholder="Cheque no., bank ref, etc."
                value={receiptRef}
                onChange={(e) => setReceiptRef(e.target.value)}
              />
            </div>
          </div>

          <button
            onClick={handlePostReceipt}
            disabled={busy}
            className="flex items-center gap-2 px-5 py-2.5 bg-blue-600 hover:bg-blue-500 text-white rounded-lg text-sm font-medium disabled:opacity-50"
          >
            {busy ? <RefreshCw className="w-4 h-4 animate-spin" /> : <DollarSign className="w-4 h-4" />}
            Post Receipt
          </button>
        </div>
      )}

      {/* Step 2: Allocate */}
      {step === 2 && (
        <div className="space-y-4">
          {/* Receipt summary card */}
          {summary && (
            <div className="bg-gray-800 rounded-xl border border-blue-700/40 p-4">
              <div className="flex items-center justify-between mb-2">
                <span className="text-sm font-medium text-blue-300">Receipt Posted</span>
                <button onClick={refreshSummary} className="text-gray-500 hover:text-gray-300">
                  <RefreshCw className="w-4 h-4" />
                </button>
              </div>
              <div className="grid grid-cols-3 gap-4 text-center">
                <div>
                  <div className="text-xs text-gray-400">Total</div>
                  <div className="text-white font-bold">{fmtAED(summary.receipt_total)}</div>
                </div>
                <div>
                  <div className="text-xs text-gray-400">Allocated</div>
                  <div className="text-green-400 font-bold">{fmtAED(summary.allocated)}</div>
                </div>
                <div>
                  <div className="text-xs text-gray-400">Unallocated</div>
                  <div className="text-amber-400 font-bold">{fmtAED(summary.unallocated)}</div>
                </div>
              </div>
              <div className="mt-2 text-xs text-gray-500 font-mono break-all">JE: {receiptJeId}</div>
            </div>
          )}

          {/* Allocation lines */}
          <div className="bg-gray-800 rounded-xl border border-gray-700 p-6 space-y-4">
            <h2 className="text-white font-semibold">Step 2 — Allocate to Invoices</h2>

            <div>
              <label className="block text-xs text-gray-400 mb-1">Allocation Date</label>
              <input
                type="date"
                className="w-48 bg-gray-700 border border-gray-600 rounded-lg px-3 py-2 text-white text-sm"
                value={allocDate}
                onChange={(e) => setAllocDate(e.target.value)}
              />
            </div>

            {/* Invoice select table */}
            <div className="space-y-2">
              {allocLines.map((line, idx) => {
                const inv = openInvoices.find((i) => i.id === line.invoice_id);
                return (
                  <div key={idx} className="flex items-center gap-3">
                    <select
                      className="flex-1 bg-gray-700 border border-gray-600 rounded-lg px-3 py-2 text-white text-sm"
                      value={line.invoice_id}
                      onChange={(e) => {
                        const updated = [...allocLines];
                        updated[idx] = { ...updated[idx], invoice_id: e.target.value };
                        // Auto-fill with outstanding balance
                        const selInv = openInvoices.find((i) => i.id === e.target.value);
                        if (selInv && !updated[idx].amount) {
                          updated[idx].amount = String(selInv.amount_due ?? 0);
                        }
                        setAllocLines(updated);
                      }}
                    >
                      <option value="">Select invoice…</option>
                      {openInvoices.map((i) => (
                        <option key={i.id} value={i.id}>
                          {i.invoice_number} — {i.customer_name} — {fmtAED(i.amount_due ?? 0)} outstanding
                        </option>
                      ))}
                    </select>

                    <input
                      type="number"
                      className="w-36 bg-gray-700 border border-gray-600 rounded-lg px-3 py-2 text-white text-sm"
                      placeholder="Amount"
                      value={line.amount}
                      onChange={(e) => {
                        const updated = [...allocLines];
                        updated[idx] = { ...updated[idx], amount: e.target.value };
                        setAllocLines(updated);
                      }}
                    />

                    {inv && (
                      <span className="text-xs text-gray-400 w-32 shrink-0">
                        Due {fmtDate(inv.due_date)}
                      </span>
                    )}

                    <button
                      onClick={() => setAllocLines(allocLines.filter((_, i) => i !== idx))}
                      className="text-gray-500 hover:text-red-400"
                    >
                      <Trash2 className="w-4 h-4" />
                    </button>
                  </div>
                );
              })}
            </div>

            <button
              onClick={() => setAllocLines([...allocLines, { invoice_id: '', amount: '' }])}
              className="flex items-center gap-1.5 text-sm text-blue-400 hover:text-blue-300"
            >
              <Plus className="w-4 h-4" /> Add invoice
            </button>

            {/* Running total */}
            <div className="text-sm text-gray-300">
              Total allocating:{' '}
              <span className="font-bold text-white">
                {fmtAED(allocLines.reduce((s, l) => s + (parseFloat(l.amount) || 0), 0))}
              </span>
              {' / '}
              <span className="text-amber-400">{fmtAED(summary?.unallocated ?? receiptTotal)} available</span>
            </div>

            <div className="flex gap-3">
              <button
                onClick={handleApply}
                disabled={busy}
                className="flex items-center gap-2 px-5 py-2.5 bg-blue-600 hover:bg-blue-500 text-white rounded-lg text-sm font-medium disabled:opacity-50"
              >
                {busy ? <RefreshCw className="w-4 h-4 animate-spin" /> : <CheckCircle2 className="w-4 h-4" />}
                Apply Cash
              </button>
              <button
                onClick={() => setStep(1)}
                className="px-4 py-2 text-sm text-gray-400 hover:text-white border border-gray-600 rounded-lg"
              >
                Back
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Step 3: Results */}
      {step === 3 && (
        <div className="space-y-4">
          <div className="bg-green-900/30 border border-green-700 rounded-xl p-5">
            <div className="flex items-center gap-2 mb-3">
              <CheckCircle2 className="w-5 h-5 text-green-400" />
              <span className="text-green-300 font-semibold">Cash Applied Successfully</span>
            </div>
            {finalSummary && (
              <div className="grid grid-cols-3 gap-4 text-center mb-4">
                <div>
                  <div className="text-xs text-gray-400">Receipt Total</div>
                  <div className="text-white font-bold">{fmtAED(finalSummary.receipt_total)}</div>
                </div>
                <div>
                  <div className="text-xs text-gray-400">Total Allocated</div>
                  <div className="text-green-400 font-bold">{fmtAED(finalSummary.allocated)}</div>
                </div>
                <div>
                  <div className="text-xs text-gray-400">Remaining</div>
                  <div className={finalSummary.unallocated > 0.009 ? 'text-amber-400 font-bold' : 'text-gray-400 font-bold'}>
                    {fmtAED(finalSummary.unallocated)}
                  </div>
                </div>
              </div>
            )}
          </div>

          {/* Per-invoice results */}
          <div className="bg-gray-800 rounded-xl border border-gray-700 overflow-hidden">
            <div className="px-5 py-3 border-b border-gray-700">
              <span className="text-sm font-medium text-white">Allocation Results</span>
            </div>
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-gray-700 text-xs text-gray-400">
                  <th className="px-5 py-3 text-left">Invoice</th>
                  <th className="px-5 py-3 text-right">Applied</th>
                  <th className="px-5 py-3 text-right">Outstanding After</th>
                  <th className="px-5 py-3 text-left">Status</th>
                </tr>
              </thead>
              <tbody>
                {results.map((r) => (
                  <tr key={r.allocation_id} className="border-b border-gray-700/50">
                    <td className="px-5 py-3 text-white font-mono text-xs">
                      {r.invoice_number || r.invoice_id.slice(0, 8) + '…'}
                      {r.idempotent_replay && (
                        <span className="ml-2 text-xs text-amber-400">(replay)</span>
                      )}
                    </td>
                    <td className="px-5 py-3 text-right text-green-400">{fmtAED(r.allocated)}</td>
                    <td className="px-5 py-3 text-right text-gray-300">
                      {r.outstanding_after != null ? fmtAED(r.outstanding_after) : '—'}
                    </td>
                    <td className="px-5 py-3">
                      <span className={`px-2 py-0.5 rounded-full text-xs font-medium border
                        ${r.status === 'paid' ? 'bg-green-900/40 text-green-400 border-green-700' :
                          r.status === 'partial' ? 'bg-amber-900/40 text-amber-400 border-amber-700' :
                          'bg-gray-700 text-gray-400 border-gray-600'}`}>
                        {r.status ?? '—'}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="flex gap-3">
            <button
              onClick={resetAll}
              className="flex items-center gap-2 px-5 py-2.5 bg-blue-600 hover:bg-blue-500 text-white rounded-lg text-sm font-medium"
            >
              <Plus className="w-4 h-4" /> Apply Another Receipt
            </button>
            {finalSummary && finalSummary.unallocated > 0.009 && (
              <button
                onClick={() => { setAllocLines([{ invoice_id: '', amount: '' }]); setStep(2); }}
                className="flex items-center gap-2 px-5 py-2.5 bg-amber-700 hover:bg-amber-600 text-white rounded-lg text-sm font-medium"
              >
                <ChevronRight className="w-4 h-4" /> Apply Remaining {fmtAED(finalSummary.unallocated)}
              </button>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
