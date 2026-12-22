/** PPKG NAV API client. Every call names the workspace explicitly. */

import { joinApiUrl } from '../../utils/backendOrigin';
import { getStoredAccessToken } from '../../utils/authToken';

export type Role = 'EMPLOYEE' | 'MANAGER' | 'PARTNER';
export type TaskStatus =
  | 'NOT_STARTED' | 'IN_PROGRESS' | 'SUBMITTED' | 'UNDER_REVIEW' | 'APPROVED' | 'REJECTED' | 'COMPLETED';
export type Category = 'CURRENT_TRIAL_BALANCE' | 'DPR_HOLDINGS' | 'PRE_FEE_NAV' | 'PREVIOUS_POST_FEE_NAV';

export const INPUTS: { category: Category; label: string }[] = [
  { category: 'CURRENT_TRIAL_BALANCE', label: 'Current trial balance' },
  { category: 'DPR_HOLDINGS', label: 'DPR holdings' },
  { category: 'PRE_FEE_NAV', label: 'Pre-fee NAV' },
];

export interface Me { user_id: string; role: Role | null; is_owner: boolean }
export interface Member { user_id: string; role: Role; name: string; email: string }
export interface Person { user_id: string; name: string; email: string }
export interface Fund { id: string; name: string; code: string; base_currency: string }
export interface Period { id: string; fund_id: string; period_start_date: string; period_end_date: string }
export interface Task { id: string; fund_id: string; nav_period_id: string; title: string; status: TaskStatus }
export interface Version {
  id: string; version_number: number; original_filename: string; file_size_bytes: number | null;
  uploaded_by_user_id: string; created_at: string;
}
export interface NavDocument { id: string; nav_task_id: string; category: string; versions: Version[] }
export interface Stage { id: string; stage: string; status: string; detail: Record<string, unknown> | null }
export interface Mapped {
  id: string; field_label: string; status: string; raw_value: string | null;
  sheet_name: string | null; cell_reference: string | null;
}
export interface NavException {
  id: string; nav_task_id: string; severity: 'ERROR' | 'WARNING' | 'INFO'; status: 'OPEN' | 'RESOLVED';
  description: string; sheet_name: string | null; cell_reference: string | null; resolution_comment: string | null;
}
export interface Review {
  id: string; nav_task_id: string; reviewer_user_id: string; outcome: 'PENDING' | 'APPROVED' | 'REJECTED';
  notes: string | null; created_at: string;
}
export interface Approval { id: string; nav_review_id: string; approver_user_id: string; created_at: string }
export interface Output {
  id: string; nav_task_id: string; filename: string; status: string; pending_field_count: number;
  is_current: boolean; created_at: string;
}
export interface AuditEntry { id: string; user_id: string | null; action: string; entity_type: string; created_at: string }
export interface Overview {
  total_income: number | null; total_unrealised_gain: number | null; total_expenses: number | null;
  total_investments: number | null; total_liabilities: number | null; realised_gain_loss: number | null;
  performance_fee_tb_sourced: number | null; performance_fee_prefee_nav_sourced: number | null;
  performance_fee_mismatch: boolean; open_exception_count: number; warnings: string[];
  portfolio_allocation: { section: string; total_cost: number | null; market_value: number | null; unrealised_gain: number | null }[];
  pre_fee_nav_columns: { field_key: string; label: string; total: number | null; row_count: number }[];
}

export interface TbMappingMaster {
  version: number;
  accounts: {
    account: string; name: string; type: string; side: string; field_key: string | null; signature: string;
    nav_line: string; tax_treatment: string; investor_allocation: string; source: string;
    approval_status: 'PENDING' | 'APPROVED' | 'REJECTED';
    decided_by: string | null; decided_at: string | null; note: string | null;
  }[];
}

export interface PreFeeSelection {
  filename: string | null;
  lines: {
    investor_code: string; series_code: string; isin: string; date: string; row: number; status: string;
    aum: number | null; gav_per_unit: number | null; nav: number | null;
  }[];
}

export interface RollForward {
  status: 'NOT_READY' | 'BLOCKED' | 'MATCHED' | 'REVIEW';
  problems: string[];
  steps?: { label: string; amount: number }[];
  calculated?: number; registrar?: number; difference?: number; opening_tax_provision?: number;
}

export interface TbComparison {
  previous: string | null; current: string | null;
  rows: {
    account: string; name: string; status: string; current_row: number | null;
    amounts: Record<'opening' | 'debit' | 'credit' | 'closing', { previous: string; current: string }>;
  }[];
}

export const latestVersion = (d?: NavDocument): Version | undefined =>
  d?.versions.reduce<Version | undefined>((a, b) => (!a || b.version_number > a.version_number ? b : a), undefined);

export function ppkgApi(workspaceId: string, token: string | null) {
  async function raw(path: string, init: RequestInit = {}): Promise<Response> {
    const headers = new Headers(init.headers);
    headers.set('X-Workspace-ID', workspaceId);
    const bearer = token ?? getStoredAccessToken();
    if (bearer) headers.set('Authorization', `Bearer ${bearer}`);
    const res = await fetch(joinApiUrl(`/api/ppkg${path}`), { ...init, headers });
    if (!res.ok) {
      const body = await res.json().catch(() => null);
      const detail = body?.detail;
      throw new Error(typeof detail === 'string' ? detail : `Request failed (${res.status})`);
    }
    return res;
  }
  const json = <T,>(path: string, method = 'GET', body?: unknown): Promise<T> =>
    raw(path, {
      method,
      headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    }).then((r) => r.json() as Promise<T>);

  return {
    get: <T,>(path: string) => json<T>(path),
    post: <T,>(path: string, body?: unknown) => json<T>(path, 'POST', body),
    put: <T,>(path: string, body: unknown) => json<T>(path, 'PUT', body),
    patch: <T,>(path: string, body: unknown) => json<T>(path, 'PATCH', body),
    upload(taskId: string, category: Category, file: File) {
      const form = new FormData();
      form.append('nav_task_id', taskId);
      form.append('category', category);
      form.append('file', file);
      return raw('/documents/upload', { method: 'POST', body: form }).then((r) => r.json());
    },
    async download(path: string, filename: string) {
      const url = URL.createObjectURL(await (await raw(path)).blob());
      const a = document.createElement('a');
      a.href = url;
      a.download = filename;
      a.click();
      URL.revokeObjectURL(url);
    },
  };
}

export type PpkgApi = ReturnType<typeof ppkgApi>;
