/**
 * Sales Invoices — UAE FTA-compliant VAT invoices + AR Aging
 * Approve/Post routes through POST /api/uae/ar/approve-and-post (same as AR Suite).
 */
import { useEffect, useState } from 'react';
import { FileText, AlertTriangle, RefreshCw, Plus, Trash2, CheckCircle } from 'lucide-react';
import toast from 'react-hot-toast';
import * as svc from '../../services/uaeFullAccounting.service';
import type { SalesInvoice, Customer } from '../../services/uaeFullAccounting.service';
import { arPostedToastMessage } from '../../services/arService';

const STATUS_STYLE: Record<string, string> = {
  draft:  'bg-gray-700 text-gray-300 border-gray-600',
  posted: 'bg-green-900/40 text-green-400 border-green-700',
  paid:   'bg-blue-900/40 text-blue-400 border-blue-700',
  overdue:'bg-red-900/40 text-red-400 border-red-700',
};

export default function SalesInvoices() {
  const [invoices, setInvoices]   = useState<SalesInvoice[]>([]);
  const [aging, setAging]         = useState<Record<string, number> | null>(null);
  const [tab, setTab]             = useState<'invoices' | 'aging'>('invoices');
  const [loading, setLoading]     = useState(true);
  const [postingId, setPostingId] = useState<string | null>(null);
  const [error, setError]         = useState('');

  // ── New invoice form ─────────────────────────────────────────────────────
  const [customers, setCustomers]   = useState<Customer[]>([]);
  const [showNewForm, setShowNewForm] = useState(false);
  const [newCustomerId, setNewCustomerId] = useState('');
  const [newCustomerName, setNewCustomerName] = useState('');
  const [newInvDate, setNewInvDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [newDueDate, setNewDueDate] = useState(() => {
    const d = new Date(); d.setDate(d.getDate() + 30); return d.toISOString().slice(0, 10);
  });
  type NewInvLine = { description: string; quantity: string; unit_price: string; vat_rate: string };
  const blankInvLine = (): NewInvLine => ({ description: '', quantity: '1', unit_price: '', vat_rate: '5' });
  const [newInvLines, setNewInvLines] = useState<NewInvLine[]>([blankInvLine()]);
  const [creatingInv, setCreatingInv] = useState(false);
  const [createError, setCreateError] = useState('');
  const [createMsg, setCreateMsg] = useState('');

  const loadCustomers = () => {
    svc.listCustomers().then(d => setCustomers(d.customers)).catch(() => {});
  };

  const updateInvLine = (idx: number, patch: Partial<NewInvLine>) =>
    setNewInvLines(prev => prev.map((l, i) => (i === idx ? { ...l, ...patch } : l)));
  const addInvLine = () => setNewInvLines(prev => [...prev, blankInvLine()]);
  const removeInvLine = (idx: number) =>
    setNewInvLines(prev => (prev.length > 1 ? prev.filter((_, i) => i !== idx) : prev));

  const invLineTotal = (l: NewInvLine) => (parseFloat(l.quantity) || 0) * (parseFloat(l.unit_price) || 0);
  const newInvSubtotal = newInvLines.reduce((s, l) => s + invLineTotal(l), 0);
  const newInvVat = newInvLines.reduce((s, l) => s + invLineTotal(l) * ((parseFloat(l.vat_rate) || 0) / 100), 0);
  const newInvLinesFilled = newInvLines.filter(l => l.description.trim() && (parseFloat(l.unit_price) || 0) > 0);
  const newInvValid = !!newCustomerId && newInvLinesFilled.length > 0;

  const resetInvForm = () => {
    setNewCustomerId(''); setNewCustomerName('');
    setNewInvDate(new Date().toISOString().slice(0, 10));
    const d = new Date(); d.setDate(d.getDate() + 30);
    setNewDueDate(d.toISOString().slice(0, 10));
    setNewInvLines([blankInvLine()]);
    setCreateError('');
  };

  const handleCreateCustomer = async () => {
    if (!newCustomerName.trim()) return;
    try {
      const c = await svc.createCustomer({ name: newCustomerName.trim(), credit_limit: 0, payment_terms: 30 });
      loadCustomers();
      setNewCustomerId(c.id);
      setNewCustomerName('');
    } catch (e: unknown) {
      setCreateError(e instanceof Error ? e.message : String(e));
    }
  };

  const handleCreateInvoice = async () => {
    if (!newInvValid) return;
    setCreatingInv(true); setCreateError(''); setCreateMsg('');
    try {
      const lines = newInvLinesFilled.map(l => ({
        description: l.description,
        quantity: parseFloat(l.quantity) || 1,
        unit_price: parseFloat(l.unit_price) || 0,
        vat_rate: parseFloat(l.vat_rate) || 0,
      }));
      const res = await svc.createInvoice({
        customer_id: newCustomerId, invoice_date: newInvDate, due_date: newDueDate, lines,
      });
      setCreateMsg(`Saved draft invoice ${res.invoice_number} — AED ${res.total_amount.toLocaleString()}. Click Approve & Post below to send it to the ledger.`);
      resetInvForm();
      setShowNewForm(false);
      load();
      setTimeout(() => setCreateMsg(''), 8000);
    } catch (e: unknown) {
      setCreateError(e instanceof Error ? e.message : String(e));
    } finally {
      setCreatingInv(false);
    }
  };

  const load = () => {
    setLoading(true);
    Promise.all([
      svc.listInvoices(),
      svc.getARaging(),
    ])
      .then(([inv, ar]) => {
        setInvoices(inv.invoices);
        setAging(ar.buckets);
      })
      .catch(e => setError(e.message))
      .finally(() => setLoading(false));
  };

  useEffect(load, []);
  useEffect(loadCustomers, []);

  const handlePost = async (inv: SalesInvoice) => {
    setError('');
    setPostingId(inv.id);
    try {
      const res = await svc.approveAndPostSalesInvoice(inv.id);
      const num = res.invoice_number || inv.invoice_number;
      toast.success(res.message || arPostedToastMessage(num));
      load();
    } catch (e: unknown) {
      const msg = e instanceof Error ? e.message : 'Post failed';
      // Fall back to the plain GL-posting path (same engine, no Supabase AP-company
      // sync requirement) when that sync hasn't been set up for this workspace —
      // this is a local/offline environment gap, not an invoice problem.
      if (msg.includes('sync AP companies') || msg.includes('Unknown company_id')) {
        try {
          await svc.postInvoice(inv.id);
          toast.success(arPostedToastMessage(inv.invoice_number) + ' (posted without AP-company sync)');
          load();
          return;
        } catch (e2: unknown) {
          const msg2 = e2 instanceof Error ? e2.message : 'Post failed';
          setError(msg2);
          toast.error(msg2);
          return;
        }
      }
      setError(msg);
      toast.error(msg);
    } finally {
      setPostingId(null);
    }
  };

  // ── Credit note ──────────────────────────────────────────────────────────
  const [cnInvoice, setCnInvoice] = useState<SalesInvoice | null>(null);
  const [cnAmount, setCnAmount]   = useState('');
  const [cnReason, setCnReason]   = useState('');
  const [issuingCn, setIssuingCn] = useState(false);
  const [cnError, setCnError]     = useState('');

  const openCreditNote = (inv: SalesInvoice) => {
    setCnInvoice(inv); setCnAmount(''); setCnReason(''); setCnError('');
  };

  const handleIssueCreditNote = async () => {
    if (!cnInvoice) return;
    const amt = parseFloat(cnAmount) || 0;
    if (amt <= 0 || amt > cnInvoice.amount_due + 0.001) {
      setCnError(`Amount must be between 0 and the outstanding balance (AED ${cnInvoice.amount_due.toLocaleString()}).`);
      return;
    }
    setIssuingCn(true); setCnError('');
    try {
      const res = await svc.issueCreditNote(cnInvoice.id, { amount: amt, reason: cnReason || undefined });
      toast.success(`Credit note ${res.credit_note.credit_note_number} issued — outstanding now AED ${res.outstanding_after.toLocaleString()}.`);
      setCnInvoice(null);
      load();
    } catch (e: unknown) {
      const msg = e instanceof Error ? e.message : String(e);
      setCnError(msg);
    } finally {
      setIssuingCn(false);
    }
  };

  // ── Receive payment (cash application) ───────────────────────────────────
  const [payInvoice, setPayInvoice]   = useState<SalesInvoice | null>(null);
  const [payAmount, setPayAmount]     = useState('');
  const [payDate, setPayDate]         = useState(() => new Date().toISOString().slice(0, 10));
  const [payRef, setPayRef]           = useState('');
  const [receivingPay, setReceivingPay] = useState(false);
  const [payError, setPayError]       = useState('');

  const openReceivePayment = (inv: SalesInvoice) => {
    setPayInvoice(inv); setPayAmount(''); setPayDate(new Date().toISOString().slice(0, 10));
    setPayRef(''); setPayError('');
  };

  const handleReceivePayment = async () => {
    if (!payInvoice) return;
    const amt = parseFloat(payAmount) || 0;
    if (amt <= 0 || amt > payInvoice.amount_due + 0.001) {
      setPayError(`Amount must be between 0 and the outstanding balance (AED ${payInvoice.amount_due.toLocaleString()}).`);
      return;
    }
    setReceivingPay(true); setPayError('');
    try {
      await svc.receiveCustomerPayment({
        customer_id: payInvoice.customer_id, invoice_id: payInvoice.id,
        amount: amt, payment_date: payDate, reference: payRef || undefined,
      });
      toast.success(`Payment of AED ${amt.toLocaleString()} received against ${payInvoice.invoice_number}.`);
      setPayInvoice(null);
      load();
    } catch (e: unknown) {
      setPayError(e instanceof Error ? e.message : String(e));
    } finally {
      setReceivingPay(false);
    }
  };

  const arBuckets = aging
    ? [
        { label: 'Current',      value: aging.current,  color: 'text-green-400' },
        { label: '1–30 Days',    value: aging['1_30'],  color: 'text-amber-400' },
        { label: '31–60 Days',   value: aging['31_60'], color: 'text-orange-400' },
        { label: '61–90 Days',   value: aging['61_90'], color: 'text-red-400' },
        { label: '90+ Days',     value: aging['over_90'],color:'text-rose-400' },
      ]
    : [];

  const totalAR = arBuckets.reduce((s, b) => s + (b.value || 0), 0);

  return (
    <div className="min-h-screen bg-gray-950 text-gray-100 p-6">
      <div className="flex items-center justify-between mb-6">
        <div>
          <h1 className="text-2xl font-bold text-white">Sales Invoices</h1>
          <p className="text-gray-400 text-sm mt-1">UAE VAT-compliant AR — TRN required</p>
        </div>
        <div className="flex items-center gap-3">
          <button onClick={load} className="p-2 bg-gray-700 hover:bg-gray-600 rounded-lg transition-colors">
            <RefreshCw size={14} />
          </button>
          <button
            type="button"
            onClick={() => setShowNewForm(v => !v)}
            className="flex items-center gap-2 bg-green-700 hover:bg-green-600 px-4 py-2 rounded-lg text-sm font-medium"
          >
            <FileText size={14} /> {showNewForm ? 'Cancel New Invoice' : 'New Invoice'}
          </button>
        </div>
      </div>

      {error && (
        <div className="bg-red-900/40 border border-red-700 rounded-lg p-3 mb-4 text-sm text-red-300">{error}</div>
      )}
      {createMsg && (
        <div className="bg-emerald-900/30 border border-emerald-700 rounded-lg p-3 mb-4 text-sm text-emerald-300 flex items-start gap-2">
          <CheckCircle size={14} className="mt-0.5 shrink-0" /> {createMsg}
        </div>
      )}

      {showNewForm && (
        <div className="bg-gray-800/60 border border-green-700/60 rounded-xl p-5 mb-6">
          <h3 className="text-sm font-semibold text-white mb-4 flex items-center gap-2">
            <FileText size={16} /> New Customer Invoice
          </h3>

          <div className="grid grid-cols-3 gap-4 mb-4">
            <div>
              <label className="block text-xs text-gray-400 mb-1">Customer</label>
              <select
                value={newCustomerId} onChange={e => setNewCustomerId(e.target.value)}
                className="w-full bg-gray-900 border border-gray-700 rounded-lg px-3 py-2 text-sm text-white"
              >
                <option value="">Select customer…</option>
                {customers.map(c => (
                  <option key={c.id} value={c.id}>{c.name}</option>
                ))}
              </select>
              <div className="flex gap-2 mt-2">
                <input
                  type="text" value={newCustomerName} onChange={e => setNewCustomerName(e.target.value)}
                  placeholder="New customer name"
                  className="flex-1 bg-gray-900 border border-gray-700 rounded-lg px-2 py-1.5 text-xs text-white"
                />
                <button type="button" onClick={() => void handleCreateCustomer()}
                  className="text-xs bg-gray-700 hover:bg-gray-600 px-2 py-1.5 rounded-lg text-white whitespace-nowrap">
                  + Add
                </button>
              </div>
            </div>
            <div>
              <label className="block text-xs text-gray-400 mb-1">Invoice Date</label>
              <input
                type="date" value={newInvDate} onChange={e => setNewInvDate(e.target.value)}
                className="w-full bg-gray-900 border border-gray-700 rounded-lg px-3 py-2 text-sm text-white"
              />
            </div>
            <div>
              <label className="block text-xs text-gray-400 mb-1">Due Date</label>
              <input
                type="date" value={newDueDate} onChange={e => setNewDueDate(e.target.value)}
                className="w-full bg-gray-900 border border-gray-700 rounded-lg px-3 py-2 text-sm text-white"
              />
            </div>
          </div>

          <table className="w-full text-sm mb-3">
            <thead>
              <tr className="text-left text-xs text-gray-400 border-b border-gray-700">
                <th className="py-2 pr-2">Description</th>
                <th className="py-2 pr-2 text-right w-24">Qty</th>
                <th className="py-2 pr-2 text-right w-32">Unit Price</th>
                <th className="py-2 pr-2 text-right w-24">VAT %</th>
                <th className="py-2 pr-2 text-right w-32">Line Total</th>
                <th className="py-2 w-8" />
              </tr>
            </thead>
            <tbody>
              {newInvLines.map((l, idx) => (
                <tr key={idx} className="border-b border-gray-800/60">
                  <td className="py-1.5 pr-2">
                    <input type="text" value={l.description}
                      onChange={e => updateInvLine(idx, { description: e.target.value })}
                      placeholder="Goods or services supplied"
                      className="w-full bg-gray-900 border border-gray-700 rounded px-2 py-1.5 text-sm text-white" />
                  </td>
                  <td className="py-1.5 pr-2">
                    <input type="number" min="0" step="1" value={l.quantity}
                      onChange={e => updateInvLine(idx, { quantity: e.target.value })}
                      className="w-full bg-gray-900 border border-gray-700 rounded px-2 py-1.5 text-sm text-white text-right" />
                  </td>
                  <td className="py-1.5 pr-2">
                    <input type="number" min="0" step="0.01" value={l.unit_price}
                      onChange={e => updateInvLine(idx, { unit_price: e.target.value })}
                      className="w-full bg-gray-900 border border-gray-700 rounded px-2 py-1.5 text-sm text-white text-right" />
                  </td>
                  <td className="py-1.5 pr-2">
                    <select value={l.vat_rate} onChange={e => updateInvLine(idx, { vat_rate: e.target.value })}
                      className="w-full bg-gray-900 border border-gray-700 rounded px-2 py-1.5 text-sm text-white text-right">
                      <option value="5">5%</option>
                      <option value="0">0%</option>
                    </select>
                  </td>
                  <td className="py-1.5 pr-2 text-right text-gray-300">
                    {invLineTotal(l).toLocaleString(undefined, { minimumFractionDigits: 2 })}
                  </td>
                  <td className="py-1.5 text-center">
                    {newInvLines.length > 1 && (
                      <button type="button" onClick={() => removeInvLine(idx)} className="text-gray-500 hover:text-red-400">
                        <Trash2 size={14} />
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
            <tfoot>
              <tr className="font-medium text-gray-300">
                <td colSpan={4} className="py-2 text-right pr-2">Subtotal / VAT</td>
                <td colSpan={2} className="py-2 text-right">
                  {newInvSubtotal.toLocaleString(undefined, { minimumFractionDigits: 2 })} + {newInvVat.toLocaleString(undefined, { minimumFractionDigits: 2 })} VAT
                  {' = '}AED {(newInvSubtotal + newInvVat).toLocaleString(undefined, { minimumFractionDigits: 2 })}
                </td>
              </tr>
            </tfoot>
          </table>

          <button type="button" onClick={addInvLine} className="text-xs text-green-400 hover:text-green-300 mb-4">
            + Add line
          </button>

          {createError && (
            <div className="bg-red-900/30 border border-red-700 rounded-lg p-2.5 mb-3 text-xs text-red-300">{createError}</div>
          )}

          <div className="flex items-center gap-3">
            <button
              type="button"
              disabled={!newInvValid || creatingInv}
              onClick={() => void handleCreateInvoice()}
              className="flex items-center gap-2 bg-green-700 hover:bg-green-600 disabled:opacity-40 disabled:cursor-not-allowed px-4 py-2 rounded-lg text-sm font-medium"
            >
              {creatingInv ? <RefreshCw size={14} className="animate-spin" /> : <CheckCircle size={14} />}
              {creatingInv ? 'Saving…' : 'Save as Draft'}
            </button>
            <button type="button" onClick={() => { setShowNewForm(false); resetInvForm(); }}
              className="px-4 py-2 rounded-lg text-sm text-gray-400 hover:text-gray-200">
              Cancel
            </button>
            <span className="text-xs text-gray-500">
              Saved as a draft invoice — click Approve &amp; Post in the list below to raise the VAT-compliant invoice and post to the GL.
            </span>
          </div>
        </div>
      )}

      {/* Tabs */}
      <div className="flex gap-1 mb-6 bg-gray-800/60 p-1 rounded-xl w-fit">
        {(['invoices', 'aging'] as const).map(t => (
          <button
            key={t}
            onClick={() => setTab(t)}
            className={`px-4 py-2 rounded-lg text-sm font-medium transition-colors capitalize ${
              tab === t ? 'bg-green-700 text-white' : 'text-gray-400 hover:text-white'
            }`}
          >
            {t === 'invoices' ? 'Invoices' : 'AR Aging'}
          </button>
        ))}
      </div>

      {tab === 'aging' && (
        <div>
          <div className="grid grid-cols-5 gap-4 mb-6">
            {arBuckets.map(b => (
              <div key={b.label} className="bg-gray-800/60 border border-gray-700 rounded-xl p-4">
                <p className="text-xs text-gray-400 mb-1">{b.label}</p>
                <p className={`text-lg font-bold ${b.color}`}>
                  AED {(b.value || 0).toLocaleString()}
                </p>
                <p className="text-xs text-gray-600 mt-1">
                  {totalAR ? Math.round((b.value || 0) / totalAR * 100) : 0}%
                </p>
              </div>
            ))}
          </div>
          {totalAR > 0 && (
            <div className="bg-gray-800/60 border border-gray-700 rounded-xl p-4 flex items-center gap-3">
              <AlertTriangle size={16} className="text-amber-400" />
              <span className="text-sm text-gray-300">
                Total AR Outstanding: <span className="text-white font-semibold">AED {totalAR.toLocaleString()}</span>
              </span>
            </div>
          )}
        </div>
      )}

      {tab === 'invoices' && (
        <div className="bg-gray-800/60 border border-gray-700 rounded-xl overflow-hidden">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-gray-700 bg-gray-800/80">
                <th className="px-4 py-3 text-left text-xs text-gray-400 font-semibold">Invoice #</th>
                <th className="px-4 py-3 text-left text-xs text-gray-400 font-semibold">Customer</th>
                <th className="px-4 py-3 text-left text-xs text-gray-400 font-semibold">Date</th>
                <th className="px-4 py-3 text-left text-xs text-gray-400 font-semibold">Due</th>
                <th className="px-4 py-3 text-right text-xs text-gray-400 font-semibold">Subtotal</th>
                <th className="px-4 py-3 text-right text-xs text-gray-400 font-semibold">VAT</th>
                <th className="px-4 py-3 text-right text-xs text-gray-400 font-semibold">Total</th>
                <th className="px-4 py-3 text-center text-xs text-gray-400 font-semibold">Status</th>
                <th className="px-4 py-3 text-center text-xs text-gray-400 font-semibold">Action</th>
              </tr>
            </thead>
            <tbody>
              {loading ? (
                Array.from({ length: 6 }).map((_, i) => (
                  <tr key={i} className="border-b border-gray-700/50">
                    {Array.from({ length: 9 }).map((_, j) => (
                      <td key={j} className="px-4 py-3">
                        <div className="h-3 bg-gray-700 rounded animate-pulse" />
                      </td>
                    ))}
                  </tr>
                ))
              ) : invoices.length === 0 ? (
                <tr>
                  <td colSpan={9} className="px-4 py-12 text-center text-gray-500">
                    No invoices yet. Click "New Invoice" to create one.
                  </td>
                </tr>
              ) : (
                invoices.map(inv => (
                  <tr key={inv.id} className="border-b border-gray-700/30 hover:bg-gray-700/20 transition-colors">
                    <td className="px-4 py-3 font-mono text-blue-400 text-xs">{inv.invoice_number}</td>
                    <td className="px-4 py-3 text-gray-300 text-xs">{inv.customer_id.slice(0, 8)}…</td>
                    <td className="px-4 py-3 text-gray-400 text-xs">{inv.invoice_date}</td>
                    <td className="px-4 py-3 text-gray-400 text-xs">{inv.due_date}</td>
                    <td className="px-4 py-3 text-right text-white text-xs">{inv.subtotal.toLocaleString()}</td>
                    <td className="px-4 py-3 text-right text-amber-400 text-xs">{inv.vat_amount.toLocaleString()}</td>
                    <td className="px-4 py-3 text-right text-white font-medium text-xs">{inv.total_amount.toLocaleString()}</td>
                    <td className="px-4 py-3 text-center">
                      <span className={`text-xs border px-2 py-0.5 rounded-full ${STATUS_STYLE[inv.status] ?? STATUS_STYLE.draft}`}>
                        {inv.status}
                      </span>
                    </td>
                    <td className="px-4 py-3 text-center">
                      <div className="flex items-center justify-center gap-2 flex-wrap">
                        {(inv.status === 'draft' || inv.status === 'pending') && (
                          <button
                            onClick={() => void handlePost(inv)}
                            disabled={postingId === inv.id}
                            className="text-xs bg-green-700 hover:bg-green-600 px-3 py-1 rounded text-white transition-colors disabled:opacity-50"
                          >
                            {postingId === inv.id ? 'Posting…' : 'Approve & Post'}
                          </button>
                        )}
                        {(inv.status === 'posted' || inv.status === 'partial') && inv.amount_due > 0 && (
                          <button
                            onClick={() => openReceivePayment(inv)}
                            className="text-xs bg-teal-900/60 hover:bg-teal-800 border border-teal-700 px-3 py-1 rounded text-teal-200 transition-colors"
                          >
                            Receive Payment
                          </button>
                        )}
                        {(inv.status === 'posted' || inv.status === 'partial') && inv.amount_due > 0 && (
                          <button
                            onClick={() => openCreditNote(inv)}
                            className="text-xs bg-rose-900/60 hover:bg-rose-800 border border-rose-700 px-3 py-1 rounded text-rose-200 transition-colors"
                          >
                            Credit Note
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      )}

      {payInvoice && (
        <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50 p-4">
          <div className="bg-gray-900 border border-teal-700/60 rounded-xl p-6 w-full max-w-md">
            <h3 className="text-sm font-semibold text-white mb-1">Receive Payment</h3>
            <p className="text-xs text-gray-400 mb-4">
              Against invoice <span className="font-mono text-blue-400">{payInvoice.invoice_number}</span> —
              outstanding AED {payInvoice.amount_due.toLocaleString()}
            </p>

            <div className="grid grid-cols-2 gap-3 mb-3">
              <div>
                <label className="block text-xs text-gray-400 mb-1">Amount (AED)</label>
                <input
                  type="number" min="0" max={payInvoice.amount_due} step="0.01"
                  value={payAmount} onChange={e => setPayAmount(e.target.value)}
                  className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-white"
                />
              </div>
              <div>
                <label className="block text-xs text-gray-400 mb-1">Payment Date</label>
                <input
                  type="date" value={payDate} onChange={e => setPayDate(e.target.value)}
                  className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-white"
                />
              </div>
            </div>

            <label className="block text-xs text-gray-400 mb-1">Reference</label>
            <input
              type="text" value={payRef} onChange={e => setPayRef(e.target.value)}
              placeholder="Bank transfer ref, cheque no., etc."
              className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-white mb-4"
            />

            {payError && (
              <div className="bg-red-900/30 border border-red-700 rounded-lg p-2.5 mb-3 text-xs text-red-300">{payError}</div>
            )}

            <div className="flex items-center gap-3">
              <button
                type="button"
                disabled={receivingPay}
                onClick={() => void handleReceivePayment()}
                className="flex items-center gap-2 bg-teal-700 hover:bg-teal-600 disabled:opacity-40 px-4 py-2 rounded-lg text-sm font-medium text-white"
              >
                {receivingPay ? <RefreshCw size={14} className="animate-spin" /> : null}
                {receivingPay ? 'Recording…' : 'Record Payment'}
              </button>
              <button type="button" onClick={() => setPayInvoice(null)}
                className="px-4 py-2 rounded-lg text-sm text-gray-400 hover:text-gray-200">
                Cancel
              </button>
            </div>
          </div>
        </div>
      )}

      {cnInvoice && (
        <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50 p-4">
          <div className="bg-gray-900 border border-rose-700/60 rounded-xl p-6 w-full max-w-md">
            <h3 className="text-sm font-semibold text-white mb-1">Issue Credit Note</h3>
            <p className="text-xs text-gray-400 mb-4">
              Against invoice <span className="font-mono text-blue-400">{cnInvoice.invoice_number}</span> —
              outstanding AED {cnInvoice.amount_due.toLocaleString()}
            </p>

            <label className="block text-xs text-gray-400 mb-1">Credit Amount (AED)</label>
            <input
              type="number" min="0" max={cnInvoice.amount_due} step="0.01"
              value={cnAmount} onChange={e => setCnAmount(e.target.value)}
              className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-white mb-3"
            />

            <label className="block text-xs text-gray-400 mb-1">Reason</label>
            <input
              type="text" value={cnReason} onChange={e => setCnReason(e.target.value)}
              placeholder="Returned goods, pricing error, etc."
              className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm text-white mb-4"
            />

            {cnError && (
              <div className="bg-red-900/30 border border-red-700 rounded-lg p-2.5 mb-3 text-xs text-red-300">{cnError}</div>
            )}

            <div className="flex items-center gap-3">
              <button
                type="button"
                disabled={issuingCn}
                onClick={() => void handleIssueCreditNote()}
                className="flex items-center gap-2 bg-rose-700 hover:bg-rose-600 disabled:opacity-40 px-4 py-2 rounded-lg text-sm font-medium text-white"
              >
                {issuingCn ? <RefreshCw size={14} className="animate-spin" /> : null}
                {issuingCn ? 'Issuing…' : 'Issue Credit Note'}
              </button>
              <button type="button" onClick={() => setCnInvoice(null)}
                className="px-4 py-2 rounded-lg text-sm text-gray-400 hover:text-gray-200">
                Cancel
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
