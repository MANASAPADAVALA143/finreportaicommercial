"""CFO live GL (trial balance, P&L, balance sheet, cash flow) and Budget vs Actual —
real PostgreSQL acceptance (55434 only, STAGING-ARS1- scopes)."""
from __future__ import annotations

import json
from datetime import date

import pytest

from tests._staging_pg import SessionFactory, TODAY, new_scope, post_je  # noqa: E402
from app.models.fpa_master import FpaMasterRow  # noqa: E402
from app.services.cfo_live_statements_service import (  # noqa: E402
    build_budget_vs_actual, build_cfo_kpis, build_live_financial_statements,
)

P1 = date(2026, 1, 15)
P2 = date(2026, 2, 10)
P3 = date(2026, 3, 5)


@pytest.fixture
def db():
    s = SessionFactory()
    yield s
    s.rollback()
    s.close()


@pytest.fixture
def sc(db):
    return new_scope(db, with_ap=True)   # budget rows FK to ap_companies


def fs(db, sc, period):
    return build_live_financial_statements(db, tenant_id=sc.tenant, company_id=sc.company, period=period)


def seed_ledger(db, sc):
    post_je(db, sc, [("1002", 100000.0, 0.0), ("5001", 0.0, 100000.0)], on=P1)                        # capital
    post_je(db, sc, [("2001", 20000.0, 0.0), ("1002", 0.0, 20000.0)], on=P1)                          # buy asset (cash)
    post_je(db, sc, [("1100", 10500.0, 0.0), ("6001", 0.0, 10000.0), ("3010", 0.0, 500.0)], on=P1)    # credit sale
    post_je(db, sc, [("7001", 4000.0, 0.0), ("3001", 0.0, 4000.0)], on=P1)                            # COGS on credit
    post_je(db, sc, [("7101", 3000.0, 0.0), ("1002", 0.0, 3000.0)], on=P1)                            # salaries (cash)
    post_je(db, sc, [("7111", 500.0, 0.0), ("2002", 0.0, 500.0)], on=P1)                              # depreciation
    # February
    post_je(db, sc, [("1002", 6000.0, 0.0), ("1100", 0.0, 6000.0)], on=P2)                            # collect AR
    post_je(db, sc, [("6001", 0.0, 8000.0), ("1002", 8000.0, 0.0)], on=P2)                            # cash sale
    post_je(db, sc, [("3001", 2000.0, 0.0), ("1002", 0.0, 2000.0)], on=P2)                            # pay AP
    post_je(db, sc, [("7140", 1200.0, 0.0), ("1002", 0.0, 1200.0)], on=P2)                            # admin


def test_g01_trial_balance_balances_and_is_cumulative(db, sc):
    seed_ledger(db, sc)
    tb = fs(db, sc, "2026-02")["trial_balance"]
    assert tb["balanced"] and tb["total_debit"] == tb["total_credit"]
    jan = fs(db, sc, "2026-01")["trial_balance"]
    assert jan["balanced"]
    cash_jan = next(l for l in jan["lines"] if l["code"] == "1002")
    assert cash_jan["closing_debit"] == 77000.0   # 100000-20000-3000
    cash_feb = next(l for l in tb["lines"] if l["code"] == "1002")
    assert cash_feb["opening"] == 77000.0 and cash_feb["closing_debit"] == 87800.0


def test_g02_pnl_uses_chart_classification(db, sc):
    seed_ledger(db, sc)
    p = fs(db, sc, "2026-01")["income_statement"]
    assert p["revenue"] == 10000.0
    assert p["cogs"] == 4000.0 and p["gross_profit"] == 6000.0
    assert p["opex"] == 3000.0 and p["ebitda"] == 3000.0
    assert p["depreciation"] == 500.0 and p["ebit"] == 2500.0 and p["pat"] == 2500.0


def test_g03_pnl_is_period_only(db, sc):
    seed_ledger(db, sc)
    p = fs(db, sc, "2026-02")["income_statement"]
    assert p["revenue"] == 8000.0 and p["cogs"] == 0.0 and p["opex"] == 1200.0 and p["pat"] == 6800.0


def test_g04_balance_sheet_balances_every_period_with_cumulative_pnl(db, sc):
    seed_ledger(db, sc)
    for per in ("2026-01", "2026-02", "2026-03"):
        bs = fs(db, sc, per)["balance_sheet"]
        assert bs["balance_check"]["balanced"], (per, bs["balance_check"])
        assert bs["total_assets"] == bs["total_liabilities_and_equity"]
    feb = fs(db, sc, "2026-02")["balance_sheet"]
    assert feb["total_assets"] == 87800.0 + 4500.0 + 19500.0     # cash + AR 10500-6000 + PPE 20000-500
    assert feb["equity"]["Profit for the period"] == 6800.0
    assert feb["equity"]["Retained earnings (prior periods, unclosed)"] == 2500.0


