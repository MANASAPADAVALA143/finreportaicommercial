"""Release controls on real PostgreSQL (55434 only): the global kill switch, and what may be sent to the AI provider.

The model is always a stand-in here. Each test uses its own kill-switch key, so parallel tests are not stopped.
"""
from __future__ import annotations

import json
import uuid

import pytest

from tests._staging_pg import SessionFactory, TODAY, post_je, sales_invoice
from tests.test_staging_agent_framework import (
    MockProvider, Script, approve, calls, enable, go, ledger_state, pending, play, result, statement,
)
from tests.test_staging_phase1_acceptance import ap_bill, db, outbox, sb, sc  # noqa: F401
from app.models.agent_framework import AgentExecution, AgentTrigger
from app.models.uae_accounting_full import UAECustomer
from app.models.uae_ap import UAEVendor
from app.services.agent_framework import approvals, engine, kill_switch, triggers
from app.services.agent_framework.registry import AGENTS
from app.services.ar_cash_application_service import post_unallocated_receipt


@pytest.fixture
def switch(monkeypatch):
    monkeypatch.setattr(kill_switch, "GLOBAL", f"KS-{uuid.uuid4().hex[:12]}")

    def flip(stop):
        s = SessionFactory()  # another session, as an admin's request would be
        kill_switch.set_halted(s, stop, "admin@test.invalid")
        s.commit()
        s.close()
    return flip


def runs_of(db, sc):
    db.rollback()
    return db.query(AgentExecution).filter_by(company_id=sc.company).order_by(AgentExecution.id).all()


def test_k01_manual_scheduled_event_and_delegated_starts_are_all_refused(db, sc, sb, monkeypatch, switch):
    play(monkeypatch, MockProvider())
    started = []
    monkeypatch.setattr(engine, "dispatch", lambda eid, *_a: started.append(eid))
    enable(db, sc, *AGENTS)
    common = dict(workspace_id=sc.tenant, company_id=sc.company, agent_key="bank_reconciliation", request_text="x", enabled=True, created_by="m@test.invalid")
    past = engine._now().replace(year=2020)
    db.add_all([AgentTrigger(kind="schedule", cadence="daily", run_hour=1, timezone="UTC", next_run_at=past, **common),
                AgentTrigger(kind="event", event_type="bank_statement_imported", timezone="UTC", **common)])
    db.commit()
    switch(True)
    for key in AGENTS:
        with pytest.raises(engine.RunRefused) as e:
            engine.create_execution(db, workspace_id=sc.tenant, company_id=sc.company, agent_key=key)
        assert e.value.code == "agents_halted"
    triggers.run_due(SessionFactory)
    assert triggers.emit("bank_statement_imported", workspace_id=sc.tenant, company_id=sc.company, event_key="e1",
                        session_factory=SessionFactory) == []
    assert runs_of(db, sc) == [] and started == []
    assert {t.last_error for t in db.query(AgentTrigger).filter_by(company_id=sc.company)} == {kill_switch.MESSAGE}
    switch(False)
    assert triggers.emit("bank_statement_imported", workspace_id=sc.tenant, company_id=sc.company, event_key="e2",
                        session_factory=SessionFactory)
    assert len(started) == 1


def test_k02_a_run_in_progress_stops_before_its_next_tool_and_model_call(db, sc, sb, monkeypatch, switch):
    def stop_then_call(_messages):
        switch(True)
        return [("get_payables", {})]
    p = play(monkeypatch, Script([("get_payables", {})], stop_then_call, [("submit_result", result())]))
    enable(db, sc, "ap_intelligence")
    ex = go(db, sc, "ap_intelligence")
    assert (ex.status, ex.error_code) == ("cancelled", "agents_halted")
    assert len(calls(db, ex)) == 1 and len(p.seen) == 2 and ex.output_json is None


def test_k03_a_specialist_cannot_be_started_by_a_running_agent(db, sc, sb, monkeypatch, switch):
    def stop_then_ask(_messages):
        switch(True)
        return [("ask_specialist", {"agent": "ap_intelligence", "question": "What is overdue?"})]
    play(monkeypatch, Script(stop_then_ask))
    enable(db, sc, "cfo_intelligence", "ap_intelligence")
    ex = go(db, sc, "cfo_intelligence")
    assert ex.error_code == "agents_halted" and len(runs_of(db, sc)) == 1


def test_k04_a_queued_run_never_reaches_the_model(db, sc, sb, monkeypatch, switch):
    p = play(monkeypatch, Script([("get_payables", {})]))
    enable(db, sc, "ap_intelligence")
    ex, _ = engine.create_execution(db, workspace_id=sc.tenant, company_id=sc.company, agent_key="ap_intelligence")
    eid = ex.id
    switch(True)
    engine.run_execution(eid, SessionFactory)
    db.expire_all()
    assert db.get(AgentExecution, eid).error_code == "agents_halted" and p.seen == []


