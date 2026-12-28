"""An equal amount is not proof of who paid. Reminders, receipt matching, bank matching and forecasts (55434 only)."""
from __future__ import annotations

import uuid

import pytest

from tests._staging_pg import TODAY, SessionFactory, post_je, sales_invoice
from tests.test_staging_agent_framework import Script, calls, enable, go, pending, play, tool
from tests.test_staging_phase1_acceptance import auto_match, bank_line_id, db, outbox, sb, sc, statement  # noqa: F401
from app.models.uae_accounting_full import UAECustomer, UAESalesInvoice
from app.services import dunning_service as dunning
from app.services import uae_bank_recon_service as recon
from app.services.agent_framework import approvals
from app.services.ar_cash_application_service import post_unallocated_receipt
from app.services.ar_receipt_match import names_customer, names_invoice
from app.services.working_capital_service import build_working_capital


def customer(db, sc, name="Second Customer LLC"):
    c = UAECustomer(id=f"STAGING-ARS1-CU{uuid.uuid4().hex[:8]}", tenant_id=sc.tenant, name=name, email="second@test.invalid")
    db.add(c)
    db.commit()
    return c.id


def invoice(db, sc, total, *, who=None, due=-40):
    inv = sales_invoice(db, sc, total=total, status="posted", due_in_days=due)
    if who:
        inv.customer_id = who
        db.commit()
    return inv


def receipt(db, sc, amount, *, who=None, ref=None):
    return post_unallocated_receipt(db, tenant_id=sc.tenant, company_id=sc.company, customer_id=who or sc.customer_id, amount=amount,
                                    payment_date=TODAY, bank_account_code="1002", reference=ref or f"TT {uuid.uuid4().hex[:8]}")["receipt_je_id"]


def anonymous_receipt(db, sc, amount):
    """A receipt journal that does not record the payer."""
    return post_je(db, sc, [("1002", amount, 0.0), ("1100", 0.0, amount)], source="AR_CASH_APP", description="Cash received").id


def remind(db, sc):
    r = dunning.run_dunning(db, sc.tenant, sc.company)
    return {x["invoice_number"] for x in r["sent"]}, {x["invoice_number"]: x["reason"] for x in r["skipped"]}


# ── Reminders ────────────────────────────────────────────────────────────────

def test_r01_customer_whose_receipt_covers_the_invoice_is_not_chased(db, sc, sb, outbox):
    inv = invoice(db, sc, 1050.0)
    receipt(db, sc, 1050)
    assert remind(db, sc) == (set(), {inv.invoice_number: "receipt_covers_invoice"}) and outbox == []


def test_r02_one_payment_for_several_invoices_covers_them_all(db, sc, sb, outbox):
    a, b = invoice(db, sc, 1050.0), invoice(db, sc, 2100.0)
    receipt(db, sc, 3150)
    assert remind(db, sc) == (set(), dict.fromkeys((a.invoice_number, b.invoice_number), "receipt_covers_invoice"))


def test_r03_another_customers_equal_payment_does_not_stop_the_reminder(db, sc, sb, outbox):
    other = customer(db, sc)
    mine, theirs = invoice(db, sc, 1050.0), invoice(db, sc, 1050.0, who=other)
    receipt(db, sc, 1050, who=other)
    assert remind(db, sc) == ({mine.invoice_number}, {theirs.invoice_number: "receipt_covers_invoice"})
    assert [m[0] for m in outbox] == ["staging-ar@test.invalid"]


def test_r04_unclear_which_invoice_was_paid_goes_to_review(db, sc, sb, outbox):
    a, b = invoice(db, sc, 1050.0), invoice(db, sc, 1050.0)
    receipt(db, sc, 1050)
    sent, held = remind(db, sc)
    assert sent == set() and held == dict.fromkeys((a.invoice_number, b.invoice_number), "receipt_needs_review")


def test_r05_payer_not_recorded_holds_equal_amounts_for_review(db, sc, sb, outbox):
    a, b, c = invoice(db, sc, 1050.0), invoice(db, sc, 1050.0, who=customer(db, sc)), invoice(db, sc, 777.0)
    anonymous_receipt(db, sc, 1050.0)
    sent, held = remind(db, sc)
    assert sent == {c.invoice_number} and held == dict.fromkeys((a.invoice_number, b.invoice_number), "receipt_needs_review")


def test_r06_receipt_that_is_too_small_does_not_stop_the_reminder(db, sc, sb, outbox):
    inv = invoice(db, sc, 1050.0)
    receipt(db, sc, 50)
    assert remind(db, sc)[0] == {inv.invoice_number}


def test_r07_all_receipts_count_not_only_the_first_twenty(db, sc, sb, outbox):
    for _ in range(24):
        receipt(db, sc, 1)
    invs = [invoice(db, sc, 1050.0, who=(w := customer(db, sc, f"Customer {n} LLC"))) for n in range(2)]
    for i in invs:
        receipt(db, sc, 1050, who=i.customer_id)
    assert remind(db, sc)[0] == set()


def test_r08_forecast_never_counts_money_already_received(db, sc, sb):
    invoice(db, sc, 3000.0, due=10)
    for _ in range(30):
        receipt(db, sc, 100)
    wc = build_working_capital(db, tenant_id=sc.tenant, company_id=sc.company)
    weeks = wc["forecast_13w"]
    assert weeks[-1]["closing_cash"] == 3000.0  # 3,000 is already in the bank; nothing more is due


# ── Agent proposals ──────────────────────────────────────────────────────────

def try_allocation(db, sc, monkeypatch, je, inv, amount):
    play(monkeypatch, Script([("propose_receipt_allocation", {"receipt_je_id": je, "allocations": [{"invoice_id": inv.id, "amount": amount}],
                                                              "rationale": "The amounts are the same"})]))
    return calls(db, go(db, sc, "ar_intelligence"))[0]


