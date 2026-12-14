/**
 * Read-only inventory and export of legacy (unscoped) FP&A browser records.
 * Does not mutate, delete, overwrite, or auto-attribute records.
 */

import {
  FPA_LEGACY_FINANCIAL_KEYS,
  previousKey,
  type FpaLegacyFinancialKey,
} from './fpaLegacyKeys';

export type FpaRecoveryClassification =
  | 'server_resync_possible'
  | 'browser_only'
  | 'preference'
  | 'empty';

export type FpaLegacyInventoryItem = {
  key: string;
  present: boolean;
  byteLength: number;
  sourceKind: string | null;
  sourceLabel: string | null;
  fileName: string | null;
  writtenBy: string | null;
  writtenAt: string | null;
  companyId: string | null;
  workspaceId: string | null;
  userId: string | null;
  classification: FpaRecoveryClassification;
  notes: string;
  raw: string | null;
};

export type FpaLegacyRecoveryBundle = {
  exportedAt: string;
  purpose: 'M02.1 browser-only FP&A recovery backup';
  warning: string;
  items: FpaLegacyInventoryItem[];
};

function classify(key: FpaLegacyFinancialKey | string, payload: Record<string, unknown> | null): {
  classification: FpaRecoveryClassification;
  notes: string;
} {
  if (!payload) return { classification: 'empty', notes: 'Key absent or unreadable.' };

  if (key === 'fpa_currency' || key === 'fpa_currency_format') {
    return { classification: 'preference', notes: 'Display preference. Not a financial statement record.' };
  }

  const sourceKind = String(payload.sourceKind || '').toLowerCase();
  const fileName = String(payload.fileName || payload.expenseSource || '');
  const sourceLabel = String(payload.sourceLabel || '');

  if (sourceKind === 'master_pl' || fileName === 'master_upload' || /master p&l/i.test(sourceLabel)) {
    return {
      classification: 'server_resync_possible',
      notes: 'Likely reconstructible by syncing Master P&L for the owning company from the server. Ownership of this legacy copy is unverified.',
    };
  }

  return {
    classification: 'browser_only',
    notes: 'Browser-only or module upload. Cannot be reconstructed from server master data without this export. Ownership is unverified.',
  };
}

function parsePayload(raw: string | null): Record<string, unknown> | null {
  if (raw == null || raw === '') return null;
  try {
    const parsed = JSON.parse(raw);
    if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) return parsed as Record<string, unknown>;
    return { value: parsed } as Record<string, unknown>;
  } catch {
    return { unparsed: raw } as Record<string, unknown>;
  }
}

function inventoryOne(key: string): FpaLegacyInventoryItem {
  const raw = typeof localStorage === 'undefined' ? null : localStorage.getItem(key);
  const payload = parsePayload(raw);
  const baseKey = key.endsWith('__previous') ? key.slice(0, -'__previous'.length) : key;
  const { classification, notes } = classify(baseKey, payload);
  return {
    key,
    present: raw != null,
    byteLength: raw ? new Blob([raw]).size : 0,
    sourceKind: payload?.sourceKind != null ? String(payload.sourceKind) : null,
    sourceLabel: payload?.sourceLabel != null ? String(payload.sourceLabel) : null,
    fileName: payload?.fileName != null ? String(payload.fileName) : payload?.expenseSource != null ? String(payload.expenseSource) : null,
    writtenBy: payload?.writtenBy != null ? String(payload.writtenBy) : null,
    writtenAt: payload?.writtenAt != null ? String(payload.writtenAt) : null,
    companyId: payload?.companyId != null ? String(payload.companyId) : payload?.company_id != null ? String(payload.company_id) : null,
    workspaceId: payload?.workspaceId != null ? String(payload.workspaceId) : payload?.workspace_id != null ? String(payload.workspace_id) : null,
    userId: payload?.userId != null ? String(payload.userId) : payload?.user_id != null ? String(payload.user_id) : null,
    classification: raw == null ? 'empty' : classification,
    notes: raw == null ? 'Key absent.' : notes,
    raw,
  };
}

/** Inventory known legacy financial keys and their __previous copies. Read-only. */
export function inventoryLegacyFpaRecords(): FpaLegacyInventoryItem[] {
  const items: FpaLegacyInventoryItem[] = [];
  for (const key of FPA_LEGACY_FINANCIAL_KEYS) {
    items.push(inventoryOne(key));
    items.push(inventoryOne(previousKey(key)));
  }
  return items;
}

/** Build a recovery bundle without mutating localStorage. */
export function buildLegacyFpaRecoveryBundle(): FpaLegacyRecoveryBundle {
  return {
    exportedAt: new Date().toISOString(),
    purpose: 'M02.1 browser-only FP&A recovery backup',
    warning:
      'Legacy FP&A browser records have no verified company, workspace, or user ownership. Do not auto-assign them to an active company. Keep this file for recovery. Server Master P&L can rebuild master_pl records only.',
    items: inventoryLegacyFpaRecords().filter((item) => item.present),
  };
}

export function summarizeLegacyRecovery(bundle: FpaLegacyRecoveryBundle): {
  totalPresent: number;
  browserOnly: number;
  serverResyncPossible: number;
  preferences: number;
} {
  return {
    totalPresent: bundle.items.length,
    browserOnly: bundle.items.filter((i) => i.classification === 'browser_only').length,
    serverResyncPossible: bundle.items.filter((i) => i.classification === 'server_resync_possible').length,
    preferences: bundle.items.filter((i) => i.classification === 'preference').length,
  };
}

/** Download the recovery JSON. Does not modify localStorage. */
export function downloadLegacyFpaRecoveryBackup(filename?: string): FpaLegacyRecoveryBundle {
  const bundle = buildLegacyFpaRecoveryBundle();
  const blob = new Blob([JSON.stringify(bundle, null, 2)], { type: 'application/json' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename || `fpa_legacy_recovery_${new Date().toISOString().slice(0, 10)}.json`;
  a.click();
  URL.revokeObjectURL(url);
  return bundle;
}

/** Prove that inventory/export left every present key unchanged. */
export function assertLegacyRecordsUnchanged(before: FpaLegacyInventoryItem[]): {
  ok: boolean;
  mismatches: string[];
} {
  const after = inventoryLegacyFpaRecords();
  const mismatches: string[] = [];
  for (const item of before) {
    const next = after.find((row) => row.key === item.key);
    if (!next) {
      mismatches.push(`${item.key}: missing after inventory`);
      continue;
    }
    if (item.raw !== next.raw) mismatches.push(`${item.key}: raw content changed`);
    if (item.present !== next.present) mismatches.push(`${item.key}: presence changed`);
  }
  return { ok: mismatches.length === 0, mismatches };
}
