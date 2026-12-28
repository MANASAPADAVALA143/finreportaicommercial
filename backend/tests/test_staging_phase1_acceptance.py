"""Phase 1 staging acceptance: AP payment runs, bank reconciliation, AR cash matching, dunning and
the integrated AP + AR + Working Capital + CFO flow. Real PostgreSQL (55434 only), isolated synthetic
companies. The AP InvoiceFlow store (Supabase) is an in-memory stand-in: no external service is called."""
from __future__ import annotations

import csv
import io
import uuid
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest

from tests._staging_pg import SessionFactory, TODAY, new_scope, post_je, purchase_invoice, sales_invoice
from app.api.routes import uae_ar_routes as ar_routes
from app.models.uae_accounting_full import (
    UAEBankAccount, UAEBankStatement, UAEBankStatementLine, UAECustomer, UAEJournalEntry, UAEJournalLine,
    UAESalesInvoice,
)
from app.models.uae_ap import UAEPurchaseInvoice
from app.services import ap_payment_run_service as runs
from app.services import dunning_service as dunning
from app.services import uae_bank_recon_service as recon
from app.services.ap_settlement_service import reconcile_ap_control
from app.services.ar_aging_service import compute_ar_aging
from app.services.ar_cash_application_service import apply_cash, post_unallocated_receipt
from app.services.ar_control_recon_service import reconcile_ar_control
from app.services.cfo_live_statements_service import build_cfo_kpis, build_live_financial_statements
from app.services.payment_prediction_service import predict_payments
from app.services.working_capital_service import build_working_capital


# ── In-memory Supabase stand-in ──────────────────────────────────────────────

class _Query:
    def __init__(self, store, table):
        self.store, self.table, self.filters, self.payload, self.n = store, table, [], None, None

    def select(self, *_a, **_k): return self
    def order(self, *_a, **_k): return self
    def range(self, *_a, **_k): return self
    def update(self, payload): self.payload = payload; return self
    def eq(self, col, val): self.filters.append((col, val)); return self
    def limit(self, n): self.n = n; return self

    def execute(self):
        if self.payload is not None and self.store.fail_updates:
            raise RuntimeError("simulated Supabase outage")
        rows = [r for r in self.store.tables.get(self.table, []) if all(r.get(c) == v for c, v in self.filters)]
        if self.payload is not None:
            for r in rows:
                r.update(self.payload)
        return SimpleNamespace(data=[dict(r) for r in (rows[: self.n] if self.n else rows)])


class FakeSupabase:
    def __init__(self):
        self.tables, self.fail_updates = {"companies": [], "invoices": []}, False

    def table(self, name): return _Query(self, name)

    def invoice(self, iid):
        return next(r for r in self.tables["invoices"] if r["id"] == iid)


@pytest.fixture
def db():
    s = SessionFactory()
    yield s
    s.rollback()
    s.close()


@pytest.fixture
def sb(monkeypatch):
    fake = FakeSupabase()
    monkeypatch.setattr("app.core.supabase.get_supabase", lambda: fake)
    monkeypatch.setattr("app.services.gulftax_sync_service._fetch_invoice",
                        lambda iid: next((dict(r) for r in fake.tables["invoices"] if r["id"] == iid), None))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    return fake


@pytest.fixture
def sc(db, sb):
    s = new_scope(db, with_ap=True)
    sb.tables["companies"].append({"id": s.company, "workspace_id": s.tenant})
    return s


def ap_bill(db, sc, sb, total=1050.0, due_in_days=-3, outstanding=None):
    """Approved InvoiceFlow bill + supporting purchase invoice + posted AP recognition journal."""
    pi = purchase_invoice(db, sc, total=total, due_in_days=due_in_days, outstanding=outstanding)
    iid = str(uuid.uuid4())
    net = round(total / 1.05, 2)
    vat = round(total - net, 2)
    sb.tables["invoices"].append({
        "id": iid, "invoice_number": pi.invoice_number, "vendor_name": "STAGING AP Vendor", "total_amount": total,
        "vat_amount": vat, "net_amount": net, "invoice_date": str(TODAY), "due_date": str(pi.due_date),
        "payment_status": "unpaid" if outstanding is None else "partial", "status": "Approved",
        "company_id": sc.company, "workspace_id": sc.tenant, "currency": "AED", "je_posted": True,
    })
    post_je(db, sc, [("7101", net, 0.0), ("1110", vat, 0.0), ("3001", 0.0, total)], source="AP_INVOICE", reference=iid)
    if outstanding is not None and outstanding < total:
        part = round(total - outstanding, 2)
        post_je(db, sc, [("3001", part, 0.0), ("1002", 0.0, part)], source="AP_SETTLEMENT", reference=f"{iid}|earlier")
    return iid, pi


