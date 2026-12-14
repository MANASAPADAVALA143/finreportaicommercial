import { describe, expect, it } from 'vitest';
import {
  DEFAULT_AP_SETTLEMENT_BANK_CODE,
  buildSettleInvoicePayload,
  mapPaymentBankSelectionToGlCode,
} from './paymentBankGl';

describe('mapPaymentBankSelectionToGlCode', () => {
  it('returns null for blank so backend may default to 1002', () => {
    expect(mapPaymentBankSelectionToGlCode(null)).toBeNull();
    expect(mapPaymentBankSelectionToGlCode('')).toBeNull();
    expect(mapPaymentBankSelectionToGlCode('   ')).toBeNull();
    expect(DEFAULT_AP_SETTLEMENT_BANK_CODE).toBe('1002');
  });

  it('maps approved leaf codes and known aliases', () => {
    expect(mapPaymentBankSelectionToGlCode('1003')).toBe('1003');
    expect(mapPaymentBankSelectionToGlCode('FAB')).toBe('1003');
    expect(mapPaymentBankSelectionToGlCode('Cash at Bank - ADCB')).toBe('1004');
    expect(mapPaymentBankSelectionToGlCode('ENBD')).toBe('1002');
    expect(mapPaymentBankSelectionToGlCode('1001')).toBe('1001');
  });

  it('rejects unknown selections without silent 1002 fallback', () => {
    expect(() => mapPaymentBankSelectionToGlCode('HDFC Bank')).toThrow(/not mapped/i);
    expect(() => mapPaymentBankSelectionToGlCode('9999')).toThrow(/not mapped/i);
    expect(() => mapPaymentBankSelectionToGlCode('1000')).toThrow(/not mapped/i);
  });
});

describe('buildSettleInvoicePayload bank_account_code', () => {
  it('includes selected bank_account_code 1003 for Mark Paid settle body', () => {
    const body = buildSettleInvoicePayload({
      invoiceId: 'inv-1',
      companyId: 'co-1',
      workspaceId: 'ws-1',
      paymentBank: '1003',
      idempotencyKey: 'k1',
    });
    expect(body.bank_account_code).toBe('1003');
    expect(body.invoice_id).toBe('inv-1');
  });

  it('omits bank_account_code when no bank selected (backend default 1002)', () => {
    const body = buildSettleInvoicePayload({
      invoiceId: 'inv-2',
      companyId: 'co-1',
      workspaceId: 'ws-1',
    });
    expect(body.bank_account_code).toBeUndefined();
  });

  it('throws before building payload when payment bank is unmapped', () => {
    expect(() =>
      buildSettleInvoicePayload({
        invoiceId: 'inv-3',
        companyId: 'co-1',
        workspaceId: 'ws-1',
        paymentBank: 'HDFC Bank',
      }),
    ).toThrow(/not mapped/i);
  });
});
