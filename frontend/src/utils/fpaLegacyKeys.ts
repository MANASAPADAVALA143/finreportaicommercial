/** Canonical legacy browser keys used by the existing FP&A Suite. */

export const FPA_LEGACY_FINANCIAL_KEYS = [
  'fpa_actual',
  'fpa_actual_tb',
  'finreport_fpa_actuals',
  'fpa_budget',
  'fpa_budget_tb',
  'finreport_fpa_budget',
  'finreportai_fpa_data',
  'fpa_india_actual',
  'fpa_india_budget',
  'fpa_prior_year',
  'fpa_forecast',
  'fpa_forecast_data',
  'fpa_departments',
  'fpa_scenarios',
  'fpa_scenario_snapshots',
  'fpa_currency',
  'fpa_currency_format',
] as const;

export type FpaLegacyFinancialKey = (typeof FPA_LEGACY_FINANCIAL_KEYS)[number];

/** Logical names used inside scoped storage keys. */
export const FPA_LOGICAL_KEYS = {
  actual: 'actual',
  actual_tb: 'actual_tb',
  finreport_actuals: 'finreport_actuals',
  budget: 'budget',
  budget_tb: 'budget_tb',
  finreport_budget: 'finreport_budget',
  scenario_data: 'scenario_data',
  india_actual: 'india_actual',
  india_budget: 'india_budget',
  prior_year: 'prior_year',
  forecast: 'forecast',
  forecast_data: 'forecast_data',
  departments: 'departments',
  scenarios: 'scenarios',
  scenario_snapshots: 'scenario_snapshots',
  currency: 'currency',
  currency_format: 'currency_format',
} as const;

export type FpaLogicalKey = (typeof FPA_LOGICAL_KEYS)[keyof typeof FPA_LOGICAL_KEYS];

export const LEGACY_TO_LOGICAL: Record<FpaLegacyFinancialKey, FpaLogicalKey> = {
  fpa_actual: FPA_LOGICAL_KEYS.actual,
  fpa_actual_tb: FPA_LOGICAL_KEYS.actual_tb,
  finreport_fpa_actuals: FPA_LOGICAL_KEYS.finreport_actuals,
  fpa_budget: FPA_LOGICAL_KEYS.budget,
  fpa_budget_tb: FPA_LOGICAL_KEYS.budget_tb,
  finreport_fpa_budget: FPA_LOGICAL_KEYS.finreport_budget,
  finreportai_fpa_data: FPA_LOGICAL_KEYS.scenario_data,
  fpa_india_actual: FPA_LOGICAL_KEYS.india_actual,
  fpa_india_budget: FPA_LOGICAL_KEYS.india_budget,
  fpa_prior_year: FPA_LOGICAL_KEYS.prior_year,
  fpa_forecast: FPA_LOGICAL_KEYS.forecast,
  fpa_forecast_data: FPA_LOGICAL_KEYS.forecast_data,
  fpa_departments: FPA_LOGICAL_KEYS.departments,
  fpa_scenarios: FPA_LOGICAL_KEYS.scenarios,
  fpa_scenario_snapshots: FPA_LOGICAL_KEYS.scenario_snapshots,
  fpa_currency: FPA_LOGICAL_KEYS.currency,
  fpa_currency_format: FPA_LOGICAL_KEYS.currency_format,
};

export const LOGICAL_TO_LEGACY: Record<FpaLogicalKey, FpaLegacyFinancialKey> = {
  actual: 'fpa_actual',
  actual_tb: 'fpa_actual_tb',
  finreport_actuals: 'finreport_fpa_actuals',
  budget: 'fpa_budget',
  budget_tb: 'fpa_budget_tb',
  finreport_budget: 'finreport_fpa_budget',
  scenario_data: 'finreportai_fpa_data',
  india_actual: 'fpa_india_actual',
  india_budget: 'fpa_india_budget',
  prior_year: 'fpa_prior_year',
  forecast: 'fpa_forecast',
  forecast_data: 'fpa_forecast_data',
  departments: 'fpa_departments',
  scenarios: 'fpa_scenarios',
  scenario_snapshots: 'fpa_scenario_snapshots',
  currency: 'fpa_currency',
  currency_format: 'fpa_currency_format',
};

export function previousKey(key: string): string {
  return `${key}__previous`;
}
