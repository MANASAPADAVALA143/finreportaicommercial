"""Gnanova Finance Demo LLC — real PostgreSQL acceptance (55434 only).

Proves the demo is ONE ledger read by all four modules (AP, AR, Working Capital, CFO statements),
not four unrelated dashboards. Every owner/workspace here is STAGING-labelled and cleaned up.
"""
from __future__ import annotations

import logging
import uuid
from datetime import date

import pytest
from sqlalchemy import text

from tests._staging_pg import SessionFactory  # noqa: E402  (hard-guards host:port/db)
from app.models.client_data import ApCompany  # noqa: E402
from app.models.uae_accounting_full import UAERecurringInvoice  # noqa: E402
from app.models.users import Company, RbacUser, UserRole  # noqa: E402
from app.models.workspace import Workspace  # noqa: E402
from app.services import demo_company_seed_service as demo  # noqa: E402
from app.services.ar_control_recon_service import reconcile_ar_control  # noqa: E402
from app.services.cfo_live_statements_service import (  # noqa: E402
    build_budget_vs_actual, build_live_financial_statements,
)
from app.services.working_capital_service import build_working_capital  # noqa: E402

logging.disable(logging.CRITICAL)   # Supabase-not-configured noise from untouched real-service paths

from app.core.config import settings  # noqa: E402

if (settings.SUPABASE_URL or "").strip():
    pytest.skip("Supabase is configured here; these tests must run with no real Supabase reachable.",
                allow_module_level=True)


def _make_owner(db) -> str:
    co = Company(id=uuid.uuid4(), name="STAGING-DEMO-RBAC-CO")
    db.add(co)
    db.flush()
    u = RbacUser(id=uuid.uuid4(), company_id=co.id, name="STAGING Demo Owner",
                 email=f"staging-demo-{uuid.uuid4().hex[:8]}@test.invalid", password_hash="x", role=UserRole.cfo)
    db.add(u)
    db.commit()
    return str(u.id)


@pytest.fixture(scope="module")
def seeded():
    db = SessionFactory()
    owner = _make_owner(db)
    result = demo.seed_demo_company(db, owner_user_id=owner)
    ctx = {"db": db, "owner": owner, "ws": result["workspace_id"], "co": result["company_id"], "result": result}
    db.commit()
    yield ctx
    demo.delete_demo_workspace(db, owner_user_id=owner)
    db.close()


@pytest.fixture(autouse=True)
def _release_read_locks(request):
    """The AP posting service runs an ALTER TABLE (exclusive lock) on every post, so an idle
    open read transaction on the shared module session would block later seeds forever."""
    if "seeded" in request.fixturenames:
        ctx = request.getfixturevalue("seeded")
        yield
        ctx["db"].commit()
    else:
        yield


def q(db, sql, **p):
    return db.execute(text(sql), p).scalar()


def gl_balance(db, ws, code, *, debit_normal=True):
    d = q(db, "SELECT COALESCE(SUM(l.debit),0) - COALESCE(SUM(l.credit),0) FROM uae_journal_lines l "
              "JOIN uae_journal_entries e ON e.id = l.journal_entry_id "
              "WHERE e.tenant_id = :t AND e.status = 'posted' AND l.account_code = :c", t=ws, c=code)
    return round(float(d) if debit_normal else -float(d), 2)


# ── D01 structure & labelling ────────────────────────────────────────────────

def test_d01_creates_one_labelled_workspace_owned_by_caller(seeded):
    db, ws = seeded["db"], seeded["ws"]
    w = db.get(Workspace, ws)
    assert w.industry_label == "DEMO" and w.name.endswith("(DEMO)") and w.name == demo.DEMO_NAME
    assert q(db, "SELECT count(*) FROM workspace_members WHERE workspace_id=:w AND user_id=:u",
             w=ws, u=seeded["owner"]) == 1
    assert db.get(ApCompany, seeded["co"]).tenant_id == ws
    assert seeded["result"]["created"] is True
    c = seeded["result"]["counts"]
    assert (c["ar_invoices"], c["ap_bills"], c["ap_payments"], c["budget_lines"]) == (12, 12, 6, 7)


