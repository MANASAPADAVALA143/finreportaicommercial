/** Approved AP settlement cash leaves — must match backend APPROVED_CASH_LEAF_CODES. */
export const AP_SETTLEMENT_CASH_LEAVES = [
  { code: '1001', name: 'Cash in Hand - AED' },
  { code: '1002', name: 'Cash at Bank - ENBD' },
  { code: '1003', name: 'Cash at Bank - FAB' },
  { code: '1004', name: 'Cash at Bank - ADCB' },
] as const;

export const DEFAULT_AP_SETTLEMENT_BANK_CODE = '1002';

const _LEAF_BY_CODE = Object.fromEntries(
  AP_SETTLEMENT_CASH_LEAVES.map((l) => [l.code, l.name]),
) as Record<string, string>;

/** Explicit UI / label aliases → GL leaf. Unknown values are never remapped to 1002. */
const _BANK_SELECTION_ALIASES: Record<string, string> = {
  '1001': '1001',
  '1002': '1002',
  '1003': '1003',
  '1004': '1004',
  'cash in hand - aed': '1001',
  'cash in hand': '1001',
  cash: '1001',
  'cash at bank - enbd': '1002',
  enbd: '1002',
  'emirates nbd': '1002',
  'cash at bank - fab': '1003',
  fab: '1003',
  'first abu dhabi': '1003',
  'cash at bank - adcb': '1004',
  adcb: '1004',
};

/**
 * Map Mark Paid bank selection to an approved GL cash-leaf code.
 * - Blank / unset → null (backend may default to 1002).
 * - Known code or alias → that leaf code.
 * - Anything else → throws (never silent fallback to 1002).
 */
export function mapPaymentBankSelectionToGlCode(
  selection: string | null | undefined,
): string | null {
  const raw = (selection ?? '').trim();
  if (!raw) return null;
  const code = _BANK_SELECTION_ALIASES[raw.toLowerCase()] ?? _BANK_SELECTION_ALIASES[raw];
  if (!code || !_LEAF_BY_CODE[code]) {
    throw new Error(
      `Paying bank "${raw}" is not mapped to an approved cash account ` +
        `(use 1001–1004: Cash in Hand, ENBD, FAB, or ADCB).`,
    );
  }
  return code;
}

export function apSettlementBankLabel(code: string | null | undefined): string | null {
  const c = (code ?? '').trim();
  return c ? _LEAF_BY_CODE[c] ?? null : null;
}

/** Resolve optional bank fields for the settle-invoice JSON body. */
export function resolveSettleBankAccountCode(params: {
  bankAccountCode?: string | null;
  paymentBank?: string | null;
}): string | undefined {
  if (params.bankAccountCode != null && String(params.bankAccountCode).trim() !== '') {
    return mapPaymentBankSelectionToGlCode(params.bankAccountCode) ?? undefined;
  }
  if (params.paymentBank != null && String(params.paymentBank).trim() !== '') {
    return mapPaymentBankSelectionToGlCode(params.paymentBank) ?? undefined;
  }
  return undefined;
}

export function buildSettleInvoicePayload(params: {
  invoiceId: string;
  companyId: string;
  workspaceId: string;
  amount?: number;
  paymentReference?: string;
  paymentDate?: string;
  idempotencyKey?: string;
  bankAccountCode?: string | null;
  paymentBank?: string | null;
}): Record<string, unknown> {
  const bank_account_code = resolveSettleBankAccountCode({
    bankAccountCode: params.bankAccountCode,
    paymentBank: params.paymentBank,
  });
  return {
    invoice_id: params.invoiceId,
    company_id: params.companyId,
    workspace_id: params.workspaceId,
    amount: params.amount,
    payment_reference: params.paymentReference || undefined,
    payment_date: params.paymentDate || undefined,
    idempotency_key: params.idempotencyKey || params.paymentReference || undefined,
    ...(bank_account_code ? { bank_account_code } : {}),
  };
}
