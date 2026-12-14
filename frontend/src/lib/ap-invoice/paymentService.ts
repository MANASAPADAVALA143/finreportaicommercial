import { supabase } from './supabase';
import type { Invoice, PaymentBatch } from './supabase';
import { logAction, getInvoiceflowWorkEmail } from './auditService';
import { getMyCompany, requireCompanyId } from './companyService';
import { notifyVendorStatusByInvoiceId } from './whatsappService';
import {
  buildCashFlowWeeks,
  effectivePaymentDate,
  isInvoiceOverdueByDate,
  normalizedOpenPaymentStatus,
} from './paymentStatus';
import { getStoredWorkspaceId, workspaceHeaders } from '../../services/workspaceService';
import { getStoredAccessToken } from '../../utils/authToken';

export {
  normalizedOpenPaymentStatus,
  isInvoiceOpenForPayment,
  isInvoiceOverdueByDate,
  effectivePaymentDate,
  buildCashFlowWeeks,
} from './paymentStatus';

const API_BASE = (import.meta.env.VITE_API_URL && String(import.meta.env.VITE_API_URL).trim()) || '';

export {
  AP_SETTLEMENT_CASH_LEAVES,
  DEFAULT_AP_SETTLEMENT_BANK_CODE,
  apSettlementBankLabel,
  buildSettleInvoicePayload,
  mapPaymentBankSelectionToGlCode,
  resolveSettleBankAccountCode,
} from './paymentBankGl';

import { buildSettleInvoicePayload } from './paymentBankGl';

/** Mark selected invoices as scheduled for a given payment date */
export async function schedulePayments(invoiceIds: string[], paymentDate: string) {
  if (!invoiceIds.length) return;
  const { error } = await supabase
    .from('invoices')
    .update({
      payment_status: 'scheduled',
      scheduled_payment_date: paymentDate,
    })
    .in('id', invoiceIds);
  if (error) throw error;
  logAction('payment.scheduled', 'invoice', null, getInvoiceflowWorkEmail(), {
    invoiceIds,
    paymentDate,
  });
}

export type SettleApResult = {
  ok: boolean;
  duplicate?: boolean;
  journal_entry_id?: string;
  je_reference?: string;
  amount?: number;
  outstanding_after?: number | null;
  fully_settled?: boolean;
  message?: string;
};

/**
 * Slice 1: post settlement JE (Dr 3001 / Cr bank) before any Paid status write.
 * Fail-closed — do not mark Paid if this throws.
 */