def test_d02_every_record_is_demo_referenced(seeded):
    db, ws = seeded["db"], seeded["ws"]
    manual = q(db, "SELECT count(*) FROM uae_journal_entries WHERE tenant_id=:t AND source='manual' "
                   "AND reference NOT LIKE 'DEMO-%'", t=ws)
    assert manual == 0
    assert q(db, "SELECT count(*) FROM uae_journal_entries WHERE tenant_id=:t AND description LIKE '[DEMO]%'", t=ws) == 32
    assert q(db, "SELECT count(*) FROM fpa_master_data WHERE company_id=:c AND notes='DEMO budget'", c=seeded["co"]) == 7


# ── D03 accounting integrity ─────────────────────────────────────────────────

def test_d03_every_journal_is_balanced_and_posted(seeded):
    db, ws = seeded["db"], seeded["ws"]
    bad = q(db, "SELECT count(*) FROM (SELECT e.id FROM uae_journal_entries e JOIN uae_journal_lines l "
                "ON l.journal_entry_id = e.id WHERE e.tenant_id=:t GROUP BY e.id "
                "HAVING ROUND(SUM(l.debit) - SUM(l.credit), 2) <> 0) x", t=ws)
    assert bad == 0
    assert q(db, "SELECT count(*) FROM uae_journal_entries WHERE tenant_id=:t AND status <> 'posted'", t=ws) == 0
    assert q(db, "SELECT count(*) FROM uae_journal_entries WHERE tenant_id=:t", t=ws) == 69


def test_d04_flows_used_the_application_services_not_inserted_rows(seeded):
    db, ws = seeded["db"], seeded["ws"]
    src = dict(db.execute(text("SELECT source, count(*) FROM uae_journal_entries WHERE tenant_id=:t GROUP BY source"),
                          {"t": ws}).all())
    assert src.get("AP_INVOICE") == 12 and src.get("AP_SETTLEMENT") == 6            # AP posting + settlement services
    assert src.get("AR_CASH_APP") == 1                                              # unallocated receipt service
    assert sum(v for k, v in src.items() if k.lower().startswith("ar_") and k != "AR_CASH_APP") >= 18
    assert q(db, "SELECT count(*) FROM uae_cash_allocations WHERE tenant_id=:t", t=ws) == 1   # apply_cash
    # every sales invoice was posted by the AR service (has its GL journal) and e-invoice record exists
    assert q(db, "SELECT count(*) FROM uae_sales_invoices WHERE tenant_id=:t AND journal_entry_id IS NOT NULL", t=ws) == 12


# ── D05 AR ───────────────────────────────────────────────────────────────────

def test_d05_ar_control_reconciles_to_the_penny(seeded):
    db = seeded["db"]
    r = reconcile_ar_control(db, tenant_id=seeded["ws"], company_id=seeded["co"])
    assert r["difference"] == 0.0
    assert round(r["subledger_total"] - r["unapplied_cash"], 2) == r["gl_1100"] == r["expected_gl_1100"]
    codes = [e["code"] for e in r["exceptions"]]
    assert codes == ["UNAPPLIED_RECEIPTS"] and r["unapplied_cash"] == 12000.0      # the one deliberate, explained item
    m = r["metadata"]
    assert (m["unposted_count"], m["partial_post_count"], m["orphan_gl_count"]) == (0, 0, 0)


# ── D06 cross-module consistency ─────────────────────────────────────────────

def test_d06_working_capital_agrees_with_the_ledger(seeded):
    db, ws, co = seeded["db"], seeded["ws"], seeded["co"]
    wc = build_working_capital(db, tenant_id=ws, company_id=co)
    rec = reconcile_ar_control(db, tenant_id=ws, company_id=co)
    assert wc["ar"]["total"] == rec["subledger_total"]                              # AR module == AR recon
    assert wc["ar"]["net_total"] == gl_balance(db, ws, "1100")                       # net AR == GL control account
    assert wc["ap"]["total"] == gl_balance(db, ws, "3001", debit_normal=False)       # AP subledger == GL payables
    gl_cash = round(sum(gl_balance(db, ws, c) for c in ("1001", "1002", "1003", "1004", "1014")), 2)
    assert wc["cash_position"]["gl_balance"] == gl_cash
    assert wc["data_quality"]["has_live_data"] is True
    f = wc["forecast_13w"]
    assert round(sum(w["inflow"] for w in f), 2) == wc["ar"]["net_total"]            # every open AR counted once, unapplied cash netted
    assert round(sum(w["outflow"] for w in f), 2) == wc["ap"]["total"]
    assert f[12]["closing_cash"] == round(gl_cash + wc["ar"]["net_total"] - wc["ap"]["total"], 2)