def test_g05_balance_sheet_excludes_future_dated_entries(db, sc):
    seed_ledger(db, sc)
    jan = fs(db, sc, "2026-01")["balance_sheet"]
    assert jan["total_assets"] == 77000.0 + 10500.0 + 19500.0
    post_je(db, sc, [("1002", 999.0, 0.0), ("5001", 0.0, 999.0)], on=date(2026, 12, 1))
    assert fs(db, sc, "2026-01")["balance_sheet"]["total_assets"] == jan["total_assets"]


def test_g06_cash_flow_reconciles_to_gl_cash(db, sc):
    seed_ledger(db, sc)
    for per, opening, closing in (("2026-01", 0.0, 77000.0), ("2026-02", 77000.0, 87800.0), ("2026-03", 87800.0, 87800.0)):
        cf = fs(db, sc, per)["cash_flow"]
        assert cf["opening_cash"] == opening and cf["closing_cash"] == closing, per
        assert cf["reconciles_to_gl_cash"] and cf["gl_closing_cash"] == closing
    cf = fs(db, sc, "2026-02")["cash_flow"]
    assert cf["operating"]["net_operating"] == 10800.0   # 6800 profit + 6000 AR collected - 2000 AP paid
    assert round(cf["net_change_in_cash"], 2) == 10800.0
    assert cf["operating"]["movement_ar"] == 6000.0 and cf["operating"]["movement_ap"] == -2000.0


def test_g07_cash_flow_non_cash_depreciation_and_capex(db, sc):
    seed_ledger(db, sc)
    cf = fs(db, sc, "2026-01")["cash_flow"]
    assert cf["operating"]["add_depreciation"] == 500.0
    assert cf["investing"]["capex"] == -20000.0
    assert cf["financing"]["equity_movement"] == 100000.0
    assert cf["reconciles_to_gl_cash"]


def test_g08_unmapped_account_is_reported_and_fails_balance_check(db, sc):
    post_je(db, sc, [("9999", 100.0, 0.0), ("5001", 0.0, 100.0)], on=P1)
    r = fs(db, sc, "2026-01")
    assert "9999" in r["data_quality"]["unmapped_gl_accounts"]
    assert r["balance_sheet"]["balance_check"]["balanced"] is False


def test_g09_unposted_journals_are_ignored(db, sc):
    from app.models.uae_accounting_full import UAEJournalEntry
    je = post_je(db, sc, [("1002", 500.0, 0.0), ("5001", 0.0, 500.0)], on=P1)
    db.get(UAEJournalEntry, je.id).status = "draft"
    db.commit()
    r = fs(db, sc, "2026-01")
    assert r["has_data"] is False and r["balance_sheet"]["total_assets"] == 0.0


def test_g10_company_and_tenant_isolation(db, sc):
    seed_ledger(db, sc)
    other = new_scope(db, with_ap=True)
    post_je(db, other, [("1002", 5555.0, 0.0), ("5001", 0.0, 5555.0)], on=P1)
    assert fs(db, other, "2026-01")["balance_sheet"]["total_assets"] == 5555.0
    assert fs(db, sc, "2026-01")["balance_sheet"]["total_assets"] == 107000.0


def test_g11_no_live_data_is_explicit_and_zero(db, sc):
    r = fs(db, sc, "2026-01")
    assert r["has_data"] is False and r["source"] == "LIVE_GL"
    assert r["income_statement"]["revenue"] == 0.0 and r["data_quality"]["has_live_data"] is False


# ── Budget vs Actual ─────────────────────────────────────────────────────────

def add_budget(db, sc, rows):
    uid = f"STAGING-BVA-{sc.tenant}"
    for code, name, typ, budgets in rows:
        db.add(FpaMasterRow(
            upload_id=uid, section="PL", account_code=code, account_name=name, account_type=typ,
            monthly_budgets=json.dumps(budgets), monthly_actuals=json.dumps([0] * 12), company_id=sc.company,
        ))
    db.commit()


def bva(db, sc, period):
    return build_budget_vs_actual(db, tenant_id=sc.tenant, company_id=sc.company, period=period)


def line(r, code):
    return next(l for l in r["budget_lines"] if l["account_code"] == code)


def test_b01_no_budget_reports_has_budget_false(db, sc):
    seed_ledger(db, sc)
    r = bva(db, sc, "2026-02")
    assert r["has_budget"] is False and r["budget_lines"] == [] and r["source"]["budget"] == "NONE"


def test_b02_actuals_come_from_posted_gl_and_variance_math(db, sc):
    seed_ledger(db, sc)
    add_budget(db, sc, [("6001", "Revenue", "income", [10000, 10000] + [0] * 10)])
    r = bva(db, sc, "2026-02")
    l = line(r, "6001")
    assert (l["actual"], l["budget"], l["variance"], l["variance_pct"]) == (8000.0, 10000.0, -2000.0, -20.0)
    assert l["ytd_actual"] == 18000.0 and l["ytd_budget"] == 20000.0
    assert l["favourable"] is False and r["source"]["actuals"] == "LIVE_GL"


