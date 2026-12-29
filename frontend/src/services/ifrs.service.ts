import axios from "axios";
import { getIfrsTenantId } from "./ifrsTenant";
import { workspaceHeaders } from "../utils/workspaceHeaders";

const API_BASE = (import.meta.env.VITE_API_URL && String(import.meta.env.VITE_API_URL).trim()) || "http://localhost:8000";
const BASE_URL = `${API_BASE.replace(/\/$/, "")}/api/ifrs`;
const BOARD_PACK_BASE = `${API_BASE.replace(/\/$/, "")}/api/board-pack`;

const headers = (tenantId?: string) => {
  const tid = (tenantId && tenantId.trim()) || getIfrsTenantId();
  // axios picks the Content-Type itself (JSON or multipart boundary); a forced JSON one breaks FormData uploads.
  const { "Content-Type": _ct, ...h } = workspaceHeaders(null);
  if (tid !== "default") h["X-Tenant-ID"] = tid;
  try {
    const cid = localStorage.getItem("active_company_id");
    if (cid) h["X-Company-Id"] = cid;
  } catch {
    /* ignore */
  }
  return h;
};

export type IfrsModulePreview = {
  trial_balance_id: number;
  ifrs16: { count: number; label: string; skip_recommended: boolean; skip_reason?: string | null };
  ifrs15: { count: number; label: string; skip_recommended: boolean; skip_reason?: string | null };
  ifrs9: { count: number; label: string; skip_recommended: boolean; skip_reason?: string | null };
  already_injected_count: number;
};

export type IfrsModuleAdjustmentSummary = {
  applied_count: number;
  message: string;
  adjustments?: { gl_code: string; module: string; net_amount: number; ifrs_line_item?: string }[];
  skipped?: string[];
};

export type BalanceCheck = {
  balanced: boolean;
  difference: number;
  total_assets: number;
  total_liabilities: number;
  total_equity: number;
  gap_section?: string | null;
};

export type RecalculationStatusEntry = {
  status: "up_to_date" | "stale" | "not_generated";
  version: number | null;
  is_locked: boolean;
  generated_at: string | null;
  is_stale: boolean;
  source_changed_reason?: string | null;
};

export type CashFlowRecon = {
  closing_cash: number;
  balance_sheet_cash: number;
  difference: number;
  ties: boolean;
  opening_cash?: number;
  net_movement?: number;
  has_prior_period?: boolean;
  note?: string | null;
  limitations?: string[];
};

export type AdjustmentCategory =
  | "accrual"
  | "prepayment"
  | "provision"
  | "depreciation"
  | "amortisation"
  | "reclassification"
  | "error_correction"
  | "tax"
  | "fx"
  | "other";

export type AdjustmentStatus = "draft" | "submitted" | "approved" | "rejected" | "reversed";

export type AdjustmentJournalLine = {
  gl_code: string;
  debit_amount: number;
  credit_amount: number;
  ifrs_line_item: string | null;
};

export type AdjustmentJournalLineInput = {
  gl_code: string;
  debit_amount?: number;
  credit_amount?: number;
  gl_description?: string | null;
  ifrs_statement?: string | null;
  ifrs_line_item?: string | null;
  ifrs_section?: string | null;
};

export type AdjustmentJournal = {
  id: number;
  trial_balance_id: number;
  reference: string;
  category: AdjustmentCategory;
  description: string;
  status: AdjustmentStatus;
  prepared_by: string;
  submitted_by: string | null;
  approved_by: string | null;
  rejected_by: string | null;
  rejection_reason: string | null;
  reversed_by: string | null;
  is_reversed: boolean;
  reversal_of_id: number | null;
  lines: AdjustmentJournalLine[];
};

export type AdjustedTrialBalanceRow = {
  account_code: string;
  account_description: string | null;
  ifrs_line_item: string | null;
  original_debit: number;
  original_credit: number;
  adjustment_debit: number;
  adjustment_credit: number;
  adjusted_debit: number;
  adjusted_credit: number;
};

