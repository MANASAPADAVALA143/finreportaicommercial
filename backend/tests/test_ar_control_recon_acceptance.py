"""AR Control Reconciliation — real PostgreSQL acceptance (55434 only, STAGING-ARS1- scopes)."""
from __future__ import annotations

import pytest

from tests._staging_pg import (  # noqa: E402
    SessionFactory, Scope, TODAY, new_scope, post_je, sales_invoice,
)
from app.services.ar_cash_application_service import apply_cash, post_unallocated_receipt  # noqa: E402
from app.services.ar_control_recon_service import reconcile_ar_control  # noqa: E402
from app.services.ar_receipt_service import record_ar_receipt  # noqa: E402
from app.services.credit_note_service import issue_credit_note  # noqa: E402
from app.services.uae_coa_service import seed_uae_chart_of_accounts  # noqa: E402


@pytest.fixture
def db():
    s = SessionFactory()
    yield s
    s.rollback()
    s.close()


@pytest.fixture
def sc(db) -> Scope:
    return new_scope(db)


def recon(db, sc):
    return reconcile_ar_control(db, tenant_id=sc.tenant, company_id=sc.company)


def codes(r):
    return {e["code"] for e in r["exceptions"]}


def test_r01_posted_invoices_reconcile_exactly(db, sc):
    sales_invoice(db, sc, total=1050.0)
    sales_invoice(db, sc, total=2100.0)
    r = recon(db, sc)
    assert r["gl_1100"] == 3150.0
    assert r["subledger_total"] == 3150.0
    assert r["difference"] == 0.0
    assert r["status"] == "RECONCILED" and r["exceptions"] == []


def test_r02_unposted_invoice_is_excluded_from_subledger_and_reported(db, sc):
    sales_invoice(db, sc, total=1050.0)
    unposted = sales_invoice(db, sc, total=500.0, posted=False)
    r = recon(db, sc)
    assert r["gl_1100"] == 1050.0
    assert r["subledger_total"] == 1050.0, "unposted invoice must not count in the GL-comparable subledger"
    assert r["difference"] == 0.0
    assert codes(r) == {"UNPOSTED_INVOICES"}
    ex = next(e for e in r["exceptions"] if e["code"] == "UNPOSTED_INVOICES")
    assert [i["invoice_id"] for i in ex["invoices"]] == [unposted.id]


def test_r03_full_receipt_allocation_clears_invoice_and_gl(db, sc):
    inv = sales_invoice(db, sc, total=1050.0)
    rc = post_unallocated_receipt(db, tenant_id=sc.tenant, company_id=sc.company, customer_id=sc.customer_id,
                                  amount=1050.0, payment_date=TODAY, bank_account_code="1002", reference=f"R-{sc.tenant}")
    apply_cash(db, tenant_id=sc.tenant, company_id=sc.company, receipt_je_id=rc["receipt_je_id"],
               allocations=[{"invoice_id": inv.id, "amount": 1050.0}], allocation_date=TODAY)
    r = recon(db, sc)
    assert (r["gl_1100"], r["subledger_total"], r["difference"]) == (0.0, 0.0, 0.0)
    assert r["status"] == "RECONCILED", r["exceptions"]


def test_r04_partial_payment_reconciles(db, sc):
    inv = sales_invoice(db, sc, total=1050.0)
    rc = post_unallocated_receipt(db, tenant_id=sc.tenant, company_id=sc.company, customer_id=sc.customer_id,
                                  amount=400.0, payment_date=TODAY, bank_account_code="1002", reference=f"R-{sc.tenant}")
    apply_cash(db, tenant_id=sc.tenant, company_id=sc.company, receipt_je_id=rc["receipt_je_id"],
               allocations=[{"invoice_id": inv.id, "amount": 400.0}], allocation_date=TODAY)
    r = recon(db, sc)
    assert (r["gl_1100"], r["subledger_total"], r["difference"]) == (650.0, 650.0, 0.0)
    assert r["status"] == "RECONCILED", r["exceptions"]


def test_r05_unapplied_cash_is_a_reconciling_item_not_a_difference(db, sc):
    sales_invoice(db, sc, total=1050.0)
    post_unallocated_receipt(db, tenant_id=sc.tenant, company_id=sc.company, customer_id=sc.customer_id,
                             amount=500.0, payment_date=TODAY, bank_account_code="1002", reference=f"R-{sc.tenant}")
    r = recon(db, sc)
    assert r["gl_1100"] == 550.0
    assert r["unapplied_receipts"]["total_unapplied"] == 500.0
    assert r["difference"] == 0.0, "GL 550 = invoices 1050 less unapplied cash 500"
    assert codes(r) == {"UNAPPLIED_RECEIPTS"}