def make_run(db, sc, ids, by="maker@test.invalid"):
    return runs.create_payment_run(db, workspace_id=sc.tenant, company_id=sc.company, invoice_ids=ids, created_by=by,
                                   payment_date=TODAY)


def approved_run(db, sc, ids):
    run = runs.submit_run(db, make_run(db, sc, ids))
    return runs.approve_run(db, run, approved_by="checker@test.invalid")


def gl_net(db, sc, code):
    rows = (db.query(UAEJournalLine).join(UAEJournalEntry)
            .filter(UAEJournalEntry.tenant_id == sc.tenant, UAEJournalEntry.company_id == sc.company,
                    UAEJournalEntry.status == "posted", UAEJournalLine.account_code == code))
    return round(sum(float(r.debit or 0) - float(r.credit or 0) for r in rows), 2)


def settlement_count(db, sc):
    return db.query(UAEJournalEntry).filter_by(tenant_id=sc.tenant, source="AP_SETTLEMENT", status="posted").count()


# ── AP payment runs ──────────────────────────────────────────────────────────

def test_p01_full_payment_run_lifecycle_settles_gl_and_store(db, sc, sb):
    a, pa = ap_bill(db, sc, sb, 1050.0)
    b, pb = ap_bill(db, sc, sb, 2100.0)
    run = make_run(db, sc, [a, b])
    assert float(run.total_gross_aed) == 3150.0 and run.status == "draft"
    with pytest.raises(ValueError):
        runs.execute_run(db, run)                                     # not approved
    runs.submit_run(db, run)
    with pytest.raises(ValueError, match="Maker-checker"):
        runs.approve_run(db, run, approved_by="MAKER@test.invalid")
    runs.approve_run(db, run, approved_by="checker@test.invalid")
    runs.execute_run(db, run)
    assert run.status == "executed"
    db.refresh(pa); db.refresh(pb)
    assert float(pa.outstanding) == float(pb.outstanding) == 0.0
    assert gl_net(db, sc, "3001") == 0.0 and gl_net(db, sc, "1002") == -3150.0
    assert sb.invoice(a)["payment_status"] == sb.invoice(b)["payment_status"] == "paid"
    ctl = reconcile_ap_control(db, tenant_id=sc.tenant, company_id=sc.company)
    assert ctl["ok"] and ctl["difference"] == 0.0
    rows = list(csv.DictReader(io.StringIO(runs.build_bank_file_csv(db, run))))
    assert sum(float(r["amount"]) for r in rows) == 3150.0


def test_p02_executed_run_cannot_execute_again(db, sc, sb):
    a, _ = ap_bill(db, sc, sb)
    run = approved_run(db, sc, [a])
    runs.execute_run(db, run)
    with pytest.raises(ValueError):
        runs.execute_run(db, run)
    assert settlement_count(db, sc) == 1


def test_p03_repeated_invoice_id_is_counted_once(db, sc, sb):
    a, _ = ap_bill(db, sc, sb, 1050.0)
    run = make_run(db, sc, [a, a])
    assert float(run.total_gross_aed) == 1050.0 and run.total_invoices == 1


def test_p04_invoice_in_an_open_run_cannot_join_another(db, sc, sb):
    """Otherwise both approved runs export a bank file and the supplier is paid twice."""
    a, _ = ap_bill(db, sc, sb)
    first = make_run(db, sc, [a])
    with pytest.raises(ValueError, match="already"):
        make_run(db, sc, [a])
    runs.cancel_run(db, first)
    assert make_run(db, sc, [a]).status == "draft"                     # free again once cancelled


def test_p05_partly_paid_invoice_is_paid_only_what_is_outstanding(db, sc, sb):
    a, _ = ap_bill(db, sc, sb, 1050.0, outstanding=400.0)
    run = approved_run(db, sc, [a])
    assert float(run.total_gross_aed) == 400.0
    row = next(csv.DictReader(io.StringIO(runs.build_bank_file_csv(db, run))))
    assert float(row["amount"]) == 400.0
    runs.execute_run(db, run)
    assert gl_net(db, sc, "3001") == 0.0