def test_k05_approved_actions_wait_and_rejection_still_works(db, sc, sb, outbox, monkeypatch, switch):
    invoices = [sales_invoice(db, sc, total=t, status="posted", due_in_days=-40) for t in (1050.0, 2100.0)]
    play(monkeypatch, Script(*[[("draft_collection_email", {"invoice_id": i.id, "rationale": "Top collection priority"})] for i in invoices]))
    enable(db, sc, "ar_intelligence")
    go(db, sc, "ar_intelligence")
    first, second = pending(db, sc)
    switch(True)
    before = ledger_state(db, sc)
    with pytest.raises(approvals.DecisionError, match="stopped"):
        approve(db, first)
    db.refresh(first)
    assert first.status == "pending" and outbox == [] and ledger_state(db, sc) == before
    assert approvals.decide(db, second, approve=False, note=None, user_email="checker@test.invalid", user_id="checker", role="owner")["status"] == "rejected"
    switch(False)
    assert approve(db, first)["status"] == "executed" and len(outbox) == 1


@pytest.mark.parametrize("value,stopped", [("true", True), ("1", True), ("treu", True), ("", False), ("false", False), ("0", False)])
def test_k06_server_setting_stops_agents_without_the_database_flag(db, monkeypatch, switch, value, stopped):
    monkeypatch.setenv("AGENTS_HALTED", value)
    assert kill_switch.halted(db) is stopped
    if stopped:
        switch(False)  # the database flag cannot override the server setting
        assert kill_switch.halted(db)


# ── What leaves for the AI provider ──────────────────────────────────────────

SECRETS = {"customer email": "jane.private@customer.invalid", "customer phone": "+971 50 123 4567", "customer tax number": "100987654300003",
           "vendor email": "pay@vendor.invalid", "vendor IBAN": "AE070331234567890123456", "IBAN in a bank line": "AE460261001015678901234",
           "spaced IBAN": "GB29 NWBK 6016 1331 9268 19", "card in a bank line": "4111 1111 1111 1111", "account in a journal": "0123456789012",
           "staff email": "maker@test.invalid", "email in the request": "cfo.private@company.invalid"}


@pytest.mark.parametrize("key", list(AGENTS))
def test_v01_contact_and_bank_details_never_reach_the_model(db, sc, sb, outbox, monkeypatch, key):
    s = SECRETS
    c, v = db.get(UAECustomer, sc.customer_id), db.get(UAEVendor, sc.vendor_id)
    c.email, c.phone, c.trn = s["customer email"], s["customer phone"], s["customer tax number"]
    for col, val in (("email", s["vendor email"]), ("iban", s["vendor IBAN"]), ("bank_iban", s["vendor IBAN"])):
        if hasattr(v, col):
            setattr(v, col, val)
    db.commit()
    inv = sales_invoice(db, sc, total=2100.0, status="posted", due_in_days=-40)
    ap_bill(db, sc, sb, total=1050.0, due_in_days=-5)
    post_je(db, sc, [("1002", 5000.0, 0.0), ("6001", 0.0, 5000.0)], description=f"Transfer from account {s['account in a journal']}")
    post_unallocated_receipt(db, tenant_id=sc.tenant, company_id=sc.company, customer_id=sc.customer_id, amount=2100.0,
                             payment_date=TODAY, bank_account_code="1002")
    statement(db, sc, [(0, f"TRF {s['IBAN in a bank line']} {inv.invoice_number}", 2100.0, "BNK-77"), (0, f"Card {s['card in a bank line']}", -40.0, "BNK-78"),
                       (0, f"From {s['spaced IBAN']} {s['customer email']}", 99.0, "BNK-79")])

    class Recorder(MockProvider):
        sent = []

        def turn(self, **kw):
            self.sent.append(json.dumps([kw["system"], kw["messages"]], ensure_ascii=False))
            return super().turn(**kw)
    play(monkeypatch, Recorder())
    Recorder.sent = []
    enable(db, sc, *AGENTS)
    ex = go(db, sc, key, f"Review everything and tell {s['email in the request']}")
    assert ex.status == "completed", ex.error
    # Reading tools the stand-in did not choose (they need an input) are covered by the ledger search below.
    sent = "\n".join(Recorder.sent)
    leaked = [name for name, value in s.items() if value in sent]
    assert leaked == []
    assert "[email removed]" in sent
    if key == "bank_reconciliation":
        assert inv.invoice_number in sent and "BNK-77" in sent  # what the task needs is still there


def test_v02_filter_keeps_figures_dates_and_identifiers():
    from app.services.agent_framework.privacy import clean_text, minimise

    data = {"invoices": [{"invoice_number": "202612280001", "amount": 1234567890.12, "date": "2026-12-28", "customer": "Al Noor LLC", "has_email": True,
                          "description": "Payment for 202612280001 of 1,234,567,890.12 on 2026-12-28, account 998877665544", "email": "x@y.invalid",
                          "vendor_iban": "AE1", "created_by": "z"}]}
    row = minimise(data)["invoices"][0]
    assert row["description"] == "Payment for 202612280001 of 1,234,567,890.12 on 2026-12-28, account [number removed]"
    assert row["invoice_number"] == "202612280001" and row["amount"] == 1234567890.12 and row["has_email"] is True
    assert not {"email", "vendor_iban", "created_by"} & set(row)
    assert clean_text("Total 1000000000.50 INV-2026-000123456789 due") == "Total 1000000000.50 INV-2026-000123456789 due"
