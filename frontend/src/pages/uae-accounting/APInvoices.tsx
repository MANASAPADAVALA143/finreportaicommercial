/**
 * AP Invoices — UAE vendor purchase invoices (Accounts Payable)
 * Wired to the existing /api/uae/full/vendors and /purchase-invoices routes.
 */
import { useEffect, useState } from 'react';
import { FileText, AlertTriangle, RefreshCw, CheckCircle } from 'lucide-react';
import * as svc from '../../services/uaeFullAccounting.service';
import type { Vendor, PurchaseInvoice } from '../../services/uaeFullAccounting.service';

const STATUS_STYLE: Record<string, string> = {
  draft:    'bg-gray-700 text-gray-300 border-gray-600',
  approved: 'bg-blue-900/40 text-blue-400 border-blue-700',
  posted:   'bg-green-900/40 text-green-400 border-green-700',
  paid:     'bg-green-900/40 text-green-400 border-green-700',
  overdue:  'bg-red-900/40 text-red-400 border-red-700',
};

export default function APInvoices() {
  const [invoices, setInvoices] = useState<PurchaseInvoice[]>([]);
  const [vendors, setVendors]   = useState<Vendor[]>([]);
  const [loading, setLoading]   = useState(true);
  const [error, setError]       = useState('');
  const [postingId, setPostingId] = useState<string | null>(null);

  // ── New invoice form ─────────────────────────────────────────────────────
  const [showNewForm, setShowNewForm] = useState(false);
  const [newVendorId, setNewVendorId] = useState('');
  const [newVendorName, setNewVendorName] = useState('');
  const [invNumber, setInvNumber]     = useState('');
  const [invDate, setInvDate]         = useState(() => new Date().toISOString().slice(0, 10));
  const [dueDate, setDueDate]         = useState(() => {
    const d = new Date(); d.setDate(d.getDate() + 30); return d.toISOString().slice(0, 10);
  });
  const [description, setDescription] = useState('');
  const [subtotal, setSubtotal]       = useState('');
  const [vatRate, setVatRate]         = useState('5');
  const [creatingInv, setCreatingInv] = useState(false);
  const [createError, setCreateError] = useState('');
  const [createMsg, setCreateMsg]     = useState('');

  const load = () => {
    setLoading(true);
    Promise.all([svc.listPurchaseInvoices(), svc.listVendors()])
      .then(([inv, v]) => { setInvoices(inv.invoices); setVendors(v.vendors); })
      .catch(e => setError(e instanceof Error ? e.message : String(e)))
      .finally(() => setLoading(false));
  };

  useEffect(load, []);

  const vatAmount = (parseFloat(subtotal) || 0) * (parseFloat(vatRate) || 0) / 100;
  const totalAmount = (parseFloat(subtotal) || 0) + vatAmount;
  const newInvValid = !!newVendorId && (parseFloat(subtotal) || 0) > 0 && description.trim().length > 0;

  const resetForm = () => {
    setNewVendorId(''); setNewVendorName(''); setInvNumber('');
    setInvDate(new Date().toISOString().slice(0, 10));
    const d = new Date(); d.setDate(d.getDate() + 30);
    setDueDate(d.toISOString().slice(0, 10));
    setDescription(''); setSubtotal(''); setVatRate('5'); setCreateError('');
  };

  const handleCreateVendor = async () => {
    if (!newVendorName.trim()) return;
    try {
      const v = await svc.createVendor({ name: newVendorName.trim(), payment_terms: 30 });
      load();
      setNewVendorId(v.id);
      setNewVendorName('');
    } catch (e: unknown) {
      setCreateError(e instanceof Error ? e.message : String(e));
    }
  };

  const handleCreateInvoice = async () => {
    if (!newInvValid) return;
    setCreatingInv(true); setCreateError(''); setCreateMsg('');
    try {
      const res = await svc.createPurchaseInvoice({
        invoice_number: invNumber || `BILL-${Date.now().toString().slice(-6)}`,
        vendor_id: newVendorId,
        invoice_date: invDate,
        due_date: dueDate,
        subtotal: parseFloat(subtotal) || 0,
        vat_amount: vatAmount,
        total_amount: totalAmount,
        description: description || 'AP Invoice',
        vat_treatment: parseFloat(vatRate) > 0 ? 'standard_rated' : 'zero_rated',
      });
      setCreateMsg(`Saved vendor invoice ${res.invoice_number} — AED ${totalAmount.toLocaleString()}.`);
      resetForm();
      setShowNewForm(false);
      load();
      setTimeout(() => setCreateMsg(''), 8000);
    } catch (e: unknown) {
      setCreateError(e instanceof Error ? e.message : String(e));
    } finally {
      setCreatingInv(false);
    }
  };

  const handlePost = async (inv: PurchaseInvoice) => {
    setError(''); setPostingId(inv.id);
    try {
      await svc.postPurchaseInvoice(inv.id);
      setCreateMsg(`Posted ${inv.invoice_number} to the GL.`);
      load();
      setTimeout(() => setCreateMsg(''), 6000);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setPostingId(null);
    }
  };

  const vendorName = (id: string) => vendors.find(v => v.id === id)?.name ?? id.slice(0, 8) + '…';
  const totalOutstanding = invoices.reduce((s, i) => s + (i.outstanding || 0), 0);

  return (
    <div className="min-h-screen bg-gray-950 text-gray-100 p-6">
      <div className="flex items-center justify-between mb-6">
        <div>
          <h1 className="text-2xl font-bold text-white">AP Invoices</h1>
          <p className="text-gray-400 text-sm mt-1">Vendor purchase invoices — Accounts Payable</p>
        </div>
        <div className="flex items-center gap-3">
          <button onClick={load} className="p-2 bg-gray-700 hover:bg-gray-600 rounded-lg transition-colors">
            <RefreshCw size={14} />
          </button>
          <button
            type="button"
            onClick={() => setShowNewForm(v => !v)}
            className="flex items-center gap-2 bg-amber-700 hover:bg-amber-600 px-4 py-2 rounded-lg text-sm font-medium"
          >
            <FileText size={14} /> {showNewForm ? 'Cancel New Invoice' : 'New Vendor Invoice'}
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

      {totalOutstanding > 0 && (
        <div className="bg-gray-800/60 border border-gray-700 rounded-xl p-4 flex items-center gap-3 mb-6 w-fit">
          <AlertTriangle size={16} className="text-amber-400" />
          <span className="text-sm text-gray-300">
            Total AP Outstanding: <span className="text-white font-semibold">AED {totalOutstanding.toLocaleString()}</span>
          </span>
        </div>
      )}

      {showNewForm && (
        <div className="bg-gray-800/60 border border-amber-700/60 rounded-xl p-5 mb-6">
          <h3 className="text-sm font-semibold text-white mb-4 flex items-center gap-2">
            <FileText size={16} /> New Vendor Invoice
          </h3>

          <div className="grid grid-cols-4 gap-4 mb-4">
            <div>
              <label className="block text-xs text-gray-400 mb-1">Vendor</label>
              <select
                value={newVendorId} onChange={e => setNewVendorId(e.target.value)}
                className="w-full bg-gray-900 border border-gray-700 rounded-lg px-3 py-2 text-sm text-white"
              >
                <option value="">Select vendor…</option>
                {vendors.map(v => (
                  <option key={v.id} value={v.id}>{v.name}</option>
                ))}
              </select>
              <div className="flex gap-2 mt-2">
                <input
                  type="text" value={newVendorName} onChange={e => setNewVendorName(e.target.value)}
                  placeholder="New vendor name"
                  className="flex-1 bg-gray-900 border border-gray-700 rounded-lg px-2 py-1.5 text-xs text-white"
                />
                <button type="button" onClick={() => void handleCreateVendor()}
                  className="text-xs bg-gray-700 hover:bg-gray-600 px-2 py-1.5 rounded-lg text-white whitespace-nowrap">
                  + Add
                </button>
              </div>
            </div>
            <div>
              <label className="block text-xs text-gray-400 mb-1">Invoice #</label>
              <input
                type="text" value={invNumber} onChange={e => setInvNumber(e.target.value)}
                placeholder="Auto-generated if blank"
                className="w-full bg-gray-900 border border-gray-700 rounded-lg px-3 py-2 text-sm text-white"
              />
            </div>
            <div>
              <label className="block text-xs text-gray-400 mb-1">Invoice Date</label>
              <input
                type="date" value={invDate} onChange={e => setInvDate(e.target.value)}
                className="w-full bg-gray-900 border border-gray-700 rounded-lg px-3 py-2 text-sm text-white"
              />
            </div>
            <div>
              <label className="block text-xs text-gray-400 mb-1">Due Date</label>
              <input
                type="date" value={dueDate} onChange={e => setDueDate(e.target.value)}
                className="w-full bg-gray-900 border border-gray-700 rounded-lg px-3 py-2 text-sm text-white"
              />
            </div>
          </div>

          <div className="mb-4">
            <label className="block text-xs text-gray-400 mb-1">Description</label>
            <input
              type="text" value={description} onChange={e => setDescription(e.target.value)}
              placeholder="Goods or services received"
              className="w-full bg-gray-900 border border-gray-700 rounded-lg px-3 py-2 text-sm text-white"
            />
          </div>

          <div className="grid grid-cols-3 gap-4 mb-4">
            <div>
              <label className="block text-xs text-gray-400 mb-1">Subtotal (AED)</label>
              <input
                type="number" min="0" step="0.01" value={subtotal}
                onChange={e => setSubtotal(e.target.value)}
                className="w-full bg-gray-900 border border-gray-700 rounded-lg px-3 py-2 text-sm text-white text-right"
              />
            </div>
            <div>
              <label className="block text-xs text-gray-400 mb-1">VAT %</label>
              <select
                value={vatRate} onChange={e => setVatRate(e.target.value)}
                className="w-full bg-gray-900 border border-gray-700 rounded-lg px-3 py-2 text-sm text-white text-right"
              >
                <option value="5">5%</option>
                <option value="0">0%</option>
              </select>
            </div>
            <div>
              <label className="block text-xs text-gray-400 mb-1">Total</label>
              <input
                type="text" disabled
                value={`AED ${totalAmount.toLocaleString(undefined, { minimumFractionDigits: 2 })}`}
                className="w-full bg-gray-900/50 border border-gray-700 rounded-lg px-3 py-2 text-sm text-white text-right font-medium"
              />
            </div>
          </div>

          {createError && (
            <div className="bg-red-900/30 border border-red-700 rounded-lg p-2.5 mb-3 text-xs text-red-300">{createError}</div>
          )}

          <div className="flex items-center gap-3">
            <button
              type="button"
              disabled={!newInvValid || creatingInv}
              onClick={() => void handleCreateInvoice()}
              className="flex items-center gap-2 bg-amber-700 hover:bg-amber-600 disabled:opacity-40 disabled:cursor-not-allowed px-4 py-2 rounded-lg text-sm font-medium"
            >
              {creatingInv ? <RefreshCw size={14} className="animate-spin" /> : <CheckCircle size={14} />}
              {creatingInv ? 'Saving…' : 'Save Vendor Invoice'}
            </button>
            <button type="button" onClick={() => { setShowNewForm(false); resetForm(); }}
              className="px-4 py-2 rounded-lg text-sm text-gray-400 hover:text-gray-200">
              Cancel
            </button>
          </div>
        </div>
      )}

      <div className="bg-gray-800/60 border border-gray-700 rounded-xl overflow-hidden">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-gray-700 bg-gray-800/80">
              <th className="px-4 py-3 text-left text-xs text-gray-400 font-semibold">Invoice #</th>
              <th className="px-4 py-3 text-left text-xs text-gray-400 font-semibold">Vendor</th>
              <th className="px-4 py-3 text-left text-xs text-gray-400 font-semibold">Date</th>
              <th className="px-4 py-3 text-right text-xs text-gray-400 font-semibold">Total</th>
              <th className="px-4 py-3 text-right text-xs text-gray-400 font-semibold">Outstanding</th>
              <th className="px-4 py-3 text-center text-xs text-gray-400 font-semibold">Status</th>
              <th className="px-4 py-3 text-center text-xs text-gray-400 font-semibold">Action</th>
            </tr>
          </thead>
          <tbody>
            {loading ? (
              Array.from({ length: 5 }).map((_, i) => (
                <tr key={i} className="border-b border-gray-700/50">
                  {Array.from({ length: 7 }).map((_, j) => (
                    <td key={j} className="px-4 py-3"><div className="h-3 bg-gray-700 rounded animate-pulse" /></td>
                  ))}
                </tr>
              ))
            ) : invoices.length === 0 ? (
              <tr>
                <td colSpan={7} className="px-4 py-12 text-center text-gray-500">
                  No vendor invoices yet. Click "New Vendor Invoice" to create one.
                </td>
              </tr>
            ) : (
              invoices.map(inv => (
                <tr key={inv.id} className="border-b border-gray-700/30 hover:bg-gray-700/20 transition-colors">
                  <td className="px-4 py-3 font-mono text-amber-400 text-xs">{inv.invoice_number}</td>
                  <td className="px-4 py-3 text-gray-300 text-xs">{vendorName(inv.vendor_id)}</td>
                  <td className="px-4 py-3 text-gray-400 text-xs">{inv.invoice_date}</td>
                  <td className="px-4 py-3 text-right text-white font-medium text-xs">{inv.total_amount.toLocaleString()}</td>
                  <td className="px-4 py-3 text-right text-amber-300 text-xs">{inv.outstanding.toLocaleString()}</td>
                  <td className="px-4 py-3 text-center">
                    <span className={`text-xs border px-2 py-0.5 rounded-full ${STATUS_STYLE[inv.status] ?? STATUS_STYLE.draft}`}>
                      {inv.status}
                    </span>
                  </td>
                  <td className="px-4 py-3 text-center">
                    {inv.status !== 'posted' && (
                      <button
                        onClick={() => void handlePost(inv)}
                        disabled={postingId === inv.id}
                        className="text-xs bg-amber-700 hover:bg-amber-600 px-3 py-1 rounded text-white transition-colors disabled:opacity-50"
                      >
                        {postingId === inv.id ? 'Posting…' : 'Post to GL'}
                      </button>
                    )}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