def test_p06_store_outage_leaves_run_sync_pending_and_retry_posts_nothing_new(db, sc, sb):
    a, _ = ap_bill(db, sc, sb)
    run = approved_run(db, sc, [a])
    sb.fail_updates = True
    runs.execute_run(db, run)
    assert run.status == "executed_sync_pending" and settlement_count(db, sc) == 1
    sb.fail_updates = False
    runs.retry_supabase_sync(db, run)
    assert run.status == "executed" and settlement_count(db, sc) == 1
    assert sb.invoice(a)["payment_status"] == "paid"


def test_p07_other_workspace_cannot_use_the_company_or_see_the_run(db, sc, sb):
    a, _ = ap_bill(db, sc, sb)
    run = make_run(db, sc, [a])
    with pytest.raises(ValueError, match="WORKSPACE_MISMATCH"):
        runs.create_payment_run(db, workspace_id="OTHER", company_id=sc.company, invoice_ids=[a], created_by="x")
    assert runs.get_run(db, run_id=run.id, workspace_id="OTHER") is None


# ── Bank reconciliation ──────────────────────────────────────────────────────

def statement(db, sc, rows, company=None):
    acct = UAEBankAccount(tenant_id=sc.tenant, company_id=company or sc.company, bank_name="ENBD",
                          account_number=uuid.uuid4().hex[:10], currency="AED", is_active=True)
    db.add(acct)
    db.flush()
    st = UAEBankStatement(tenant_id=sc.tenant, bank_account_id=acct.id, statement_date=TODAY, opening_balance=0,
                          closing_balance=0, status="pending")
    db.add(st)
    db.flush()
    lines = []
    for amount, ref, desc, offset in rows:
        ln = UAEBankStatementLine(statement_id=st.id, transaction_date=TODAY + timedelta(days=offset), description=desc,
                                  reference=ref, debit=max(-amount, 0), credit=max(amount, 0), match_status="unmatched")
        db.add(ln)
        db.flush()
        lines.append(ln)
    db.commit()
    return st, lines


def bank_line_id(db, je):
    return next(l.id for l in je.lines if l.account_code == "1002")


def test_b01_payment_run_and_receipt_match_the_statement(db, sc, sb):
    a, _ = ap_bill(db, sc, sb, 1050.0)
    runs.execute_run(db, approved_run(db, sc, [a]))
    post_unallocated_receipt(db, tenant_id=sc.tenant, company_id=sc.company, customer_id=sc.customer_id, amount=2100,
                             payment_date=TODAY, bank_account_code="1002", reference="RCPT-1")
    st, _ = statement(db, sc, [(-1050.0, "", "SUPPLIER PAYMENT", 0), (2100.0, "", "CUSTOMER", 0), (-25.0, "", "BANK FEE", 0)])
    r = recon.run_reconciliation(sc.tenant, st.id, db, use_ai=False)
    assert (r["exact"] + r["fuzzy"], r["unmatched"]) == (2, 1)
    s = recon.get_reconciliation_summary(sc.tenant, st.id, db)
    assert [l["amount"] for l in s["unmatched_lines"]] == [-25.0]
    again = recon.run_reconciliation(sc.tenant, st.id, db, use_ai=False)
    assert again["total"] == 1                                         # matched lines are not re-matched


def test_b02_date_only_match_never_steals_another_lines_exact_reference(db, sc, sb):
    x = post_je(db, sc, [("1002", 500.0, 0.0), ("5001", 0.0, 500.0)], reference="REF-X")
    y = post_je(db, sc, [("1002", 500.0, 0.0), ("5001", 0.0, 500.0)], reference="REF-Y")
    want = {"REF-X": bank_line_id(db, x), "REF-Y": bank_line_id(db, y)}
    for vague_first, exact_ref in ((True, "REF-X"), (True, "REF-Y")):
        st, (vague, exact) = statement(db, sc, [(500.0, "", "DEPOSIT", 0), (500.0, exact_ref, "DEPOSIT", 0)])
        recon.run_reconciliation(sc.tenant, st.id, db, use_ai=False)
        db.refresh(exact)
        assert exact.matched_journal_line_id == want[exact_ref]
        for ln in (vague, exact):
            ln.matched_journal_line_id, ln.match_status = None, "unmatched"
        db.commit()