def test_a01_identical_balances_are_matched_by_customer_not_amount(db, sc, sb, monkeypatch):
    enable(db, sc, "ar_intelligence")
    other = customer(db, sc)
    mine, theirs = invoice(db, sc, 1050.0), invoice(db, sc, 1050.0, who=other)
    je = receipt(db, sc, 1050, who=other)
    out = tool(db, sc, "list_unallocated_receipts")
    assert [a["input"]["allocations"][0]["invoice_id"] for a in out["suggested_actions"]] == [theirs.id]
    assert out["items"][0]["customer"] == "Second Customer LLC" and out["items"][0]["needs_review"] is False
    wrong = try_allocation(db, sc, monkeypatch, je, mine, 1050.0)
    assert wrong.outcome == "error" and "different customer" in wrong.output_summary and pending(db, sc) == []
    assert try_allocation(db, sc, monkeypatch, je, theirs, 1050.0).outcome == "ok"


@pytest.mark.parametrize("case,reason", [("no_payer", "does not show who paid"), ("twins", "a person must choose")])
def test_a02_ambiguous_receipts_go_to_a_person(db, sc, sb, monkeypatch, case, reason):
    enable(db, sc, "ar_intelligence")
    inv = invoice(db, sc, 1050.0)
    if case == "twins":
        invoice(db, sc, 1050.0)
    je = anonymous_receipt(db, sc, 1050.0) if case == "no_payer" else receipt(db, sc, 1050)
    out = tool(db, sc, "list_unallocated_receipts")
    assert out["suggested_actions"] == [] and out["items"][0]["needs_review"] and "a person must" in out["signals"][0]["title"]
    c = try_allocation(db, sc, monkeypatch, je, inv, 1050.0)
    assert c.outcome == "error" and reason in c.output_summary and pending(db, sc) == []


def test_a03_payer_is_checked_again_when_the_approved_allocation_runs(db, sc, sb, monkeypatch):
    enable(db, sc, "ar_intelligence")
    inv = invoice(db, sc, 1050.0)
    assert try_allocation(db, sc, monkeypatch, receipt(db, sc, 1050), inv, 1050.0).outcome == "ok"
    db.query(UAESalesInvoice).filter_by(id=inv.id).update({"customer_id": customer(db, sc)})
    db.commit()
    out = approvals.decide(db, pending(db, sc)[0], approve=True, note=None, user_email="checker@test.invalid", user_id="checker", role="owner")
    assert out["status"] == "failed" and "different customer" in out["result"]["error"]


# ── Bank lines ───────────────────────────────────────────────────────────────

def test_b01_auto_match_needs_more_than_an_equal_amount(db, sc, sb, monkeypatch):
    other = customer(db, sc)
    a, b = invoice(db, sc, 1050.0), invoice(db, sc, 1050.0, who=other)
    _, (plain, by_name) = statement(db, sc, [(1050.0, "", "INWARD TRANSFER", 0), (1050.0, "", "TRF SECOND CUSTOMER LLC", 0)])
    r = auto_match(db, sc, monkeypatch)
    assert [m["invoice_id"] for m in r["matched"]] == [b.id]
    assert r["needs_review"][0]["candidates"][0]["invoice_id"] in (a.id, b.id) and "not identified" in r["needs_review"][0]["reason"]
    db.refresh(plain), db.refresh(by_name)
    assert (plain.match_status, by_name.match_status) == ("unmatched", "suggested")


def test_b02_named_invoice_with_a_different_amount_is_reviewed(db, sc, sb, monkeypatch):
    inv = invoice(db, sc, 1050.0)
    statement(db, sc, [(1000.0, inv.invoice_number, "TRANSFER", 0)])
    r = auto_match(db, sc, monkeypatch)
    assert r["matched"] == [] and "amount differs" in r["needs_review"][0]["reason"]


def test_b03_reconciliation_leaves_two_equal_receipts_for_a_person(db, sc, sb, monkeypatch):
    jes = [post_je(db, sc, [("1002", 1050.0, 0.0), ("1100", 0.0, 1050.0)]) for _ in range(2)]
    st, lines = statement(db, sc, [(1050.0, "", "CUSTOMER A", 0), (1050.0, "", "CUSTOMER B", 1), (99.0, "", "X", 0)])
    post_je(db, sc, [("1002", 99.0, 0.0), ("1100", 0.0, 99.0)])
    r = recon.run_reconciliation(sc.tenant, st.id, db, use_ai=False)
    assert (r["fuzzy"], r["unmatched"]) == (1, 2)
    db.refresh(lines[0])
    assert lines[0].match_status == "unmatched" and lines[0].ai_narration.startswith("review:")
    enable(db, sc, "bank_reconciliation")
    assert tool(db, sc, "list_unmatched_bank_lines")["suggested_actions"] == []
    play(monkeypatch, Script([("propose_bank_match", {"statement_line_id": lines[0].id, "journal_line_id": bank_line_id(db, jes[0]),
                                                      "rationale": "The amounts are the same"})]))
    c = calls(db, go(db, sc, "bank_reconciliation"))[0]
    assert c.outcome == "error" and "for a person to decide" in c.output_summary


def test_n01_names_are_matched_whole():
    assert names_invoice("INV-1", "payment inv-1.") and not names_invoice("INV-1", "payment INV-10") and not names_invoice("", "x")
    assert names_customer("Al Noor LLC", "TRF AL-NOOR LLC 77") and not names_customer("Al Noor", "AL NOORANI") and not names_customer("ABC", "ABC")