def test_d07_statements_balance_and_reconcile(seeded):
    db, ws, co = seeded["db"], seeded["ws"], seeded["co"]
    fs = build_live_financial_statements(db, tenant_id=ws, company_id=co)
    assert fs["trial_balance"]["balanced"] is True
    assert fs["trial_balance"]["total_debit"] == fs["trial_balance"]["total_credit"]
    bs = fs["balance_sheet"]
    assert bs["total_assets"] == bs["total_liabilities_and_equity"] and bs["unmapped_balance"] == 0.0
    cf = fs["cash_flow"]
    assert cf["reconciles_to_gl_cash"] is True and cf["closing_cash"] == cf["gl_closing_cash"]
    wc = build_working_capital(db, tenant_id=ws, company_id=co)
    assert cf["closing_cash"] == wc["cash_position"]["gl_balance"]                  # CFO cash == Working Capital cash
    assert bs["total_current_liabilities"] == round(
        gl_balance(db, ws, "3001", debit_normal=False) + gl_balance(db, ws, "3010", debit_normal=False), 2)
    assert fs["data_quality"]["has_live_data"] is True


def test_d08_budget_lines_match_the_ledger(seeded):
    db, ws, co = seeded["db"], seeded["ws"], seeded["co"]
    bva = build_budget_vs_actual(db, tenant_id=ws, company_id=co)
    fs = build_live_financial_statements(db, tenant_id=ws, company_id=co)
    lines = bva["budget_lines"]
    assert bva["has_budget"] and len(lines) == 7
    assert all(l["gl_matched"] and l["budget_set"] and l["actual"] is not None for l in lines)
    rev = next(l for l in lines if l["account_code"] == "6001")
    assert rev["actual"] == fs["income_statement"]["revenue"]                       # BvA actual == P&L revenue
    for l in lines:                                                                 # arithmetic is exact
        assert l["variance"] == round(l["actual"] - l["budget"], 2)


def test_d09_dashboard_kpis_use_the_same_figures(seeded):
    from app.services.workspace_service import get_workspace_dashboard

    db, ws, co = seeded["db"], seeded["ws"], seeded["co"]
    dash = get_workspace_dashboard(db, ws)
    fs = build_live_financial_statements(db, tenant_id=ws, company_id=co)
    assert dash["journal_count"] == 69 and dash["customer_count"] == 4
    assert dash["open_ar"] == reconcile_ar_control(db, tenant_id=ws, company_id=co)["subledger_total"]
    assert dash["open_ap"] == gl_balance(db, ws, "3001", debit_normal=False)
    assert dash["cash_balance"] == fs["cash_flow"]["closing_cash"]
    assert dash["vat_payable"] == gl_balance(db, ws, "3010", debit_normal=False)


# ── D10 idempotency, isolation, deletion ─────────────────────────────────────

def test_d10_seeding_again_writes_nothing(seeded):
    db, ws = seeded["db"], seeded["ws"]
    before = {t: q(db, f"SELECT count(*) FROM {t} WHERE tenant_id=:t", t=ws)
              for t in ("uae_journal_entries", "uae_sales_invoices", "uae_purchase_invoices", "uae_customers")}
    again = demo.seed_demo_company(db, owner_user_id=seeded["owner"])
    assert again["created"] is False and again["workspace_id"] == ws
    after = {t: q(db, f"SELECT count(*) FROM {t} WHERE tenant_id=:t", t=ws) for t in before}
    assert before == after
    assert q(db, "SELECT count(*) FROM workspaces WHERE name=:n", n=demo.DEMO_NAME) >= 1