export async function settleApInvoice(params: {
  invoiceId: string;
  companyId: string;
  amount?: number;
  paymentReference?: string;
  paymentDate?: string;
  idempotencyKey?: string;
  /** Approved GL cash leaf (1001–1004). Omit/blank → backend defaults to 1002. */
  bankAccountCode?: string | null;
  /** UI selection (code or known label); mapped before send. Unknown → throw. */
  paymentBank?: string | null;
}): Promise<SettleApResult> {
  const token = getStoredAccessToken();
  const workspace_id =
    localStorage.getItem('active_workspace_id') ||
    getStoredWorkspaceId() ||
    localStorage.getItem('gnanova_workspace_id') ||
    '';
  const body = buildSettleInvoicePayload({
    invoiceId: params.invoiceId,
    companyId: params.companyId,
    workspaceId: workspace_id,
    amount: params.amount,
    paymentReference: params.paymentReference,
    paymentDate: params.paymentDate,
    idempotencyKey: params.idempotencyKey,
    bankAccountCode: params.bankAccountCode,
    paymentBank: params.paymentBank,
  });
  const res = await fetch(`${API_BASE}/api/uae/ap/settle-invoice`, {
    method: 'POST',
    headers: {
      ...workspaceHeaders(token, { 'Content-Type': 'application/json' }),
    },
    credentials: 'include',
    body: JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = data?.detail;
    const msg =
      typeof detail === 'string'
        ? detail
        : detail?.message || detail?.code || `Settlement failed (${res.status})`;
    throw new Error(msg);
  }
  return data as SettleApResult;
}

/** Mark invoices as paid — settlement JE required first (Slice 1 gate). */
export async function markAsPaid(invoiceIds: string[], paymentReference: string) {
  if (!invoiceIds.length) return;
  const company = await getMyCompany();
  if (!company?.id) {
    throw new Error('Select a company before marking invoices paid.');
  }

  for (const id of invoiceIds) {
    // Do not pass invoice total — backend settles current outstanding.
    const settle = await settleApInvoice({
      invoiceId: id,
      companyId: company.id,
      paymentReference,
      idempotencyKey: paymentReference || `mark-paid:${id}`,
    });
    if (!settle.ok) {
      throw new Error(settle.message || 'Settlement journal was not posted');
    }
    // Require explicit fully_settled === true (missing/undefined is NOT paid).
    if (settle.fully_settled !== true) {
      const { error: partialErr } = await supabase
        .from('invoices')
        .update({
          payment_status: 'partial',
          payment_reference: paymentReference,
        })
        .eq('id', id);
      if (partialErr) throw partialErr;
      continue;
    }
    const { error } = await supabase
      .from('invoices')
      .update({
        payment_status: 'paid',
        payment_reference: paymentReference,
        paid_at: new Date().toISOString(),
        status: 'Paid',
      })
      .eq('id', id);
    if (error) throw error;
    void notifyVendorStatusByInvoiceId(id, 'Paid');
  }

  logAction('payment.marked_paid', 'invoice', null, getInvoiceflowWorkEmail(), {
    invoiceIds,
    paymentReference,
  });
}

/** Invoices in the payment queue: unpaid / overdue / scheduled, not fully paid in workflow */
export async function getPaymentQueue(days = 30) {
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  const end = new Date(today.getTime() + days * 86400000);
  const endStr = end.toISOString().slice(0, 10);

  const { data, error } = await supabase
    .from('invoices')
    .select('*')
    .neq('status', 'Paid')
    .order('due_date', { ascending: true });

  if (error) throw error;
  const rows = (data || []) as Invoice[];

  return rows.filter((inv) => {
    const ps = normalizedOpenPaymentStatus(inv);
    if (ps === 'paid') return false;
    const eff = effectivePaymentDate(inv);
    if (!eff) return false;
    const d = new Date(eff + 'T12:00:00');
    if (d < today) return true;
    return eff <= endStr;
  });
}

/** Invoices with a date falling in [start, end] on due_date or scheduled_payment_date */
export async function getCalendarInvoices(start: string, end: string) {
  const { data, error } = await supabase.from('invoices').select('*').order('due_date', { ascending: true });
  if (error) throw error;
  const rows = (data || []) as Invoice[];
  return rows.filter((inv) => {
    const due = inv.due_date?.slice(0, 10);
    const sched = inv.scheduled_payment_date?.slice(0, 10);
    const inRange = (d: string | null | undefined) =>
      !!d && d >= start && d <= end;
    return inRange(due) || inRange(sched);
  });
}

/** Create a payment batch from selected invoices */
export async function createPaymentBatch(
  invoiceIds: string[],
  batchDate: string,
  createdBy: string,
  notes?: string
): Promise<PaymentBatch> {
  if (!invoiceIds.length) {
    throw new Error('No invoices selected for batch');
  }
  const { data: invs, error: selErr } = await supabase
    .from('invoices')
    .select('total_amount')
    .in('id', invoiceIds);
  if (selErr) throw selErr;
  const total = (invs ?? []).reduce((sum, i) => sum + Number((i as { total_amount?: number }).total_amount ?? 0), 0);

  const company_id = await requireCompanyId();
  const { data, error } = await supabase
    .from('payment_batches')
    .insert({
      company_id,
      batch_date: batchDate,
      invoice_ids: invoiceIds,
      total_amount: total,
      created_by: createdBy || null,
      notes: notes ?? null,
      status: 'draft',
    })
    .select()
    .single();
  if (error) throw error;
  const batch = data as PaymentBatch;
  logAction('payment.batch_exported', 'payment_batch', batch.id, createdBy || getInvoiceflowWorkEmail(), {
    invoiceCount: invoiceIds.length,
    totalAmount: total,
  });
  return batch;
}

export async function listPaymentBatches(): Promise<PaymentBatch[]> {
  const { data, error } = await supabase
    .from('payment_batches')
    .select('*')
    .order('created_at', { ascending: false });
  if (error) throw error;
  return (data || []) as PaymentBatch[];
}

export async function updatePaymentBatchStatus(id: string, status: PaymentBatch['status']) {
  const { error } = await supabase.from('payment_batches').update({ status }).eq('id', id);
  if (error) throw error;
}

export async function fetchInvoicesByIds(ids: string[]): Promise<Invoice[]> {
  if (!ids.length) return [];
  const { data, error } = await supabase.from('invoices').select('*').in('id', ids);
  if (error) throw error;
  return (data || []) as Invoice[];
}

const CLOSED_PAYMENT_STATUSES = new Set(['paid', 'cancelled', 'frozen']);

function shouldMarkOverdue(
  inv: Pick<Invoice, 'status' | 'payment_status' | 'due_date'>,
  today: string,
): boolean {
  if (!isInvoiceOverdueByDate(inv, today)) return false;
  const ps = String(inv.payment_status ?? 'unpaid').trim().toLowerCase();
  return !CLOSED_PAYMENT_STATUSES.has(ps);
}

/** Mark overdue invoices (call on aging / calendar page load). */
export async function markOverdueInvoices(): Promise<number> {
  const today = new Date().toISOString().split('T')[0];
  const company_id = (await getMyCompany())?.id;

  const { data, error } = await supabase.rpc('mark_overdue_invoices');
  if (!error && data != null) {
    const rpcCount = typeof data === 'number' ? data : Number(data) || 0;
    if (rpcCount > 0) return rpcCount;
  } else if (error) {
    console.warn('mark_overdue_invoices RPC:', error.message);
  }

  let selectQ = supabase
    .from('invoices')
    .select('id, status, payment_status, due_date')
    .neq('status', 'Paid')
    .lt('due_date', today);
  if (company_id) selectQ = selectQ.eq('company_id', company_id);

  const { data: candidates, error: selErr } = await selectQ;
  if (selErr) {
    console.warn('markOverdueInvoices select:', selErr.message);
    return 0;
  }

  const ids = (candidates ?? [])
    .filter((row) => shouldMarkOverdue(row as Invoice, today))
    .map((row) => row.id);
  if (!ids.length) return 0;

  let updateQ = supabase.from('invoices').update({ payment_status: 'overdue' }).in('id', ids);
  if (company_id) updateQ = updateQ.eq('company_id', company_id);

  const { data: updated, error: updErr } = await updateQ.select('id');
  if (updErr) {
    console.warn('markOverdueInvoices update:', updErr.message);
    return 0;
  }
  return updated?.length ?? 0;
}

/** Cash flow for next ~30 days — grouped by week (unpaid vs scheduled by effective pay date) */
export async function getCashFlowForecast() {
  const { data: all, error } = await supabase
    .from('invoices')
    .select('due_date, scheduled_payment_date, total_amount, payment_status, status');
  if (error) throw error;
  const rows = (all || []) as Pick<
    Invoice,
    'due_date' | 'scheduled_payment_date' | 'total_amount' | 'payment_status' | 'status'
  >[];

  return buildCashFlowWeeks(rows).map(({ label, unpaid, scheduled }) => ({ label, unpaid, scheduled }));
}