def test_r06_direct_single_invoice_receipt_is_not_unapplied(db, sc):
    inv = sales_invoice(db, sc, total=1050.0)
    record_ar_receipt(db, tenant_id=sc.tenant, company_id=sc.company, invoice_id=inv.id,
                      amount_received=300.0, payment_date=TODAY, bank_account_code="1002", reference=f"D-{sc.tenant}")
    r = recon(db, sc)
    assert (r["gl_1100"], r["subledger_total"], r["difference"]) == (750.0, 750.0, 0.0)
    assert r["unapplied_receipts"]["count"] == 0
    assert r["status"] == "RECONCILED", r["exceptions"]


def test_r07_credit_note_reduces_both_sides(db):
    sc = new_scope(db, with_ap=True)  # credit notes resolve the AP company registry
    inv = sales_invoice(db, sc, total=1050.0)
    res = issue_credit_note(db, inv.id, 210.0, "STAGING price adjustment",
                            tenant_id=sc.tenant, company_id=sc.company, issued_date=TODAY)
    assert res.get("ok"), res
    r = recon(db, sc)
    assert (r["gl_1100"], r["subledger_total"], r["difference"]) == (840.0, 840.0, 0.0)
    assert "ORPHAN_GL" not in codes(r), "credit-note JE is a legitimate 1100 posting"
    assert r["status"] == "RECONCILED", r["exceptions"]


def test_r08_manual_journal_on_1100_is_orphan_and_creates_difference(db, sc):
    sales_invoice(db, sc, total=1050.0)
    post_je(db, sc, [("1100", 100.0, 0.0), ("6001", 0.0, 100.0)], source="manual")
    r = recon(db, sc)
    assert r["gl_1100"] == 1150.0 and r["difference"] == 100.0
    assert {"CONTROL_DIFF", "ORPHAN_GL"} <= codes(r)
    orphan = next(e for e in r["exceptions"] if e["code"] == "ORPHAN_GL")
    assert orphan["net_amount"] == 100.0


def test_r09_duplicate_invoice_journal_is_detected(db, sc):
    inv = sales_invoice(db, sc, total=1050.0)
    post_je(db, sc, [("1100", 1050.0, 0.0), ("6001", 0.0, 1000.0), ("3010", 0.0, 50.0)],
            source="ar_sales_invoice", description=f"DUPLICATE {inv.invoice_number}")
    r = recon(db, sc)
    assert r["difference"] == 1050.0
    assert {"CONTROL_DIFF", "ORPHAN_GL"} <= codes(r)


def test_r10_invoice_whose_journal_is_not_posted_is_flagged_and_excluded(db, sc):
    from app.models.uae_accounting_full import UAEJournalEntry
    inv = sales_invoice(db, sc, total=1050.0)
    je = db.get(UAEJournalEntry, inv.journal_entry_id)
    je.status = "draft"
    db.commit()
    r = recon(db, sc)
    assert r["gl_1100"] == 0.0 and r["subledger_total"] == 0.0 and r["difference"] == 0.0
    assert "PARTIAL_POST" in codes(r)


def test_r11_company_and_tenant_isolation(db, sc):
    sales_invoice(db, sc, total=1050.0)
    other_tenant = new_scope(db)
    sales_invoice(db, other_tenant, total=7777.0)
    sibling = Scope()
    sibling.tenant, sibling.customer_id = sc.tenant, sc.customer_id
    seed_uae_chart_of_accounts(sibling.tenant, db, company_id=sibling.company)
    db.commit()
    sales_invoice(db, sibling, total=999.0)

    r = recon(db, sc)
    assert (r["gl_1100"], r["subledger_total"], r["difference"]) == (1050.0, 1050.0, 0.0)
    r2 = reconcile_ar_control(db, tenant_id=sibling.tenant, company_id=sibling.company)
    assert (r2["gl_1100"], r2["subledger_total"]) == (999.0, 999.0)
    r3 = recon(db, other_tenant)
    assert r3["gl_1100"] == 7777.0


def test_r12_apply_cash_rejects_already_applied_direct_receipt(db, sc):
    """A single-invoice receipt (AR_RECEIPT) already reduced the invoice; re-allocating it would double count."""
    from app.services.ar_cash_application_service import CashApplicationError
    inv = sales_invoice(db, sc, total=1050.0)
    out = record_ar_receipt(db, tenant_id=sc.tenant, company_id=sc.company, invoice_id=inv.id,
                            amount_received=300.0, payment_date=TODAY, bank_account_code="1002", reference=f"D-{sc.tenant}")
    with pytest.raises(CashApplicationError):
        apply_cash(db, tenant_id=sc.tenant, company_id=sc.company, receipt_je_id=out["receipt_je_id"],
                   allocations=[{"invoice_id": inv.id, "amount": 300.0}], allocation_date=TODAY)
