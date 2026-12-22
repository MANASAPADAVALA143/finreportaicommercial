"""Working Capital — real PostgreSQL acceptance (55434 only, STAGING-ARS1- scopes)."""
from __future__ import annotations

from datetime import timedelta

import pytest

from tests._staging_pg import (  # noqa: E402
    SessionFactory, TODAY, new_scope, post_je, purchase_invoice, sales_invoice,
)
from app.services.ar_cash_application_service import post_unallocated_receipt  # noqa: E402
from app.services.working_capital_service import build_working_capital  # noqa: E402


@pytest.fixture
def db():
    s = SessionFactory()
    yield s
    s.rollback()
    s.close()


@pytest.fixture
def sc(db):
    return new_scope(db, with_ap=True)


def wc(db, sc):
    return build_working_capital(db, tenant_id=sc.tenant, company_id=sc.company)


def fund_bank(db, sc, amount, code="1002"):
    post_je(db, sc, [(code, amount, 0.0), ("5001", 0.0, amount)], description="STAGING capital injection")


def test_w01_ap_outstanding_includes_open_excludes_paid_and_draft(db, sc):
    purchase_invoice(db, sc, total=525.0, status="posted")
    purchase_invoice(db, sc, total=1050.0, status="partial", outstanding=400.0, due_in_days=-5)
    purchase_invoice(db, sc, total=300.0, status="paid", outstanding=0.0)
    purchase_invoice(db, sc, total=999.0, status="draft")
    ap = wc(db, sc)["ap"]
    assert ap["total"] == 925.0 and ap["invoice_count"] == 2
    assert ap["overdue"] == 400.0


def test_w02_ar_outstanding_and_overdue(db, sc):
    sales_invoice(db, sc, total=1050.0, due_in_days=10)
    sales_invoice(db, sc, total=2100.0, due_in_days=-3, status="overdue")
    sales_invoice(db, sc, total=500.0, status="paid", outstanding=0.0)
    ar = wc(db, sc)["ar"]
    assert ar["total"] == 3150.0 and ar["invoice_count"] == 2 and ar["overdue"] == 2100.0


def test_w03_gl_cash_counts_only_cash_and_bank_accounts(db, sc):
    fund_bank(db, sc, 5000.0, "1002")
    fund_bank(db, sc, 250.0, "1001")
    fund_bank(db, sc, 100.0, "1014")
    post_je(db, sc, [("1120", 300.0, 0.0), ("5001", 0.0, 300.0)])   # prepayment: not cash
    post_je(db, sc, [("2001", 800.0, 0.0), ("5001", 0.0, 800.0)])   # PPE: not cash
    post_je(db, sc, [("1110", 60.0, 0.0), ("5001", 0.0, 60.0)])     # VAT recoverable: not cash
    r = wc(db, sc)
    assert r["cash_position"]["gl_balance"] == 5350.0


def test_w04_opening_cash_is_gl_balance_and_week1_closing_follows(db, sc):
    fund_bank(db, sc, 10000.0)
    r = wc(db, sc)
    # no invoices: every week closes at opening cash
    assert [w["closing_cash"] for w in r["forecast_13w"]] == [10000.0] * 13


def test_w05_weekly_buckets_and_closing_cash_roll_forward(db, sc):
    fund_bank(db, sc, 1000.0)
    sales_invoice(db, sc, total=525.0, due_in_days=10)       # week 2 (days 7-13)
    purchase_invoice(db, sc, total=315.0, due_in_days=20)    # week 3 (days 14-20)
    f = wc(db, sc)["forecast_13w"]
    assert (f[0]["inflow"], f[0]["outflow"], f[0]["closing_cash"]) == (0.0, 0.0, 1000.0)
    assert (f[1]["inflow"], f[1]["outflow"], f[1]["closing_cash"]) == (525.0, 0.0, 1525.0)
    assert (f[2]["inflow"], f[2]["outflow"], f[2]["closing_cash"]) == (0.0, 315.0, 1210.0)
    assert f[12]["closing_cash"] == 1210.0


def test_w06_assumed_placements_are_labelled_not_presented_as_due_dates(db, sc):
    sales_invoice(db, sc, total=1050.0, due_in_days=-10, status="overdue")
    sales_invoice(db, sc, total=1050.0, due_in_days=400)
    f = wc(db, sc)["forecast_13w"]
    assert f[0]["inflow_items"][0]["basis"] == "OVERDUE_ASSUMED_WEEK_1" and f[0]["contains_assumptions"]
    assert f[12]["inflow_items"][0]["basis"] == "BEYOND_HORIZON_ASSUMED_WEEK_13"


def test_w07_every_forecast_item_is_traceable_and_sums_to_week(db, sc):
    a = sales_invoice(db, sc, total=525.0, due_in_days=2)
    b = purchase_invoice(db, sc, total=105.0, due_in_days=3)
    f = wc(db, sc)["forecast_13w"]
    w1 = f[0]
    assert [i["source_id"] for i in w1["inflow_items"]] == [a.id] and w1["inflow_items"][0]["source_type"] == "SALES_INVOICE"
    assert [i["source_id"] for i in w1["outflow_items"]] == [b.id]
    for row in f:
        assert round(sum(i["amount"] for i in row["inflow_items"]), 2) == row["inflow"]
        assert round(sum(i["amount"] for i in row["outflow_items"]), 2) == row["outflow"]