def test_d11_external_stand_ins_are_removed_and_never_leak(seeded, monkeypatch):
    """Stand-ins answer only for demo ids; every other caller is delegated; all are restored afterwards."""
    from app.services import ap_invoice_post_service as app_post
    from app.services import ap_settlement_service as st
    from app.services import gulftax_supabase as gts

    # sentinels replace the real Supabase-facing originals so this test can never reach a network
    monkeypatch.setattr(st, "fetch_supabase_invoice", lambda i: ("ORIGINAL", i))
    monkeypatch.setattr(st, "fetch_company_workspace_id", lambda c: ("ORIGINAL", c))
    monkeypatch.setattr(gts, "insert_vat_return_entry", lambda **kw: ("ORIGINAL", kw["workspace_id"]))
    monkeypatch.setattr(gts, "mark_invoice_je_posted", lambda i, r: ("ORIGINAL", i))
    monkeypatch.setattr(app_post, "_push_to_erp_if_configured", lambda *a: ("ORIGINAL", a[0]))
    originals = (st.fetch_supabase_invoice, st.fetch_company_workspace_id, gts.insert_vat_return_entry,
                 gts.mark_invoice_je_posted, app_post._push_to_erp_if_configured)
    ws, co = seeded["ws"], seeded["co"]

    with demo._isolated_external_calls(ws, co):
        # another tenant is delegated to the original, untouched
        assert st.fetch_supabase_invoice("REAL-INVOICE") == ("ORIGINAL", "REAL-INVOICE")
        assert st.fetch_company_workspace_id("real-company") == ("ORIGINAL", "real-company")
        assert gts.insert_vat_return_entry(workspace_id="real-ws") == ("ORIGINAL", "real-ws")
        assert gts.mark_invoice_je_posted("REAL-INVOICE", "JE-1") == ("ORIGINAL", "REAL-INVOICE")
        assert app_post._push_to_erp_if_configured("REAL-INVOICE", "N", "V") == ("ORIGINAL", "REAL-INVOICE")
        # the demo workspace is answered locally, never delegated
        assert st.fetch_company_workspace_id(co) == ws
        assert gts.insert_vat_return_entry(workspace_id=ws) is None
    assert (st.fetch_supabase_invoice, st.fetch_company_workspace_id, gts.insert_vat_return_entry,
            gts.mark_invoice_je_posted, app_post._push_to_erp_if_configured) == originals   # fully restored


def test_d12_other_workspaces_are_never_touched():
    db = SessionFactory()
    owner_a, owner_b = _make_owner(db), _make_owner(db)
    try:
        a = demo.seed_demo_company(db, owner_user_id=owner_a)
        snap = q(db, "SELECT count(*) FROM uae_journal_entries WHERE tenant_id=:t", t=a["workspace_id"])
        b = demo.seed_demo_company(db, owner_user_id=owner_b)                      # a second owner gets a separate demo
        assert a["workspace_id"] != b["workspace_id"] and a["company_id"] != b["company_id"]
        assert q(db, "SELECT count(*) FROM uae_journal_entries WHERE tenant_id=:t", t=a["workspace_id"]) == snap
        # no cross-tenant leakage in any module
        for who in (a, b):
            r = reconcile_ar_control(db, tenant_id=who["workspace_id"], company_id=who["company_id"])
            assert r["difference"] == 0.0 and r["subledger_total"] == 669500.0
        # deleting one demo leaves the other fully intact
        demo.delete_demo_workspace(db, owner_user_id=owner_a)
        assert q(db, "SELECT count(*) FROM uae_journal_entries WHERE tenant_id=:t", t=a["workspace_id"]) == 0
        assert q(db, "SELECT count(*) FROM uae_journal_entries WHERE tenant_id=:t", t=b["workspace_id"]) == snap
    finally:
        demo.delete_demo_workspace(db, owner_user_id=owner_a)
        demo.delete_demo_workspace(db, owner_user_id=owner_b)
        db.close()