def test_b03_ai_match_is_a_suggestion_for_review_never_a_match(db, sc, sb, monkeypatch):
    je = post_je(db, sc, [("1002", 1000.0, 0.0), ("5001", 0.0, 1000.0)], reference="AI-1")
    st, (ln,) = statement(db, sc, [(990.0, "", "ACME LESS CHARGES", 0)])
    monkeypatch.setattr(recon, "_ai_match", lambda bl, entries, used: next(e for e in entries if e["je_id"] == je.id))
    r = recon.run_reconciliation(sc.tenant, st.id, db, use_ai=True)
    db.refresh(ln)
    assert ln.match_status == "suggested" and ln.matched_journal_line_id is None
    assert r["ai"] == 1 and st.status != "reconciled"
    s = recon.get_reconciliation_summary(sc.tenant, st.id, db)
    assert s["matched"] == 0 and s["unmatched"] == 1


def test_b04_ledger_lines_of_another_company_are_never_candidates(db, sc, sb):
    other = new_scope(db, with_ap=True)
    other.tenant = sc.tenant                                           # same workspace, different company
    post_je(db, other, [("1002", 777.0, 0.0), ("5001", 0.0, 777.0)])
    st, _ = statement(db, sc, [(777.0, "", "DEPOSIT", 0)])
    assert recon.run_reconciliation(sc.tenant, st.id, db, use_ai=False)["unmatched"] == 1


# ── AR cash matching ─────────────────────────────────────────────────────────

def auto_match(db, sc, monkeypatch):
    monkeypatch.setattr(ar_routes, "_ws", lambda *_a, **_k: sc.tenant)
    return ar_routes.auto_match_payment(ar_routes.AutoMatchIn(company_id=sc.company, workspace_id=sc.tenant), None, db)


def test_m01_posted_invoice_is_offered_for_matching(db, sc, sb, monkeypatch):
    inv = sales_invoice(db, sc, total=1050.0, status="posted")
    statement(db, sc, [(1050.0, inv.invoice_number, inv.invoice_number, 0)])
    r = auto_match(db, sc, monkeypatch)
    assert [m["invoice_id"] for m in r["matched"]] == [inv.id]


def test_m02_auto_match_never_marks_a_bank_line_reconciled_without_a_ledger_entry(db, sc, sb, monkeypatch):
    inv = sales_invoice(db, sc, total=1050.0, status="sent")
    st, (ln,) = statement(db, sc, [(1050.0, inv.invoice_number, "TRANSFER", 0)])
    auto_match(db, sc, monkeypatch)
    db.refresh(ln)
    assert ln.match_status != "matched"
    # once the receipt is posted, reconciliation links the line to the ledger
    post_unallocated_receipt(db, tenant_id=sc.tenant, company_id=sc.company, customer_id=sc.customer_id, amount=1050,
                             payment_date=TODAY, bank_account_code="1002", reference="RCPT-M02")
    recon.run_reconciliation(sc.tenant, st.id, db, use_ai=False)
    db.refresh(ln)
    assert ln.match_status == "matched" and ln.matched_journal_line_id


def test_m03_other_companys_bank_lines_are_untouched(db, sc, sb, monkeypatch):
    sales_invoice(db, sc, total=1050.0, status="sent")
    other = new_scope(db, with_ap=True)
    _, (ln,) = statement(db, sc, [(1050.0, "", "TRANSFER", 0)], company=other.company)
    r = auto_match(db, sc, monkeypatch)
    db.refresh(ln)
    assert r["matched"] == [] and ln.match_status == "unmatched"


# ── Dunning, ageing and collection forecast ──────────────────────────────────

@pytest.fixture
def outbox(monkeypatch):
    sent = []
    monkeypatch.setattr(dunning, "send_notification", lambda to, subject, body, *a, **k: sent.append((to, subject, body)) or True)
    return sent


def test_d01_posted_overdue_invoice_is_chased(db, sc, sb, outbox):
    sales_invoice(db, sc, total=1050.0, status="posted", due_in_days=-20)
    assert dunning.run_dunning(db, sc.tenant, sc.company)["sent_count"] == 1


def test_d02_rerun_does_not_send_the_same_reminder_again(db, sc, sb, outbox):
    sales_invoice(db, sc, total=1050.0, status="overdue", due_in_days=-20)
    dunning.run_dunning(db, sc.tenant, sc.company)
    second = dunning.run_dunning(db, sc.tenant, sc.company)
    assert len(outbox) == 1 and second["skipped"][0]["reason"] == "recently_reminded"