def test_b03_expense_sign_convention(db, sc):
    seed_ledger(db, sc)
    add_budget(db, sc, [("7140", "Admin", "expense", [0, 1000] + [0] * 10)])
    l = line(bva(db, sc, "2026-02"), "7140")
    assert (l["actual"], l["variance"], l["variance_pct"]) == (1200.0, 200.0, 20.0)
    assert l["favourable"] is False      # overspend
    add_budget(db, sc, [("7101", "Salaries", "expense", [0, 500] + [0] * 10)])
    l2 = line(bva(db, sc, "2026-02"), "7101")
    assert l2["actual"] == 0.0 and l2["variance"] == -500.0 and l2["favourable"] is True


def test_b04_zero_budget_vs_missing_budget_vs_unmatched_account(db, sc):
    seed_ledger(db, sc)
    add_budget(db, sc, [
        ("7140", "Admin zero budget", "expense", [0] * 12),
        ("7210", "Other", "expense", []),            # budget not set
        ("8888", "Not in GL chart", "expense", [100] * 12),
    ])
    r = bva(db, sc, "2026-02")
    z = line(r, "7140")
    assert z["budget_set"] and z["budget"] == 0.0 and z["variance_pct"] is None and z["variance"] == 1200.0
    n = line(r, "7210")
    assert n["budget_set"] is False and n["budget"] is None and n["variance"] is None
    u = line(r, "8888")
    assert u["gl_matched"] is False and u["actual"] is None and u["variance"] is None


def test_b05_monthly_vs_ytd_and_period_filter(db, sc):
    seed_ledger(db, sc)
    add_budget(db, sc, [("6001", "Revenue", "income", [9000, 9000, 9000] + [0] * 9)])
    jan, feb, mar = (line(bva(db, sc, p), "6001") for p in ("2026-01", "2026-02", "2026-03"))
    assert (jan["actual"], jan["ytd_actual"], jan["ytd_budget"]) == (10000.0, 10000.0, 9000.0)
    assert (feb["actual"], feb["ytd_actual"], feb["ytd_budget"]) == (8000.0, 18000.0, 18000.0)
    assert (mar["actual"], mar["ytd_actual"], mar["ytd_budget"]) == (0.0, 18000.0, 27000.0)


def test_b06_company_isolation_for_budget_and_actuals(db, sc):
    seed_ledger(db, sc)
    add_budget(db, sc, [("6001", "Revenue", "income", [1000] * 12)])
    other = new_scope(db, with_ap=True)
    post_je(db, other, [("1002", 777.0, 0.0), ("6001", 0.0, 777.0)], on=P2)
    r = bva(db, other, "2026-02")
    assert r["has_budget"] is False
    assert bva(db, sc, "2026-02")["budget_lines"][0]["actual"] == 8000.0


def test_b07_response_fields_match_frontend_contract(db, sc):
    seed_ledger(db, sc)
    add_budget(db, sc, [("6001", "Revenue", "income", [1000] * 12)])
    r = bva(db, sc, "2026-02")
    for k in ("period", "has_budget", "has_live_data", "budget_lines", "source", "note", "gl_actuals_summary"):
        assert k in r
    for k in ("label", "account_code", "account_type", "section", "gl_matched", "budget_set", "actual",
              "budget", "variance", "variance_pct", "favourable", "ytd_actual", "ytd_budget"):
        assert k in r["budget_lines"][0]


def test_k01_dashboard_figures_match_the_statements(db, sc):
    seed_ledger(db, sc)
    post_je(db, sc, [("1002", 999.0, 0.0), ("5001", 0.0, 999.0)], on=date(2026, 12, 1))  # later period
    k = build_cfo_kpis(db, tenant_id=sc.tenant, company_id=sc.company, period="2026-01")
    s = fs(db, sc, "2026-01")
    assert k["total_assets"] == s["balance_sheet"]["total_assets"] == 107000.0
    assert k["total_assets"] == round(k["total_liabilities"] + k["total_equity"], 2)
    assert k["net_profit"] == s["income_statement"]["pat"] == 2500.0
    assert k["gross_margin_pct"] == 60.0


def test_b08_no_company_shows_no_budget(db, sc):
    seed_ledger(db, sc)
    add_budget(db, sc, [("6001", "Revenue", "income", [1000] * 12)])
    other = new_scope(db, with_ap=True)
    r = build_budget_vs_actual(db, tenant_id=other.tenant, company_id=None, period="2026-02")
    assert r["has_budget"] is False and r["budget_lines"] == []


def test_b09_actuals_without_a_budget_line_are_listed(db, sc):
    seed_ledger(db, sc)
    add_budget(db, sc, [("6001", "Revenue", "income", [1000] * 12)])
    r = bva(db, sc, "2026-02")
    assert {u["account_code"]: u["actual"] for u in r["unbudgeted_actuals"]}["7140"] == 1200.0