export type AdjustedTrialBalanceTotals = {
  original_debit: number;
  original_credit: number;
  adjustment_debit: number;
  adjustment_credit: number;
  adjusted_debit: number;
  adjusted_credit: number;
};

export type AdjustedTrialBalance = {
  rows: AdjustedTrialBalanceRow[];
  totals: AdjustedTrialBalanceTotals;
};

export type AdjustedTbJournalLine = {
  journal_id: number;
  reference: string;
  category: string;
  description: string;
  status: string;
  is_reversed: boolean;
  reversal_of_id: number | null;
  approved_by: string | null;
  approved_at: string | null;
  debit_amount: number;
  credit_amount: number;
};

export type SoceCheck = {
  closing_equity: number;
  balance_sheet_equity: number;
  difference: number;
  ties: boolean;
  has_prior_period?: boolean;
  opening_note?: string | null;
};

export type HarnessTier = "blocked" | "needs_review" | "auto_confirmed" | "confirmed" | "auto_fixed";

export type HarnessSummary = {
  harness_score: number;
  ready_to_generate: boolean;
  auto_confirmed: number;
  needs_review: number;
  blocked: number;
  auto_fixed: number;
};

export type IFRSMapping = {
  id: number;
  trial_balance_line_id: number;
  gl_code: string;
  gl_description: string;
  debit_amount?: number;
  credit_amount?: number;
  net_amount?: number;
  ifrs_statement:
    | "financial_position"
    | "profit_loss"
    | "cash_flows"
    | "equity"
    | "other_comprehensive_income";
  ifrs_line_item: string;
  ifrs_section: string;
  ifrs_sub_section?: string | null;
  mapping_source: "ai_suggested" | "user_confirmed" | "user_overridden" | "tally_suggested" | "template_suggested";
  ai_confidence_score: number;
  ai_reasoning?: string | null;
  is_confirmed: boolean;
  needs_review?: boolean;
  validator_checked?: boolean;
  validator_passed?: boolean;
  validator_issues?: { rule_id?: string; severity?: string }[] | null;
  validator_score?: number | null;
  is_contra?: boolean;
  locked?: boolean;
  harness_tier?: HarnessTier;
};

export type IFRSLineItemMasterRow = {
  name: string;
  statement: string;
  section: string;
  is_calculated: boolean;
  standard?: string | null;
};

export type StatementLineItem = {
  id: number;
  statement_id: number;
  ifrs_section: string;
  ifrs_sub_section?: string | null;
  ifrs_line_item: string;
  amount: number;
  is_calculated: boolean;
  is_subtotal: boolean;
  is_total: boolean;
  is_manual_override: boolean;
  display_order: number;
  indent_level: number;
};

export type GeneratedStatementPayload = {
  statement_id: number;
  statement_type:
    | "financial_position"
    | "profit_loss"
    | "cash_flows"
    | "equity"
    | "other_comprehensive_income";
  status: string;
  currency: string;
  period_start?: string | null;
  period_end?: string | null;
  generated_at?: string | null;
  line_items: StatementLineItem[];
  version?: number;
  is_locked?: boolean;
  reviewed_by?: string | null;
  reviewed_at?: string | null;
  approved_by?: string | null;
  approved_at?: string | null;
};

export type StatementVersionInfo = {
  id: number;
  trial_balance_id: number;
  statement_type: string;
  currency: string;
  status: string;
  version: number;
  is_locked: boolean;
  approved_by: string | null;
  approved_at: string | null;
  superseded_at: string | null;
  source_fingerprint: string | null;
  reviewed_by: string | null;
  reviewed_at: string | null;
  period_start: string | null;
  period_end: string | null;
  generated_at: string | null;
};