def test_d13_delete_removes_everything_and_is_repeatable():
    db = SessionFactory()
    owner = _make_owner(db)
    try:
        r = demo.seed_demo_company(db, owner_user_id=owner)
        ws, co = r["workspace_id"], r["company_id"]
        out = demo.delete_demo_workspace(db, owner_user_id=owner)
        assert out["deleted"] is True and out["rows_removed"]["uae_journal_entries"] == 69
        for t, col in (("workspaces", "id"), ("workspace_members", "workspace_id"), ("uae_accounts", "tenant_id"),
                       ("uae_journal_entries", "tenant_id"), ("uae_sales_invoices", "tenant_id"),
                       ("uae_purchase_invoices", "tenant_id"), ("uae_cash_allocations", "tenant_id"),
                       ("fpa_master_data", "company_id")):
            val = co if col == "company_id" else ws
            assert q(db, f"SELECT count(*) FROM {t} WHERE {col}=:v", v=val) == 0, t
        assert demo.delete_demo_workspace(db, owner_user_id=owner)["deleted"] is False      # repeat is a no-op
        # and it can be recreated cleanly
        assert demo.seed_demo_company(db, owner_user_id=owner)["created"] is True
    finally:
        demo.delete_demo_workspace(db, owner_user_id=owner)
        db.close()


def test_d13b_delete_copes_with_what_a_user_added_in_the_demo():
    from app.services.credit_note_service import issue_credit_note

    db = SessionFactory()
    owner = _make_owner(db)
    try:
        r = demo.seed_demo_company(db, owner_user_id=owner)
        ws, co = r["workspace_id"], r["company_id"]
        invoice, customer = db.execute(text(
            "SELECT id, customer_id FROM uae_sales_invoices WHERE tenant_id=:t AND outstanding >= 10 LIMIT 1"),
            {"t": ws}).one()
        with demo._isolated_external_calls(ws, co):
            note = issue_credit_note(db, invoice, 10, "test", tenant_id=ws, company_id=co)
        assert note["ok"], note
        db.add(UAERecurringInvoice(tenant_id=ws, company_id=co, customer_id=customer, description="test",
                                   amount=10, recurrence_type="monthly", start_date=date(2026, 12, 1),
                                   next_due_date=date(2027, 1, 1)))
        db.commit()
        assert demo.delete_demo_workspace(db, owner_user_id=owner)["deleted"] is True
        for t in ("uae_credit_notes", "uae_recurring_invoices", "uae_sales_invoices", "uae_customers"):
            assert q(db, f"SELECT count(*) FROM {t} WHERE tenant_id=:v", v=ws) == 0, t
    finally:
        db.rollback()
        demo.delete_demo_workspace(db, owner_user_id=owner)
        db.close()


def test_d14_refuses_to_delete_or_overwrite_a_non_demo_workspace():
    db = SessionFactory()
    owner = _make_owner(db)
    ws_id = demo.demo_workspace_id(owner)
    try:
        db.add(Workspace(id=ws_id, name="Real Client LLC", legal_entity_name="Real Client LLC", country="UAE",
                         currency="AED", fiscal_year_start_month=1, fiscal_year_end_month=12))
        db.commit()
        with pytest.raises(demo.DemoSeedError):
            demo.delete_demo_workspace(db, owner_user_id=owner)
        with pytest.raises(demo.DemoSeedError):
            demo.seed_demo_company(db, owner_user_id=owner)
        assert db.get(Workspace, ws_id) is not None and db.get(Workspace, ws_id).name == "Real Client LLC"
    finally:
        db.rollback()
        db.execute(text("DELETE FROM workspaces WHERE id=:i"), {"i": ws_id})
        db.commit()
        db.close()


def test_d15_production_demo_guard_for_existing_workspaces_is_unchanged(monkeypatch):
    """The ABC seed (writes into a fixed, shared workspace) stays blocked in production."""
    from app.services import auth_service
    from app.services.workspace_service import seed_abc_trading_workspace

    monkeypatch.setattr(auth_service, "demo_seed_decision", lambda: (False, "ENVIRONMENT=production cannot invoke demo seeding"))
    db = SessionFactory()
    try:
        with pytest.raises(PermissionError, match="DEMO SEED BLOCKED"):
            seed_abc_trading_workspace(db, type("U", (), {"id": str(uuid.uuid4())})())
    finally:
        db.close()
