import axios from "axios";
import { getIfrsTenantId } from "./ifrsTenant";
import { workspaceHeaders } from "../utils/workspaceHeaders";

const API_BASE = (import.meta.env.VITE_API_URL && String(import.meta.env.VITE_API_URL).trim()) || "http://localhost:8000";
const ERP_BASE = `${API_BASE.replace(/\/$/, "")}/api/erp`;

/** Imported trial balances land in the IFRS tenant, so send the same tenant the IFRS pages use. */
const headers = () => {
  const { "Content-Type": _ct, ...h } = workspaceHeaders(null);
  const tid = getIfrsTenantId();
  if (tid !== "default") h["X-Tenant-ID"] = tid;
  return h;
};

export type ErpConnectionRow = {
  id: number;
  connection_name: string;
  erp_type: string;
  tally_host: string;
  tally_port: number;
  tally_company_name: string;
  status: string;
  default_currency: string;
  last_sync_at: string | null;
  auto_sync: boolean;
  sync_interval_minutes: number | null;
  next_sync_at: string | null;
  sync_in_progress: boolean;
  sync_retry_count: number;
  last_sync_status: string | null;
  last_error: string | null;
};

export type RevisionDiff = {
  revises_trial_balance_id: number;
  new_accounts: string[];
  removed_accounts: string[];
  changed_accounts: string[];
  mappings_carried_forward: string[];
} | null;

export const erpService = {
  async testTallyConnection(host: string, port: number) {
    const { data } = await axios.post(
      `${ERP_BASE}/tally/test-connection`,
      { host, port },
      { headers: { ...headers(), "Content-Type": "application/json" } }
    );
    return data as {
      connected: boolean;
      companies?: string[];
      tally_version?: string;
      error?: string;
    };
  },

  async saveTallyConnection(payload: {
    connection_name: string;
    tally_host?: string;
    tally_port?: number;
    tally_company_name: string;
    default_currency?: string;
    fiscal_year_start?: string;
  }) {
    const { data } = await axios.post(`${ERP_BASE}/tally/connect`, payload, {
      headers: { ...headers(), "Content-Type": "application/json" },
    });
    return data as { id: number; status: string; companies?: string[]; tally_version?: string };
  },

  async getConnections() {
    const { data } = await axios.get(`${ERP_BASE}/connections`, { headers: headers() });
    return data as { connections: ErpConnectionRow[] };
  },

  async deleteConnection(id: number) {
    await axios.delete(`${ERP_BASE}/connections/${id}`, { headers: headers() });
  },

  async importFromTally(connectionId: number, periodFrom: string, periodTo: string, years?: number[]) {
    const { data } = await axios.post(
      `${ERP_BASE}/tally/import-tb`,
      { connection_id: connectionId, period_from: periodFrom, period_to: periodTo, years: years || [] },
      { headers: { ...headers(), "Content-Type": "application/json" } }
    );
    return data as {
      trial_balance_id: number;
      lines_count: number;
      auto_mapped: number;
      needs_ai_count: number;
      ai_mappings_created: number;
      sync_log_id: number;
      status: string;
      revision_diff: RevisionDiff;
    };
  },

  async importMultiYear(connectionId: number, companyName: string, years: number[]) {
    const { data } = await axios.post(
      `${ERP_BASE}/tally/import-multi-year`,
      { connection_id: connectionId, company_name: companyName, years },
      { headers: { ...headers(), "Content-Type": "application/json" } }
    );
    return data;
  },

  async quickImport(payload: {
    host: string;
    port: number;
    company_name: string;
    period_from: string;
    period_to: string;
    currency: string;
  }) {
    const { data } = await axios.post(`${ERP_BASE}/tally/quick-import`, payload, {
      headers: { ...headers(), "Content-Type": "application/json" },
    });
    return data as {
      trial_balance_id: number;
      lines_count: number;
      auto_mapped: number;
      needs_ai_count: number;
      ai_mappings_created: number;
      status: string;
    };
  },

  async getSyncLogs(limit = 50) {
    const { data } = await axios.get(`${ERP_BASE}/tally/sync-logs`, {
      headers: headers(),
      params: { limit },
    });
    return data as { logs: Record<string, unknown>[] };
  },

  async saveZohoConnection(payload: {
    connection_name: string;
    zoho_organization_id: string;
    zoho_refresh_token: string;
    default_currency?: string;
    fiscal_year_start?: string;
  }) {
    const { data } = await axios.post(`${ERP_BASE}/zoho/connect`, payload, {
      headers: { ...headers(), "Content-Type": "application/json" },
    });
    return data as { id: number; status: string };
  },

  async importFromZoho(connectionId: number, periodFrom: string, periodTo: string) {
    const { data } = await axios.post(
      `${ERP_BASE}/zoho/import-tb`,
      { connection_id: connectionId, period_from: periodFrom, period_to: periodTo },
      { headers: { ...headers(), "Content-Type": "application/json" } }
    );
    return data as {
      trial_balance_id: number;
      lines_count: number;
      auto_mapped: number;
      needs_ai_count: number;
      ai_mappings_created: number;
      sync_log_id: number;
      status: string;
      revision_diff: RevisionDiff;
    };
  },

  /** Phase 4 Step 2 — per-connection recurring-sync enablement and interval.
   * auto_sync defaults to false on every connection; this is its only toggle. */
  async configureSchedule(connectionId: number, autoSync: boolean, syncIntervalMinutes: number) {
    const { data } = await axios.patch(
      `${ERP_BASE}/connections/${connectionId}/schedule`,
      { auto_sync: autoSync, sync_interval_minutes: syncIntervalMinutes },
      { headers: { ...headers(), "Content-Type": "application/json" } }
    );
    return data as { id: number; auto_sync: boolean; sync_interval_minutes: number; next_sync_at: string | null };
  },

  async syncNow(connectionId: number) {
    const { data } = await axios.post(
      `${ERP_BASE}/connections/${connectionId}/sync-now`,
      {},
      { headers: headers() }
    );
    return data as { connection_id: number; status: string; revision_diff?: RevisionDiff; error?: string };
  },
};