def test_w08_no_double_counting_across_horizon(db, sc):
    for d in (-4, 1, 9, 30, 90, 200):
        sales_invoice(db, sc, total=105.0, due_in_days=d)
        purchase_invoice(db, sc, total=52.5, due_in_days=d)
    r = wc(db, sc)
    assert round(sum(w["inflow"] for w in r["forecast_13w"]), 2) == r["ar"]["total"] == 630.0
    assert round(sum(w["outflow"] for w in r["forecast_13w"]), 2) == r["ap"]["total"] == 315.0


def test_w09_three_scenarios_are_labelled_and_ordered(db, sc):
    fund_bank(db, sc, 500.0)
    sales_invoice(db, sc, total=1050.0, due_in_days=5)
    purchase_invoice(db, sc, total=525.0, due_in_days=5)
    r = wc(db, sc)
    base = r["forecast_13w"][12]["closing_cash"]
    opt = r["forecast_scenarios"]["optimistic"]["weeks"]
    con = r["forecast_scenarios"]["conservative"]["weeks"]
    assert r["forecast_scenarios"]["base"][12]["closing_cash"] == base == 1025.0
    assert opt[12]["closing_cash"] == round(500 + 1050 * 1.20 - 525 * 0.85, 2)
    assert con[12]["closing_cash"] == round(500 + 1050 * 0.75 - 525 * 1.15, 2)
    assert con[12]["closing_cash"] < base < opt[12]["closing_cash"]
    assert {w["source"] for w in opt} == {"ASSUMPTION"} == {w["source"] for w in con}
    assert {w["source"] for w in r["forecast_scenarios"]["base"]} == {"ACTUAL_INVOICES"}
    assert "assumption" in r["forecast_scenarios"]["optimistic"]


def test_w10_negative_cash_raises_critical_alert(db, sc):
    post_je(db, sc, [("5001", 100.0, 0.0), ("1002", 0.0, 100.0)])
    r = wc(db, sc)
    assert r["cash_position"]["gl_balance"] == -100.0
    assert any(a["code"] == "NEGATIVE_CASH" and a["severity"] == "critical" for a in r["alerts"])


def test_w11_unapplied_cash_is_not_double_counted(db, sc):
    """500 received but unapplied: it is in the bank AND still inside the 1050 invoice. Count it once."""
    sales_invoice(db, sc, total=1050.0, due_in_days=5)
    post_unallocated_receipt(db, tenant_id=sc.tenant, company_id=sc.company, customer_id=sc.customer_id,
                             amount=500.0, payment_date=TODAY, bank_account_code="1002", reference=f"R-{sc.tenant}")
    r = wc(db, sc)
    assert r["cash_position"]["gl_balance"] == 500.0
    assert r["ar"]["total"] == 1050.0 and r["ar"]["unapplied_cash"] == 500.0 and r["ar"]["net_total"] == 550.0
    assert r["current_assets"] == 1050.0            # 550 net AR + 500 cash (not 1550)
    final = r["forecast_13w"][12]["closing_cash"]
    assert final == 1050.0                           # 500 + 1050 collected - 500 already received
    assert any(i["source_type"] == "UNAPPLIED_RECEIPT" for i in r["forecast_13w"][0]["inflow_items"])


def test_w12_net_working_capital_and_ratio(db, sc):
    fund_bank(db, sc, 1000.0)
    sales_invoice(db, sc, total=2000.0)
    purchase_invoice(db, sc, total=1500.0)
    r = wc(db, sc)
    assert (r["current_assets"], r["current_liabilities"], r["net_working_capital"]) == (3000.0, 1500.0, 1500.0)
    assert r["nwc_ratio"] == 2.0


def test_w13_company_and_tenant_isolation(db, sc):
    sales_invoice(db, sc, total=1050.0)
    other = new_scope(db, with_ap=True)
    sales_invoice(db, other, total=9999.0)
    purchase_invoice(db, other, total=8888.0)
    fund_bank(db, other, 7777.0)
    r = wc(db, sc)
    assert r["ar"]["total"] == 1050.0 and r["ap"]["total"] == 0.0 and r["cash_position"]["gl_balance"] == 0.0


def test_w14_no_data_reports_no_live_data(db, sc):
    r = wc(db, sc)
    assert r["data_quality"]["has_live_data"] is False
    assert r["net_working_capital"] == 0.0 and r["cash_runway_weeks"] is None


def test_w15_negative_cash_today_means_no_runway(db, sc):
    fund_bank(db, sc, -500.0)
    r = wc(db, sc)
    assert r["cash_runway_weeks"] == 0
    message = next(a["message"] for a in r["alerts"] if a["code"] == "LOW_RUNWAY")
    assert message.startswith("No cash runway")


def test_w16_future_month_entries_are_not_cash_today(db, sc):
    fund_bank(db, sc, 1000.0)
    post_je(db, sc, [("1002", 777.0, 0.0), ("5001", 0.0, 777.0)], on=TODAY + timedelta(days=62))
    assert wc(db, sc)["cash_position"]["gl_balance"] == 1000.0


def test_w17_works_without_cash_allocation_table_when_no_receipts(db, sc, monkeypatch):
    """Production has no uae_cash_allocations until migration 038."""
    sales_invoice(db, sc, total=1050.0)
    real_query = db.query

    def query(*entities, **kw):
        assert "uae_cash_allocations" not in " ".join(str(e) for e in entities), "allocation table queried"
        return real_query(*entities, **kw)

    monkeypatch.setattr(db, "query", query)
    r = wc(db, sc)
    assert r["ar"]["total"] == 1050.0 and r["ar"]["unapplied_cash"] == 0.0