def test_d03_escalation_to_a_higher_level_is_still_sent(db, sc, sb, outbox):
    sales_invoice(db, sc, total=1050.0, status="overdue", due_in_days=-15)
    dunning.run_dunning(db, sc.tenant, sc.company)
    dunning.run_dunning(db, sc.tenant, sc.company, as_of=TODAY + timedelta(days=1))
    assert len(outbox) == 2


def test_d04_no_placeholder_payment_link_reaches_a_customer(db, sc, sb, outbox, monkeypatch):
    monkeypatch.delenv("AR_PAYMENT_LINK_BASE", raising=False)
    sales_invoice(db, sc, total=1050.0, status="overdue", due_in_days=-45)
    dunning.run_dunning(db, sc.tenant, sc.company)
    assert "example.com" not in outbox[0][2]


def test_d05_unapproved_drafts_are_not_receivables(db, sc, sb, outbox):
    sales_invoice(db, sc, total=1050.0, status="posted", due_in_days=-20)
    sales_invoice(db, sc, total=9999.0, status="draft", due_in_days=-20, posted=False)
    assert compute_ar_aging(db, sc.tenant, sc.company)["total_outstanding"] == 1050.0
    assert [p["total_aed"] for p in predict_payments(db, sc.tenant, sc.company)["predictions"]] == [1050.0]
    assert dunning.run_dunning(db, sc.tenant, sc.company)["sent_count"] == 1


# ── Integrated flow across the four modules ──────────────────────────────────

def test_i01_ap_ar_working_capital_and_cfo_agree(db, sc, sb):
    post_je(db, sc, [("1002", 50000.0, 0.0), ("5001", 0.0, 50000.0)], description="STAGING capital")
    inv1 = sales_invoice(db, sc, total=10500.0, status="posted", due_in_days=-10)
    sales_invoice(db, sc, total=2100.0, status="posted", due_in_days=20)
    paid, _ = ap_bill(db, sc, sb, 5250.0)
    ap_bill(db, sc, sb, 1050.0, due_in_days=15)
    runs.execute_run(db, approved_run(db, sc, [paid]))
    rc = post_unallocated_receipt(db, tenant_id=sc.tenant, company_id=sc.company, customer_id=sc.customer_id,
                                  amount=6000, payment_date=TODAY, bank_account_code="1002", reference="RCPT-I01")
    apply_cash(db, tenant_id=sc.tenant, company_id=sc.company, receipt_je_id=rc["receipt_je_id"],
               allocations=[{"invoice_id": inv1.id, "amount": 6000}], allocation_date=TODAY)
    st, _ = statement(db, sc, [(50000.0, "", "CAPITAL", 0), (-5250.0, "", "SUPPLIER", 0), (6000.0, "", "CUSTOMER", 0)])
    assert recon.run_reconciliation(sc.tenant, st.id, db, use_ai=False)["unmatched"] == 0

    ar = reconcile_ar_control(db, tenant_id=sc.tenant, company_id=sc.company)
    ap = reconcile_ap_control(db, tenant_id=sc.tenant, company_id=sc.company)
    assert ar["difference"] == 0.0 and ap["difference"] == 0.0 and ap["ok"]
    wc = build_working_capital(db, tenant_id=sc.tenant, company_id=sc.company)
    cash = gl_net(db, sc, "1002")
    assert cash == 50750.0 == wc["cash_position"]["gl_balance"]
    assert wc["ar"]["total"] == ar["gl_1100"] == compute_ar_aging(db, sc.tenant, sc.company)["total_outstanding"] == 6600.0
    assert wc["ap"]["total"] == ap["gl_balance_3001"] == 1050.0
    fs = build_live_financial_statements(db, tenant_id=sc.tenant, company_id=sc.company, period=TODAY.strftime("%Y-%m"))
    k = build_cfo_kpis(db, tenant_id=sc.tenant, company_id=sc.company, period=TODAY.strftime("%Y-%m"))
    assert fs["trial_balance"]["balanced"]
    assert k["total_assets"] == fs["balance_sheet"]["total_assets"] == round(k["total_liabilities"] + k["total_equity"], 2)
    assert k["net_profit"] == 6000.0                                    # 12,000 revenue less 6,000 expense, net of VAT
