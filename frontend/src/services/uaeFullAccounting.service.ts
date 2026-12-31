/**
 * UAE Full Accounting Service
 * Wraps all /api/uae/full/* endpoints.
 */

import { backendOrigin } from '../utils/backendOrigin';
import { getActiveWorkspaceId, getStoredAccessToken, workspaceHeaders } from '../utils/workspaceHeaders';

function resolveBase(): string {
  const origin = backendOrigin();
  if (origin) return `${origin}/api/uae/full`;
  // Dev: Vite proxies /api → localhost:8000 (same-origin, avoids connection-reset/CORS issues)
  return '/api/uae/full';
}

const BASE = resolveBase();

function companyParams(extra: Record<string, string> = {}): Record<string, string> {
  const cid = localStorage.getItem('active_company_id');
  return cid ? { ...extra, company_id: cid } : extra;
}

function hdrs(extra: Record<string, string> = {}): Record<string, string> {
  return workspaceHeaders(getStoredAccessToken(), extra);
}

async function get<T>(path: string, params?: Record<string, string>): Promise<T> {
  let url = `${BASE}${path}`;
  const merged = companyParams(params ?? {});
  const q = new URLSearchParams(merged).toString();
  if (q) url += '?' + q;
  let res: Response;
  try {
    res = await fetch(url, { headers: hdrs(), credentials: 'include' });
  } catch {
    throw new Error('Cannot reach API — ensure backend is running on port 8000 (uvicorn app.main:app --reload --port 8000)');
  }
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

async function post<T>(path: string, body?: unknown, params?: Record<string, string>): Promise<T> {
  let url = `${BASE}${path}`;
  const q = new URLSearchParams(companyParams(params ?? {})).toString();
  if (q) url += (path.includes('?') ? '&' : '?') + q;
  let res: Response;
  try {
    res = await fetch(url, {
      method: 'POST', headers: hdrs(),
      body: body !== undefined ? JSON.stringify(body) : undefined,
      credentials: 'include',
    });
  } catch {
    throw new Error('Cannot reach API — ensure backend is running on port 8000 (uvicorn app.main:app --reload --port 8000)');
  }
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

async function del<T>(path: string): Promise<T> {
  let url = `${BASE}${path}`;
  const q = new URLSearchParams(companyParams()).toString();
  if (q) url += (path.includes('?') ? '&' : '?') + q;
  let res: Response;
  try {
    res = await fetch(url, { method: 'DELETE', headers: hdrs(), credentials: 'include' });
  } catch {
    throw new Error('Cannot reach API — ensure backend is running on port 8000');
  }
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

async function patch<T>(path: string, body?: unknown): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    method: 'PATCH', headers: hdrs(),
    body: body !== undefined ? JSON.stringify(body) : undefined,
    credentials: 'include',
  });
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

// ── Types ─────────────────────────────────────────────────────────────────

export interface UAEAccount {
  id: string; account_code: string; account_name: string;
  account_type: string; sub_type?: string; parent_code?: string;
  currency: string; is_vat: boolean; vat_rate: number;
  is_ct: boolean; is_active: boolean;
}

export interface JournalEntry {
  id: string; entry_date: string; period: string; description: string;
  reference?: string; source: string; status: string;
  total_debit: number; lines?: JournalLine[];
}

export interface JournalLine {
  id: string; account_code: string; account_name?: string; description: string;
  debit: number; credit: number;
}

export interface Customer {
  id: string; name: string; trn?: string; email?: string;
  credit_limit: number; payment_terms: number;
}

export interface SalesInvoice {
  id: string; invoice_number: string; customer_id: string;
  invoice_date: string; due_date: string;
  subtotal: number; vat_amount: number; total_amount: number;
  amount_due: number; status: string;
}

export interface BankAccount {
  id: string; bank_name: string; account_number: string; account_name: string;
  currency: string; gl_account_code: string; current_balance: number;
}

export interface BankStatement {
  id: string; bank_account_id: string; statement_date: string;
  opening_balance: number; closing_balance: number; status: string;
}

export interface FixedAsset {
  id: string; asset_code: string; asset_name: string; asset_category: string;
  acquisition_date: string; cost: number;
  accumulated_depreciation: number; net_book_value: number;
  ct_accumulated_dep: number; ct_net_book_value: number; status: string;
}

export interface Accrual {
  id: string; period: string; description: string; amount: number;
  account_code: string; accrual_type: string; is_mandatory: boolean;
  status: string; ai_confidence?: number; ai_reasoning?: string;
}

export interface PeriodClose {
  id: string; period: string; status: string; is_locked: boolean;
  checklist: Record<string, boolean>; closed_at?: string;
}

export interface FxRevalueResult {
  message: string;
  period: string;
  posted: boolean;
  accounts_processed: number;
  total_adjustment_aed: number;
  journal_entry_id?: string | null;
  journal_entry_number?: string | null;
  details: Array<{
    account_code: string;
    account_name: string;
    currency: string;
    foreign_balance: number;
    original_rate: number;
    current_rate: number;
    original_aed: number;
    revalued_aed: number;
    adjustment_aed: number;
  }>;
}

export interface DashboardKPIs {
  period: string; coa_count: number; je_count: number;
  asset_count: number; invoice_count: number; accrual_count: number;
  ar_outstanding: number; revenue: number; expenses: number;
  net_profit: number; total_assets: number;
}

export interface SetupContext {
  company: {
    id: string; company_name: string; base_currency: string;
    reporting_standard: string; financial_year_start: number;
    opening_balance_date?: string | null;
  } | null;
  periods: {
    id: string; period_name: string; period_number: number;
    start_date: string; end_date: string; status: string;
  }[];
  coa_count: number;
  has_opening_balance: boolean;
  setup_complete: boolean;
  default_period: string;
}

// ── Chart of Accounts ─────────────────────────────────────────────────────

export const seedCoA = () => post<{ seeded: number }>('/coa/seed');
export const listAccounts = () => get<{ accounts: UAEAccount[]; count: number }>('/coa');
export const createAccount = (body: Omit<UAEAccount, 'id'>) =>
  post<{ id: string; account_code: string }>('/coa', body);
export const getBalances = (period: string) =>
  get<{ period: string; balances: Record<string, number> }>('/coa/balances', { period });

// ── Journal Entries ───────────────────────────────────────────────────────

export const listJournals = (params?: { period?: string; source?: string; status?: string }) =>
  get<{ entries: JournalEntry[]; count: number }>(
    '/journals', params as Record<string, string> | undefined
  );
export const createJE = (body: {
  entry_date: string; description: string; reference?: string;
  source?: string; auto_post?: boolean;
  lines: { account_code: string; account_name?: string; description?: string; debit: number; credit: number }[];
}) => post<{ id: string; status: string }>('/journals', {
  company_id: localStorage.getItem('active_company_id') || undefined,
  ...body,
});

export interface JournalImportResult {
  imported: number;
  skipped: number;
  errors: string[];
  total_parsed: number;
  message: string;
  workspace_id?: string;
  company_id?: string | null;
}

export async function importJournalsCSV(file: File): Promise<JournalImportResult> {
  const cid = localStorage.getItem('active_company_id');
  const form = new FormData();
  form.append('file', file);
  let url = `${BASE}/journals/import`;
  if (cid) url += `?company_id=${encodeURIComponent(cid)}`;
  const { 'Content-Type': _ct, ...uploadHeaders } = hdrs();
  const res = await fetch(url, {
    method: 'POST',
    headers: uploadHeaders,
    body: form,
    credentials: 'include',
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(text || `Import failed (${res.status})`);
  }
  return res.json();
}
export const postJE = (jeId: string) =>
  post<{ id: string; status: string; requires_approval?: boolean; warnings?: string[] }>(
    `/journals/${jeId}/post`
  );
export const approveJE = (jeId: string) =>
  post<{ id: string; status: string }>(`/journals/${jeId}/approve`);
export const deleteJE = (jeId: string) =>
  del<{ id: string; deleted: boolean }>(`/journals/${jeId}`);
export const reverseJE = (jeId: string, reversalDate: string) =>
  post<{ id: string; status: string }>(`/journals/${jeId}/reverse?reversal_date=${reversalDate}`);
export const getJE = (jeId: string) => get<JournalEntry>(`/journals/${jeId}`);
export const getTrialBalance = (period: string) =>
  get<{ period: string; lines: unknown[]; totals: Record<string, number> }>(
    '/trial-balance', { period }
  );

// ── Customers & AR ────────────────────────────────────────────────────────

export const listCustomers = () => get<{ customers: Customer[]; count: number }>('/customers');
export const createCustomer = (body: Omit<Customer, 'id'>) =>
  post<{ id: string }>('/customers', body);
export const listInvoices = (params?: { status?: string; customer_id?: string }) =>
  get<{ invoices: SalesInvoice[]; count: number }>(
    '/invoices', params as Record<string, string> | undefined
  );
export const createInvoice = (body: {
  customer_id: string; invoice_date: string; due_date: string;
  invoice_number?: string; reference?: string;
  lines: { description: string; quantity: number; unit_price: number; vat_rate?: number }[];
}) => post<{ id: string; invoice_number: string; total_amount: number }>('/invoices', body);
export const postInvoice = (invId: string) =>
  post<{ id: string; status: string; je_id: string }>(`/invoices/${invId}/post`);

// ── Vendors & AP (purchase invoices) ──────────────────────────────────────

export interface Vendor {
  id: string; name: string; trn?: string; email?: string; emirate?: string;
}

export interface PurchaseInvoice {
  id: string; invoice_number: string; vendor_id: string;
  invoice_date: string; total_amount: number; outstanding: number; status: string;
}

export const listVendors = () => get<{ vendors: Vendor[]; count: number }>('/vendors');
export const createVendor = (body: {
  name: string; trn?: string; email?: string; phone?: string;
  address?: string; emirate?: string; payment_terms?: number;
}) => post<{ id: string }>('/vendors', body);

export const listPurchaseInvoices = () =>
  get<{ invoices: PurchaseInvoice[]; count: number }>('/purchase-invoices');
export const createPurchaseInvoice = (body: {
  invoice_number: string; vendor_id: string; invoice_date: string; due_date: string;
  subtotal: number; vat_amount: number; total_amount: number;
  description?: string; vat_treatment?: string;
}) => post<{ id: string; invoice_number: string; workspace_id: string }>('/purchase-invoices', body);
export const postPurchaseInvoice = (invId: string) =>
  post<{ id: string; status: string; je_id: string }>(`/purchase-invoices/${invId}/post`);

/**
 * Canonical AR approve-and-post — routes through /api/uae/ar/approve-and-post
 * (same path as AR Suite) rather than the legacy /full/invoices/{id}/post alias.
 */
export async function approveAndPostSalesInvoice(invoiceId: string): Promise<{
  success: boolean;
  invoice_id?: string;
  invoice_number?: string;
  journal_entry_id?: string;
  gulftax_transaction_id?: string;
  status?: string;
  message?: string;
}> {
  const origin = backendOrigin();
  const base = origin ? `${origin}/api/uae/ar` : '/api/uae/ar';
  const res = await fetch(`${base}/approve-and-post`, {
    method: 'POST',
    headers: hdrs(),
    credentials: 'include',
    body: JSON.stringify({
      invoice_id: invoiceId,
      company_id: localStorage.getItem('active_company_id'),
      workspace_id: getActiveWorkspaceId(),
    }),
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const err = await res.json();
      detail =
        typeof err.detail === 'string'
          ? err.detail
          : err.detail?.message || err.detail?.error || JSON.stringify(err.detail ?? err);
    } catch {
      detail = await res.text();
    }
    throw new Error(detail);
  }
  return res.json();
}
export const getARaging = (asOf?: string) =>
  get<{ as_of: string; buckets: Record<string, number>; invoices: unknown[] }>(
    '/ar-aging', asOf ? { as_of: asOf } : undefined
  );

// ── Credit Notes (AR Suite — /api/uae/ar) ─────────────────────────────────

export interface CreditNote {
  id: string; credit_note_number: string; parent_invoice_id: string;
  invoice_number: string | null; customer_id: string; customer_name: string;
  amount: number; reason: string | null; status: string;
  issued_date: string | null; created_at: string | null;
}

function arBase(): string {
  const origin = backendOrigin();
  return origin ? `${origin}/api/uae/ar` : '/api/uae/ar';
}

async function arPost<T>(path: string, body: Record<string, unknown>): Promise<T> {
  const res = await fetch(`${arBase()}${path}`, {
    method: 'POST', headers: hdrs(), credentials: 'include',
    body: JSON.stringify({ workspace_id: getActiveWorkspaceId(), ...body }),
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const err = await res.json();
      detail = typeof err.detail === 'string' ? err.detail
        : err.detail?.message || err.detail?.error || JSON.stringify(err.detail ?? err);
    } catch { detail = await res.text(); }
    throw new Error(detail);
  }
  return res.json();
}

export async function listCreditNotes(params?: { parent_invoice_id?: string }): Promise<{ credit_notes: CreditNote[]; count: number }> {
  const q = new URLSearchParams({ workspace_id: getActiveWorkspaceId() ?? '', ...(params ?? {}) }).toString();
  const res = await fetch(`${arBase()}/credit-notes?${q}`, { headers: hdrs(), credentials: 'include' });
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export const issueCreditNote = (invoiceId: string, body: { amount: number; reason?: string; issued_date?: string }) =>
  arPost<{ ok: boolean; credit_note: CreditNote; outstanding_after: number; invoice_status: string; je_id: string }>(
    `/${invoiceId}/credit-note`, body
  );

export const voidCreditNote = (creditNoteId: string) =>
  arPost<{ ok: boolean }>(`/credit-notes/${creditNoteId}/void`, {});

// ── Cash Application — customer receipts (AR Suite — /api/uae/ar) ────────

export const postReceipt = (body: {
  customer_id: string; amount: number; payment_date: string;
  bank_account_code?: string; reference?: string;
}) => arPost<{ ok: boolean; receipt_je_id: string; unallocated_amount: number }>('/receipts', {
  company_id: '', ...body,
});

export const applyCash = (body: {
  receipt_je_id: string; allocation_date: string;
  allocations: { invoice_id: string; amount: number; notes?: string }[];
}) => arPost<{ ok: boolean; results: unknown[] }>('/apply-cash', { company_id: '', ...body });

export async function receiveCustomerPayment(body: {
  customer_id: string; invoice_id: string; amount: number; payment_date: string;
  bank_account_code?: string; reference?: string;
}) {
  const receipt = await postReceipt({
    customer_id: body.customer_id, amount: body.amount, payment_date: body.payment_date,
    bank_account_code: body.bank_account_code, reference: body.reference,
  });
  return applyCash({
    receipt_je_id: receipt.receipt_je_id, allocation_date: body.payment_date,
    allocations: [{ invoice_id: body.invoice_id, amount: body.amount }],
  });
}

// ── Bank Reconciliation ───────────────────────────────────────────────────

export const listBankAccounts = () => get<{ accounts: BankAccount[] }>('/bank-accounts');
export const createBankAccount = (body: Omit<BankAccount, 'id' | 'current_balance'>) =>
  post<{ id: string }>('/bank-accounts', body);
export const listStatements = (bankAccountId?: string) =>
  get<{ statements: BankStatement[] }>(
    '/bank-statements', bankAccountId ? { bank_account_id: bankAccountId } : undefined
  );
export const reconcileStatement = (statementId: string) =>
  post<{ total: number; exact: number; fuzzy: number; ai: number; unmatched: number }>(
    `/bank-statements/${statementId}/reconcile`
  );
export const getReconSummary = (statementId: string) =>
  get<{
    statement_id: string; status: string; total_lines: number;
    matched: number; unmatched: number; match_rate: number; unmatched_lines: unknown[];
  }>(`/bank-statements/${statementId}/summary`);

// ── Fixed Assets ──────────────────────────────────────────────────────────

export const listAssets = (status?: string) =>
  get<{ assets: FixedAsset[]; count: number }>(
    '/fixed-assets', status ? { status } : undefined
  );
export const createAsset = (body: {
  asset_name: string; asset_code?: string; asset_category: string;
  acquisition_date: string; cost: number; residual_value?: number;
  useful_life_years?: number; depreciation_method?: string;
}) => post<{ id: string; asset_code: string }>('/fixed-assets', body);
export const runDepreciation = (period: string) =>
  post<{ period: string; assets_processed: number; total_ifrs_depreciation: number; total_ct_depreciation: number }>(
    `/fixed-assets/run-depreciation?period=${period}`
  );
export const getDepreciationSchedule = (assetId: string) =>
  get<{ asset_id: string; asset_name: string; schedule: unknown[] }>(
    `/fixed-assets/${assetId}/schedule`
  );

// ── Accruals ──────────────────────────────────────────────────────────────

export const listAccruals = (period?: string) =>
  get<{ accruals: Accrual[]; count: number }>(
    '/accruals', period ? { period } : undefined
  );
export const suggestAccruals = (period: string) =>
  post<{ period: string; suggestions: unknown[]; count: number }>(
    `/accruals/suggest?period=${period}`
  );
export const createAccrual = (body: Omit<Accrual, 'id' | 'status' | 'ai_confidence'>) =>
  post<{ id: string }>('/accruals', body);
export const postAccrualRoute = (accrualId: string) =>
  post<{ id: string; je_id: string; status: string }>(`/accruals/${accrualId}/post`);

// ── Period-End Close ──────────────────────────────────────────────────────

export const listCloseRuns = () => get<{ runs: PeriodClose[] }>('/period-close');
export const startClose = (period: string) =>
  post<{ id: string; period: string; status: string; checklist: Record<string, boolean> }>(
    `/period-close/start?period=${period}`
  );
export const updateChecklist = (runId: string, item: string, done: boolean) =>
  patch<{ id: string; checklist: Record<string, boolean>; status: string }>(
    `/period-close/${runId}/check?item=${item}&done=${done}`
  );
export const lockPeriod = (runId: string) =>
  post<{ id: string; period: string; status: string; is_locked: boolean }>(
    `/period-close/${runId}/lock`
  );

export async function runFxRevaluation(body: {
  workspace_id: string;
  company_id?: string;
  period: string;
  revaluation_date: string;
  exchange_rates: Record<string, number | { current_rate: number; original_rate?: number }>;
}): Promise<FxRevalueResult> {
  const origin = backendOrigin();
  const url = origin ? `${origin}/api/uae/fx/revalue` : '/api/uae/fx/revalue';
  const res = await fetch(url, {
    method: 'POST',
    headers: hdrs(),
    body: JSON.stringify(body),
    credentials: 'include',
  });
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

// ── Management Accounts ───────────────────────────────────────────────────

export const generateManagementAccounts = (period: string) =>
  post<{
    period: string;
    pnl: Record<string, number>;
    balance_sheet: Record<string, number>;
    narrative: Record<string, string>;
    generated_at: string;
  }>(`/management-accounts?period=${period}`);

// ── Dashboard ─────────────────────────────────────────────────────────────

export const getDashboard = (period: string) =>
  get<DashboardKPIs>('/dashboard', { period });

export const getSetupContext = () => get<SetupContext>('/setup-context');