export const ifrsService = {
  async uploadTrialBalance(
    file: File,
    companyName = "Uploaded Entity",
    opts?: { linkAsPriorFor?: number; autoMap?: boolean }
  ) {
    const form = new FormData();
    form.append("file", file);
    form.append("company_name", companyName);
    form.append("auto_map", opts?.autoMap === false || opts?.linkAsPriorFor ? "false" : "true");
    if (opts?.linkAsPriorFor) {
      form.append("link_as_prior_for", String(opts.linkAsPriorFor));
    }
    // Do not set Content-Type: axios sets multipart boundary automatically; a bare
    // "multipart/form-data" breaks parsing and causes 400 / flaky CORS errors.
    const { data } = await axios.post(`${BASE_URL}/trial-balance/upload`, form, {
      headers: headers(),
    });
    return data as {
      trial_balance_id: number;
      lines_count: number;
      status: string;
      message?: string;
      linked_as_prior_for?: number | null;
    };
  },

  async getTrialBalance(tbId: number) {
    const { data } = await axios.get(`${BASE_URL}/trial-balance/${tbId}`, { headers: headers() });
    return data;
  },

  async mapWithAI(tbId: number) {
    const { data } = await axios.post(`${BASE_URL}/trial-balance/${tbId}/map-with-ai`, {}, { headers: headers() });
    return data;
  },

  async getMappings(tbId: number) {
    const { data } = await axios.get(`${BASE_URL}/trial-balance/${tbId}/mappings`, { headers: headers() });
    return data as {
      trial_balance_id: number;
      trial_balance_status: string;
      counts: {
        trial_balance_lines?: number;
        total_mappings: number;
        confirmed: number;
        needs_review: number;
        ai_suggested_pending: number;
      };
      harness?: HarnessSummary;
      mappings: IFRSMapping[];
    };
  },

  async validateMappings(tbId: number) {
    const { data } = await axios.post(`${BASE_URL}/trial-balance/${tbId}/validate-mappings`, {}, { headers: headers() });
    return data as Record<string, unknown>;
  },

  async updateMapping(mappingId: number, payload: Partial<IFRSMapping>) {
    const { data } = await axios.patch(`${BASE_URL}/mapping/${mappingId}`, payload, { headers: headers() });
    return data;
  },

  async bulkConfirm(mappingIds: number[]) {
    const { data } = await axios.post(
      `${BASE_URL}/mapping/bulk-confirm`,
      { mapping_ids: mappingIds },
      { headers: headers() }
    );
    return data as { updated: number };
  },

  async confirmHighConfidence(tbId: number, threshold = 0.85) {
    const { data } = await axios.post(
      `${BASE_URL}/trial-balance/${tbId}/confirm-high-confidence`,
      { threshold },
      { headers: headers() }
    );
    return data as { confirmed: number; skipped_blocked: number; threshold: number; confirmed_ids: number[] };
  },

  async getLineItemMaster() {
    const { data } = await axios.get(`${BASE_URL}/line-item-master`, { headers: headers() });
    return data as { items: IFRSLineItemMasterRow[]; count: number };
  },

  async getTemplates() {
    const { data } = await axios.get(`${BASE_URL}/mapping-templates`, { headers: headers() });
    return data;
  },

  async createTemplate(payload: { template_name: string; industry?: string; trial_balance_id: number; is_default?: boolean }) {
    const { data } = await axios.post(`${BASE_URL}/mapping-templates`, payload, { headers: headers() });
    return data;
  },

  async saveTemplateFromCoa(
    payload: {
      template_name: string;
      industry?: string;
      is_default?: boolean;
      company_name?: string;
      currency?: string;
      entries: Array<{
        gl_code: string;
        gl_description: string;
        ifrs_statement: string;
        ifrs_section: string;
        ifrs_line_item: string;
        ifrs_sub_section?: string | null;
      }>;
    },
    tenantId?: string
  ) {
    const { data } = await axios.post(`${BASE_URL}/mapping-templates/from-coa`, payload, {
      headers: headers(tenantId),
    });
    return data as {
      id: number;
      template_name: string;
      entries_saved: number;
      is_default: boolean;
      tenant_id: string;
    };
  },

  async generateStatements(
    tbId: number,
    flags?: {
      apply_ifrs16?: boolean;
      apply_ifrs15?: boolean;
      apply_ifrs9?: boolean;
      prior_trial_balance_id?: number | null;
    }
  ) {
    const { data } = await axios.post(
      `${BASE_URL}/trial-balance/${tbId}/generate-statements`,
      {
        apply_ifrs16: flags?.apply_ifrs16 ?? true,
        apply_ifrs15: flags?.apply_ifrs15 ?? true,
        apply_ifrs9: flags?.apply_ifrs9 ?? true,
        prior_trial_balance_id: flags?.prior_trial_balance_id ?? undefined,
      },
      { headers: headers() }
    );
    return data as {
      trial_balance_id: number;
      statements: Record<string, { section: string; line_item: string; amount: number; is_subtotal: boolean; is_total: boolean; indent_level: number }[]>;
      generated_at: string;
      ifrs_module_adjustments?: IfrsModuleAdjustmentSummary;
      balance_check?: BalanceCheck;
      cash_flow_reconciliation?: CashFlowRecon;
      soce_check?: SoceCheck;
      prior_trial_balance_id?: number | null;
    };
  },

  async getIfrsModulePreview(tbId: number) {
    const { data } = await axios.get(`${BASE_URL}/trial-balance/${tbId}/ifrs-module-preview`, {
      headers: headers(),
    });
    return data as IfrsModulePreview;
  },

  async getStatements(tbId: number) {
    const { data } = await axios.get(`${BASE_URL}/trial-balance/${tbId}/statements`, { headers: headers() });
    return data as {
      trial_balance_id: number;
      statements: Record<string, GeneratedStatementPayload>;
      balance_check?: BalanceCheck;
      cash_flow_reconciliation?: CashFlowRecon;
      soce_check?: SoceCheck;
      prior_trial_balance_id?: number | null;
      recalculation_status?: Record<string, RecalculationStatusEntry>;
    };
  },

  async getRecalculationStatus(tbId: number) {
    const { data } = await axios.get(
      `${BASE_URL}/trial-balance/${tbId}/recalculation-status`,
      { headers: headers() }
    );
    return data as { trial_balance_id: number; statements: Record<string, RecalculationStatusEntry> };
  },

  async triggerRecalculation(tbId: number) {
    const { data } = await axios.post(
      `${BASE_URL}/trial-balance/${tbId}/recalculate`,
      {},
      { headers: headers() }
    );
    return data as { recalculated: boolean; reason?: string } & Record<string, unknown>;
  },

  // Phase 3 — revised Trial Balance workflow
  async getRevisionDiff(tbId: number) {
    const { data } = await axios.get(`${BASE_URL}/trial-balance/${tbId}/revision-diff`, { headers: headers() });
    return data as {
      revised_trial_balance_id: number;
      revises_trial_balance_id: number;
      new_accounts: string[];
      removed_accounts: string[];
      changed_accounts: { gl_code: string; gl_description: string; predecessor_net_amount: number; revised_net_amount: number }[];
      mappings_carried_forward: string[];
      accounts_needing_mapping_review: string[];
    };
  },

  async getRevisionReadiness(tbId: number) {
    const { data } = await axios.get(`${BASE_URL}/trial-balance/${tbId}/revision-readiness`, { headers: headers() });
    return data as { ready: boolean; blocking_reasons: string[]; is_revision: boolean };
  },

  // Phase 5 — supporting schedules (net movement only; see the note field
  // on each row for why no gross additions/disposals split is shown)
  async getSupportingSchedules(tbId: number) {
    const { data } = await axios.get(`${BASE_URL}/trial-balance/${tbId}/supporting-schedules`, { headers: headers() });
    return data as {
      trial_balance_id: number;
      has_comparative: boolean;
      prior_period_end: string | null;
      schedules: {
        category: string;
        currency: string;
        opening_balance: number;
        closing_balance: number;
        net_movement: number;
        movement_type: "net";
        note: string;
      }[];
    };
  },

  async getAdjustmentReconciliation(tbId: number) {
    const { data } = await axios.get(`${BASE_URL}/trial-balance/${tbId}/adjustment-reconciliation`, { headers: headers() });
    return data as {
      items: {
        source_adjustment_journal_id: number;
        reference: string;
        category: string;
        description: string;
        decision_id: number;
        status: "pending" | "already_incorporated" | "still_required" | "needs_review";
        decided_by: string | null;
        decided_at: string | null;
        notes: string | null;
      }[];
    };
  },

  async setReconciliationDecision(
    tbId: number,
    sourceAdjustmentJournalId: number,
    status: "already_incorporated" | "still_required" | "needs_review",
    decidedBy: string,
    notes?: string
  ) {
    const { data } = await axios.post(
      `${BASE_URL}/trial-balance/${tbId}/adjustment-reconciliation/${sourceAdjustmentJournalId}`,
      { status, decided_by: decidedBy, notes },
      { headers: headers() }
    );
    return data as { decision_id: number; status: string; decided_by: string; decided_at: string };
  },

  async getSingleStatement(statementId: number) {
    const { data } = await axios.get(`${BASE_URL}/statements/${statementId}`, { headers: headers() });
    return data as { statement: StatementVersionInfo; sections: Record<string, unknown[]> };
  },

  async reviewStatement(statementId: number, reviewedBy: string) {
    const { data } = await axios.post(
      `${BASE_URL}/statements/${statementId}/review`,
      { reviewed_by: reviewedBy },
      { headers: headers() }
    );
    return data as {
      id: number;
      status: string;
      version: number;
      is_locked: boolean;
      reviewed_by: string | null;
      reviewed_at: string | null;
    };
  },

  async approveStatement(statementId: number, approvedBy: string) {
    const { data } = await axios.post(
      `${BASE_URL}/statements/${statementId}/approve`,
      { approved_by: approvedBy },
      { headers: headers() }
    );
    return data as {
      id: number;
      status: string;
      version: number;
      is_locked: boolean;
      approved_by: string | null;
      approved_at: string | null;
    };
  },

  async updateLineItem(lineId: number, amount: number) {
    const { data } = await axios.patch(`${BASE_URL}/statement-line/${lineId}`, { amount }, { headers: headers() });
    return data;
  },

  async generateNotes(tbId: number) {
    const { data } = await axios.post(`${BASE_URL}/trial-balance/${tbId}/generate-notes`, {}, { headers: headers() });
    return data as { trial_balance_id: number; notes: Record<string, unknown> };
  },

  async getNotes(tbId: number) {
    const { data } = await axios.get(`${BASE_URL}/trial-balance/${tbId}/notes`, { headers: headers() });
    return data as { trial_balance_id: number; notes: unknown[]; count: number };
  },

  async getNote(noteId: number) {
    const { data } = await axios.get(`${BASE_URL}/notes/${noteId}`, { headers: headers() });
    return data as {
      note: {
        id: number;
        user_edited_content?: string;
        ai_generated_content?: string;
        status?: string;
        word_count?: number;
      };
    };
  },

  async updateNote(noteId: number, user_edited_content: string) {
    const { data } = await axios.patch(
      `${BASE_URL}/notes/${noteId}`,
      { user_edited_content },
      { headers: headers() }
    );
    return data as { ok: boolean; note: unknown };
  },

  async regenerateNote(noteId: number) {
    const { data } = await axios.post(`${BASE_URL}/notes/${noteId}/regenerate`, {}, { headers: headers() });
    return data as { ok: boolean; note: { user_edited_content?: string; ai_generated_content?: string } };
  },

  async runComplianceCheck(tbId: number) {
    const { data } = await axios.post(`${BASE_URL}/trial-balance/${tbId}/compliance-check`, {}, { headers: headers() });
    return data as {
      trial_balance_id: number;
      checks: unknown[];
      summary: {
        total: number;
        passed: number;
        failed: number;
        critical_failures: number;
        compliance_score: number;
        audit_ready: boolean;
      };
    };
  },

  async getComplianceResults(tbId: number) {
    const { data } = await axios.get(`${BASE_URL}/trial-balance/${tbId}/compliance-results`, { headers: headers() });
    return data as {
      trial_balance_id: number;
      checks: unknown[];
      summary: {
        total: number;
        passed: number;
        failed: number;
        critical_failures: number;
        compliance_score: number;
        audit_ready: boolean;
      };
    };
  },

  async generateCommentary(tbId: number) {
    const { data } = await axios.post(
      `${BASE_URL}/trial-balance/${tbId}/generate-commentary`,
      {},
      { headers: headers() }
    );
    return data as { trial_balance_id: number; ok: boolean; commentary_types: string[] };
  },

  async detectRisks(tbId: number) {
    const { data } = await axios.post(`${BASE_URL}/trial-balance/${tbId}/detect-risks`, {}, { headers: headers() });
    return data as { trial_balance_id: number; ok: boolean; risk_flags: number };
  },

  async generateBoardPack(tbId: number, watermark: "DRAFT" | "FINAL" | "CONFIDENTIAL") {
    const { data } = await axios.post(
      `${BASE_URL}/trial-balance/${tbId}/generate-board-pack`,
      { watermark },
      { headers: headers() }
    );
    return data as {
      board_pack_id: number;
      pdf_path: string;
      public_url: string;
      view_url: string;
      download_url: string;
      pages: number;
    };
  },

  getBoardPackUrl(token: string): string {
    return `${BOARD_PACK_BASE}/view/${token}`;
  },

  downloadBoardPack(token: string): void {
    const url = `${BOARD_PACK_BASE}/download/${token}`;
    window.open(url, "_blank", "noopener,noreferrer");
  },

  // ── UAE CT Bridge ──────────────────────────────────────────────────────────

  async generateCTBridge(
    tbId: number,
    inputs: {
      entertainment_expense?: number;
      fines_penalties?: number;
      non_business_expenses?: number;
      non_qualifying_depreciation?: number;
      dividend_income_uae_sub?: number;
      qualifying_capital_gains?: number;
      qualifying_free_zone_income?: number;
      is_free_zone_person?: boolean;
      qualifying_income_pct?: number;
      revenue_override?: number;
    } = {}
  ) {
    const { data } = await axios.post(
      `${BASE_URL}/trial-balance/${tbId}/ct-bridge`,
      inputs,
      { headers: headers() }
    );
    return data as {
      trial_balance_id: number;
      company_name: string;
      period_end: string;
      currency: string;
      ifrs_pbt: number;
      revenue: number;
      adjustments: {
        description: string;
        amount: number;
        add_back: boolean;
        note: string;
        ifrs_reference?: string;
      }[];
      total_add_backs: number;
      total_deductions: number;
      taxable_income: number;
      ct_rate: number;
      ct_rate_pct: number;
      ct_liability: number;
      effective_rate_pct: number;
      small_business_relief: boolean;
      sbr_threshold: number;
      free_zone_eligible: boolean;
      free_zone_note: string;
      rate_note: string;
    };
  },

  async getCTBridge(tbId: number) {
    const { data } = await axios.get(
      `${BASE_URL}/trial-balance/${tbId}/ct-bridge`,
      { headers: headers() }
    );
    return data as {
      trial_balance_id: number;
      company_name: string;
      period_end: string;
      currency: string;
      ifrs_pbt: number;
      adjustments: { description: string; amount: number; add_back: boolean; note: string }[];
      taxable_income: number;
      ct_rate: number;
      ct_rate_pct: number;
      ct_liability: number;
      small_business_relief: boolean;
      free_zone_eligible: boolean;
      inputs: Record<string, unknown>;
      calculated_at: string;
    };
  },

  // ── Export Downloads ───────────────────────────────────────────────────────

  async downloadExport(tbId: number, format: "excel" | "pdf" | "word"): Promise<void> {
    const ext = format === "excel" ? "excel" : format;
    const res = await axios.get(`${BASE_URL}/trial-balance/${tbId}/export/${ext}`, {
      headers: headers(),
      responseType: "blob",
    });
    const mime =
      format === "pdf"
        ? "application/pdf"
        : format === "word"
          ? "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
          : "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
    const blob = new Blob([res.data], { type: mime });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `IFRS_Statements_${tbId}.${format === "excel" ? "xlsx" : format === "word" ? "docx" : "pdf"}`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  },

  // ── Phase 2: Adjustment journals + Adjusted Trial Balance ──────────────────

  async createAdjustmentJournal(
    tbId: number,
    payload: {
      reference: string;
      category: AdjustmentCategory;
      description: string;
      prepared_by: string;
      lines: AdjustmentJournalLineInput[];
      company_id?: string | null;
      rationale?: string | null;
      supporting_evidence?: string | null;
      currency?: string;
      idempotency_key?: string | null;
    }
  ) {
    const { data } = await axios.post(
      `${BASE_URL}/trial-balance/${tbId}/adjustments`,
      payload,
      { headers: headers() }
    );
    return data as AdjustmentJournal;
  },

  async getAdjustmentJournals(tbId: number) {
    const { data } = await axios.get(`${BASE_URL}/trial-balance/${tbId}/adjustments`, { headers: headers() });
    return data as { journals: AdjustmentJournal[] };
  },

  async submitAdjustmentJournal(journalId: number, submittedBy: string) {
    const { data } = await axios.post(
      `${BASE_URL}/adjustments/${journalId}/submit`,
      { submitted_by: submittedBy },
      { headers: headers() }
    );
    return data as AdjustmentJournal;
  },

  async approveAdjustmentJournal(journalId: number, approvedBy: string) {
    const { data } = await axios.post(
      `${BASE_URL}/adjustments/${journalId}/approve`,
      { approved_by: approvedBy },
      { headers: headers() }
    );
    return data as AdjustmentJournal;
  },

  async rejectAdjustmentJournal(journalId: number, rejectedBy: string, reason: string) {
    const { data } = await axios.post(
      `${BASE_URL}/adjustments/${journalId}/reject`,
      { rejected_by: rejectedBy, reason },
      { headers: headers() }
    );
    return data as AdjustmentJournal;
  },

  async reverseAdjustmentJournal(journalId: number, reversedBy: string, reference: string) {
    const { data } = await axios.post(
      `${BASE_URL}/adjustments/${journalId}/reverse`,
      { reversed_by: reversedBy, reference },
      { headers: headers() }
    );
    return data as AdjustmentJournal;
  },

  async getAdjustedTrialBalance(tbId: number) {
    const { data } = await axios.get(`${BASE_URL}/trial-balance/${tbId}/adjusted-trial-balance`, {
      headers: headers(),
    });
    return data as AdjustedTrialBalance;
  },

  async getAdjustedTbDrilldown(tbId: number, glCode: string) {
    const { data } = await axios.get(
      `${BASE_URL}/trial-balance/${tbId}/adjusted-trial-balance/${encodeURIComponent(glCode)}/journal-lines`,
      { headers: headers() }
    );
    return data as { gl_code: string; journal_lines: AdjustedTbJournalLine[] };
  },

  async downloadAdjustedTrialBalanceExcel(tbId: number): Promise<void> {
    const res = await axios.get(`${BASE_URL}/trial-balance/${tbId}/adjusted-trial-balance/export/xlsx`, {
      headers: headers(),
      responseType: "blob",
    });
    const blob = new Blob([res.data], {
      type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `adjusted-trial-balance-${tbId}.xlsx`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  },

  async finalizeBoardPack(boardPackId: number, reviewedBy = "board") {
    const { data } = await axios.post(
      `${BOARD_PACK_BASE}/${boardPackId}/finalize`,
      { reviewed_by: reviewedBy },
      { headers: headers() }
    );
    return data as {
      board_pack_id: number;
      pdf_path: string;
      public_url: string;
      download_url: string;
      pages: number;
      watermark: string;
    };
  },
};

