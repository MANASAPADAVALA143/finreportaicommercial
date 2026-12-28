import { cleanup, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const scope = { workspaceId: 'ws-1', companyId: 'co-1' };
vi.mock('../../hooks/useFpaScopedDataEpoch', () => {
  const isCurrent = () => true;
  return { useFpaScopedDataEpoch: () => ({ scope, scopeKey: 'ws-1:co-1', isCurrent }) };
});
vi.mock('../../context/CompanyContext', () => ({ useCompany: () => ({ activeCompany: { company_name: 'Synthetic LLC' }, activeCompanyId: 'co-1' }) }));
vi.mock('../../context/AuthContext', () => ({ useAuth: () => ({ accessToken: 't' }) }));
vi.mock('../../components/fpa/kpi/MorningBrief', () => ({ default: () => null }));

import KPIDashboard from './KPIDashboard';
import ManagementReporting from './ManagementReporting';
import { VarianceAnalysis } from './VarianceAnalysis';

const summary = {
  has_data: true, je_count: 7, currency: 'AED', period: { start: '2026-12-01', end: '2026-12-31' }, revenue: 100000, cogs: 40000, gross_profit: 60000,
  opex: 20000, ebitda: 40000, other_income: 0, net_profit: 40000, gross_margin: 60, ebitda_margin: 40, net_margin: 40, assets: 1, liabilities: 1,
  equity: 1, cash: 5000, trade_receivables: 1, trade_payables: 1,
};
const line = {
  label: 'Consulting revenue', account_code: '6001', account_type: 'income', actual: 100000, budget: 123456, variance: -23456, variance_pct: -19,
  favourable: false, ytd_actual: 100000, ytd_budget: 123456,
};
let budget: unknown[] = [];

beforeEach(() => {
  budget = [];
  localStorage.clear();
  vi.stubGlobal('ResizeObserver', class { observe() {} unobserve() {} disconnect() {} });
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    const body = String(url).includes('gl-summary') ? summary
      : String(url).includes('budget-vs-actual') ? { budget_lines: budget }
        : String(url).includes('/periods') ? { periods: [{ id: 'p', period_name: 'Dec 2026', start_date: '2026-12-01', end_date: '2026-12-31', status: 'open' }] } : {};
    return { ok: true, status: 200, json: async () => body, text: async () => JSON.stringify(body) };
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const show = (page: JSX.Element) => render(<MemoryRouter>{page}</MemoryRouter>);

describe('FP&A pages with live ledger data', () => {
  it('KPI Dashboard renders and gives no invented target', async () => {
    const { container } = show(<KPIDashboard />);
    await waitFor(() => expect(container.textContent).toContain('live journal entry actuals'));
    expect(container.textContent).toContain('Gauges need targets');
    expect(container.textContent).not.toContain('95,000');
    expect(container.textContent).toContain('Target: Unavailable');
  });

  it('Management Reporting renders the ledger P&L', async () => {
    const { container } = show(<ManagementReporting />);
    await waitFor(() => expect(container.textContent).toContain('Generated from UAE GL'));
    expect(container.textContent).toContain('AED 40,000');
  });

  it('Variance Analysis shows no variance without a budget', async () => {
    const { container } = show(<VarianceAnalysis />);
    await waitFor(() => expect(container.textContent).toContain('no uploaded budget for this month'));
    expect(container.textContent).not.toContain('95,000');
  });

  it('Variance Analysis uses the uploaded budget', async () => {
    budget = [line, { ...line, label: 'No budget line', account_code: '6002', budget: null }];
    show(<VarianceAnalysis />);
    await waitFor(() => expect(screen.getAllByText(/Consulting revenue/).length).toBeGreaterThan(0));
    expect(document.body.textContent).toContain('AED 123.5K');
    expect(document.body.textContent).not.toContain('No budget line');
  });
});
