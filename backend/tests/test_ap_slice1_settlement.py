"""AP Slice 1 remediation — concurrency, outstanding, atomicity, sync, recon."""

from __future__ import annotations

import threading
import time
from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.exceptions.period_control import PeriodControlError
from app.services import ap_payment_run_service as payrun
from app.services import ap_settlement_service as settle

# Capture before autouse fixture replaces the gate with a pass-through.
_REAL_ASSERT_READY = settle.assert_invoice_ready_to_settle


class _Line:
    def __init__(self, account_code, debit=0, credit=0, journal_entry_id="je1"):
        self.account_code = account_code
        self.debit = debit
        self.credit = credit
        self.journal_entry_id = journal_entry_id
        self.description = ""


class _JE:
    def __init__(self, **kw):
        self.id = kw.get("id", "je-1")
        self.entry_number = kw.get("entry_number", "JE-1")
        self.reference = kw.get("reference", "")
        self.source = kw.get("source", settle.SETTLEMENT_JE_SOURCE)
        self.status = kw.get("status", "posted")
        self.tenant_id = kw.get("tenant_id", "ws-a")
        self.company_id = kw.get("company_id", "co-a")
        self.lines = kw.get("lines", [])


def _pi(outstanding="1050", invoice_number="INV-1", status="posted"):
    return SimpleNamespace(
        id="pi-1",
        outstanding=Decimal(str(outstanding)),
        status=status,
        invoice_number=invoice_number,
    )


@pytest.fixture(autouse=True)
def _default_company_workspace(monkeypatch):
    """Default tenancy + recognition gate: company co-a → ws-a; recognition JE present."""

    def _ws(company_id: str):
        mapping = {
            "co-a": "ws-a",
            "co-b": "ws-b",
        }
        return mapping.get(company_id)

    monkeypatch.setattr(settle, "fetch_company_workspace_id", _ws)
    monkeypatch.setattr(
        settle,
        "assert_invoice_ready_to_settle",
        lambda *_a, **_k: "rec-je-default",
    )


def test_payment_run_payable_is_3001_not_2100():
    assert payrun.AP_PAYABLE_CODE == "3001"
    assert settle.AP_PAYABLE_CODE == "3001"
    assert payrun.CASH_BANK_CODE == "1002"
    assert settle.DEFAULT_CASH_BANK_CODE == "1002"


def test_header_bank_1000_rejected():
    with pytest.raises(settle.ApSettlementError) as ei:
        settle.resolve_bank_account_code("1000")
    assert ei.value.code == "INVALID_BANK_ACCOUNT"


def test_draft_invoice_cannot_settle(monkeypatch):
    monkeypatch.setattr(settle, "assert_invoice_ready_to_settle", _REAL_ASSERT_READY)
    inv = {
        "id": "inv-draft",
        "invoice_number": "D-1",
        "company_id": "co-a",
        "status": "Draft",
        "total_amount": 100,
    }
    monkeypatch.setattr(settle, "fetch_supabase_invoice", lambda _id: inv)
    monkeypatch.setattr(
        "app.services.ap_invoice_post_service._find_ap_journal",
        lambda *_a, **_k: SimpleNamespace(id="je-r", status="posted"),
    )
    with pytest.raises(settle.ApSettlementError) as ei:
        settle.settle_ap_invoice(
            MagicMock(),
            tenant_id="ws-a",
            company_id="co-a",
            invoice_id="inv-draft",
        )
    assert ei.value.code == "INVOICE_NOT_APPROVED"


def test_rejected_invoice_cannot_settle(monkeypatch):
    monkeypatch.setattr(settle, "assert_invoice_ready_to_settle", _REAL_ASSERT_READY)
    inv = {
        "id": "inv-rej",
        "invoice_number": "R-1",
        "company_id": "co-a",
        "status": "Rejected",
        "total_amount": 100,
    }
    monkeypatch.setattr(settle, "fetch_supabase_invoice", lambda _id: inv)
    with pytest.raises(settle.ApSettlementError) as ei:
        settle.settle_ap_invoice(
            MagicMock(),
            tenant_id="ws-a",
            company_id="co-a",
            invoice_id="inv-rej",
        )
    assert ei.value.code == "INVOICE_NOT_APPROVED"


def test_missing_recognition_je_cannot_settle(monkeypatch):
    monkeypatch.setattr(settle, "assert_invoice_ready_to_settle", _REAL_ASSERT_READY)
    inv = {
        "id": "inv-norec",
        "invoice_number": "NR-1",
        "company_id": "co-a",
        "status": "Approved",
        "total_amount": 100,
    }
    monkeypatch.setattr(settle, "fetch_supabase_invoice", lambda _id: inv)
    monkeypatch.setattr(
        "app.services.ap_invoice_post_service._find_ap_journal",
        lambda *_a, **_k: None,
    )
    called = {"n": 0}
    monkeypatch.setattr(
        settle,
        "create_journal_entry",
        lambda **_k: called.__setitem__("n", called["n"] + 1),
    )
    with pytest.raises(settle.ApSettlementError) as ei:
        settle.settle_ap_invoice(
            MagicMock(),
            tenant_id="ws-a",
            company_id="co-a",
            invoice_id="inv-norec",
        )
    assert ei.value.code == "RECOGNITION_JE_MISSING"
    assert called["n"] == 0


def test_unposted_recognition_je_cannot_settle(monkeypatch):
    monkeypatch.setattr(settle, "assert_invoice_ready_to_settle", _REAL_ASSERT_READY)
    inv = {
        "id": "inv-draftje",
        "invoice_number": "DJ-1",
        "company_id": "co-a",
        "status": "Approved",
        "total_amount": 100,
    }
    monkeypatch.setattr(settle, "fetch_supabase_invoice", lambda _id: inv)
    monkeypatch.setattr(
        "app.services.ap_invoice_post_service._find_ap_journal",
        lambda *_a, **_k: SimpleNamespace(id="je-draft", status="draft"),
    )
    with pytest.raises(settle.ApSettlementError) as ei:
        settle.settle_ap_invoice(
            MagicMock(),
            tenant_id="ws-a",
            company_id="co-a",
            invoice_id="inv-draftje",
        )
    assert ei.value.code == "RECOGNITION_JE_NOT_POSTED"


def test_blank_bank_defaults_to_1002():
    code, name = settle.resolve_bank_account_code(None)
    assert code == "1002"
    assert "ENBD" in name
    code2, _ = settle.resolve_bank_account_code("")
    assert code2 == "1002"


def test_invalid_explicit_bank_rejected_not_remapped():
    with pytest.raises(settle.ApSettlementError) as ei:
        settle.resolve_bank_account_code("9999")
    assert ei.value.code == "INVALID_BANK_ACCOUNT"


def test_settle_rejects_invalid_selected_bank_without_je(monkeypatch):
    inv = {
        "id": "inv-bank",
        "invoice_number": "INV-BANK",
        "company_id": "co-a",
        "total_amount": 100.0,
    }
    pi = _pi("100", "INV-BANK")
    monkeypatch.setattr(settle, "fetch_supabase_invoice", lambda _id: inv)
    monkeypatch.setattr(settle, "_find_settlement_je", lambda *a, **k: None)
    monkeypatch.setattr(settle, "_lock_purchase_invoice", lambda *a, **k: pi)
    called = {"n": 0}

    def boom(**_kw):
        called["n"] += 1
        raise AssertionError("must not post JE for invalid bank")

    monkeypatch.setattr(settle, "create_journal_entry", boom)
    with pytest.raises(settle.ApSettlementError) as ei:
        settle.settle_ap_invoice(
            MagicMock(),
            tenant_id="ws-a",
            company_id="co-a",
            invoice_id="inv-bank",
            bank_account_code="1000",
        )
    assert ei.value.code == "INVALID_BANK_ACCOUNT"
    assert called["n"] == 0


def test_payment_run_passes_invalid_bank_unchanged(monkeypatch):
    run = SimpleNamespace(
        id="run-bank",
        run_number="PR-2026-BANK",
        workspace_id="ws-a",
        company_id="co-a",
        status="approved",
        payment_date=date.today(),
        bank_account="1000",
        approved_by="a",
        created_by="m",
        invoice_ids=["inv-b"],
        journal_entry_id=None,
        executed_at=None,
        extra={},
    )
    item = SimpleNamespace(invoice_id="inv-b", amount_aed=100.0, vendor_name="V")
    db = MagicMock()
    q = MagicMock()
    q.filter.return_value = q
    q.all.return_value = [item]
    q.first.return_value = None
    db.query.return_value = q
    monkeypatch.setattr(payrun, "ensure_payment_runs_table", lambda: None)
    seen = {}

    def capture(*_a, **kwargs):
        seen.update(kwargs)
        raise settle.ApSettlementError("INVALID_BANK_ACCOUNT", "bad bank")

    monkeypatch.setattr("app.services.ap_settlement_service.settle_ap_invoice", capture)
    monkeypatch.setattr(
        "app.services.ap_settlement_service.ApSettlementError",
        settle.ApSettlementError,
    )
    with pytest.raises(ValueError) as ei:
        payrun.execute_run(db, run)
    assert "INVALID_BANK_ACCOUNT" in str(ei.value)
    assert seen.get("bank_account_code") == "1000"


def test_missing_invoice_company_id_fail_closed(monkeypatch):
    inv = {"id": "inv-nc", "invoice_number": "INV-NC", "total_amount": 100}
    monkeypatch.setattr(settle, "fetch_supabase_invoice", lambda _id: inv)
    with pytest.raises(settle.ApSettlementError) as ei:
        settle.settle_ap_invoice(
            MagicMock(),
            tenant_id="ws-a",
            company_id="co-a",
            invoice_id="inv-nc",
        )
    assert ei.value.code == "COMPANY_REQUIRED"


def test_workspace_mismatch_fail_closed(monkeypatch):
    inv = {
        "id": "inv-ws",
        "invoice_number": "INV-WS",
        "company_id": "co-b",
        "total_amount": 100,
    }
    monkeypatch.setattr(settle, "fetch_supabase_invoice", lambda _id: inv)
    with pytest.raises(settle.ApSettlementError) as ei:
        settle.settle_ap_invoice(
            MagicMock(),
            tenant_id="ws-a",
            company_id="co-b",
            invoice_id="inv-ws",
        )
    assert ei.value.code == "WORKSPACE_MISMATCH"


def test_cross_workspace_same_company_id_rejected(monkeypatch):
    """If a company maps to ws-b, settling under ws-a must fail."""
    inv = {
        "id": "inv-xws",
        "invoice_number": "INV-XWS",
        "company_id": "co-shared",
        "total_amount": 100,
        "workspace_id": "ws-b",
    }
    monkeypatch.setattr(settle, "fetch_supabase_invoice", lambda _id: inv)
    monkeypatch.setattr(settle, "fetch_company_workspace_id", lambda _cid: "ws-b")
    with pytest.raises(settle.ApSettlementError) as ei:
        settle.settle_ap_invoice(
            MagicMock(),
            tenant_id="ws-a",
            company_id="co-shared",
            invoice_id="inv-xws",
        )
    assert ei.value.code == "WORKSPACE_MISMATCH"


def test_settle_posts_dr_3001_cr_bank_leaf_1002(monkeypatch):
    inv = {
        "id": "inv-1",
        "invoice_number": "INV-1",
        "company_id": "co-a",
        "total_amount": 1050.0,
        "status": "Approved",
        "payment_status": "unpaid",
    }
    pi = _pi("1050", "INV-1")
    created = {}

    def fake_create(**kwargs):
        created["kwargs"] = kwargs
        return _JE(id="je-new", entry_number="JE-NEW", reference=kwargs.get("reference"))

    monkeypatch.setattr(settle, "fetch_supabase_invoice", lambda _id: inv)
    monkeypatch.setattr(settle, "_find_settlement_je", lambda *a, **k: None)
    monkeypatch.setattr(settle, "_lock_purchase_invoice", lambda *a, **k: pi)
    monkeypatch.setattr(settle, "create_journal_entry", fake_create)

    db = MagicMock()
    result = settle.settle_ap_invoice(
        db,
        tenant_id="ws-a",
        company_id="co-a",
        invoice_id="inv-1",
        amount=1050.0,
        payment_reference="UTR-1",
        idempotency_key="UTR-1",
    )

    assert result["ok"] is True
    assert result["duplicate"] is False
    assert result["fully_settled"] is True
    assert result["outstanding_after"] == 0.0
    lines = created["kwargs"]["lines"]
    assert lines[0]["account_code"] == "3001"
    assert lines[0]["debit"] == 1050.0
    assert lines[1]["account_code"] == "1002"
    assert lines[1]["credit"] == 1050.0
    assert created["kwargs"]["source"] == "AP_SETTLEMENT"
    assert created["kwargs"]["commit"] is False
    assert float(pi.outstanding) == 0.0
    assert pi.status == "paid"
    db.commit.assert_called()


def test_settle_selected_bank_1003_is_credited_not_default_1002(monkeypatch):
    """Mark Paid / settle with explicit FAB leaf must credit 1003, not silently 1002."""
    inv = {
        "id": "inv-fab",
        "invoice_number": "INV-FAB",
        "company_id": "co-a",
        "total_amount": 500.0,
        "status": "Approved",
    }
    pi = _pi("500", "INV-FAB")
    created = {}

    def fake_create(**kwargs):
        created["kwargs"] = kwargs
        return _JE(id="je-fab", entry_number="JE-FAB", reference=kwargs.get("reference"))

    monkeypatch.setattr(settle, "fetch_supabase_invoice", lambda _id: inv)
    monkeypatch.setattr(settle, "_find_settlement_je", lambda *a, **k: None)
    monkeypatch.setattr(settle, "_lock_purchase_invoice", lambda *a, **k: pi)
    monkeypatch.setattr(settle, "create_journal_entry", fake_create)

    result = settle.settle_ap_invoice(
        MagicMock(),
        tenant_id="ws-a",
        company_id="co-a",
        invoice_id="inv-fab",
        amount=500.0,
        bank_account_code="1003",
        idempotency_key="fab-key",
    )
    assert result["ok"] is True
    assert result["bank_account_code"] == "1003"
    lines = created["kwargs"]["lines"]
    assert lines[0]["account_code"] == "3001"
    assert lines[0]["debit"] == 500.0
    assert lines[1]["account_code"] == "1003"
    assert lines[1]["account_name"] == "Cash at Bank - FAB"
    assert lines[1]["credit"] == 500.0
    assert lines[1]["account_code"] != "1002"


def test_settle_selected_bank_1004_is_credited(monkeypatch):
    inv = {
        "id": "inv-adcb",
        "invoice_number": "INV-ADCB",
        "company_id": "co-a",
        "total_amount": 200.0,
        "status": "Approved",
    }
    pi = _pi("200", "INV-ADCB")
    created = {}

    def fake_create(**kwargs):
        created["kwargs"] = kwargs
        return _JE(id="je-adcb", entry_number="JE-ADCB", reference=kwargs.get("reference"))

    monkeypatch.setattr(settle, "fetch_supabase_invoice", lambda _id: inv)
    monkeypatch.setattr(settle, "_find_settlement_je", lambda *a, **k: None)
    monkeypatch.setattr(settle, "_lock_purchase_invoice", lambda *a, **k: pi)
    monkeypatch.setattr(settle, "create_journal_entry", fake_create)

    result = settle.settle_ap_invoice(
        MagicMock(),
        tenant_id="ws-a",
        company_id="co-a",
        invoice_id="inv-adcb",
        bank_account_code="1004",
    )
    assert result["bank_account_code"] == "1004"
    assert created["kwargs"]["lines"][1]["account_code"] == "1004"
    assert "ADCB" in created["kwargs"]["lines"][1]["account_name"]


def test_default_amount_uses_outstanding_not_invoice_total(monkeypatch):
    """After partial settlement, amount=None must settle remaining outstanding only."""
    inv = {
        "id": "inv-partial",
        "invoice_number": "INV-P",
        "company_id": "co-a",
        "total_amount": 1000.0,
    }
    pi = _pi("600", "INV-P")
    created = {}

    def fake_create(**kwargs):
        created["kwargs"] = kwargs
        return _JE(id="je-rem", reference=kwargs.get("reference"))

    monkeypatch.setattr(settle, "fetch_supabase_invoice", lambda _id: inv)
    monkeypatch.setattr(settle, "_find_settlement_je", lambda *a, **k: None)
    monkeypatch.setattr(settle, "_lock_purchase_invoice", lambda *a, **k: pi)
    monkeypatch.setattr(settle, "create_journal_entry", fake_create)

    result = settle.settle_ap_invoice(
        MagicMock(),
        tenant_id="ws-a",
        company_id="co-a",
        invoice_id="inv-partial",
        amount=None,
        idempotency_key="retry-full",
    )
    assert result["amount"] == 600.0
    assert result["fully_settled"] is True
    assert created["kwargs"]["lines"][0]["debit"] == 600.0


def test_partial_settlement_reduces_outstanding(monkeypatch):
    inv = {
        "id": "inv-2",
        "invoice_number": "INV-2",
        "company_id": "co-a",
        "total_amount": 1000.0,
    }
    pi = _pi("1000", "INV-2")
    monkeypatch.setattr(settle, "fetch_supabase_invoice", lambda _id: inv)
    monkeypatch.setattr(settle, "_find_settlement_je", lambda *a, **k: None)
    monkeypatch.setattr(settle, "_lock_purchase_invoice", lambda *a, **k: pi)
    monkeypatch.setattr(
        settle,
        "create_journal_entry",
        lambda **kw: _JE(id="je-p", reference=kw.get("reference")),
    )
    result = settle.settle_ap_invoice(
        MagicMock(),
        tenant_id="ws-a",
        company_id="co-a",
        invoice_id="inv-2",
        amount=400.0,
        idempotency_key="partial-1",
    )
    assert result["fully_settled"] is False
    assert result["outstanding_after"] == 600.0
    assert float(pi.outstanding) == 600.0
    assert pi.status == "posted"


def test_duplicate_response_includes_settlement_state(monkeypatch):
    inv = {"id": "inv-3", "invoice_number": "INV-3", "company_id": "co-a", "total_amount": 500}
    existing = _JE(
        id="je-dup",
        entry_number="JE-DUP",
        reference="inv-3|k1",
        lines=[_Line("3001", debit=400.0)],
    )
    pi = _pi("100", "INV-3")  # remaining after prior partial
    monkeypatch.setattr(settle, "fetch_supabase_invoice", lambda _id: inv)
    monkeypatch.setattr(settle, "_find_settlement_je", lambda *a, **k: existing)
    monkeypatch.setattr(settle, "_lock_purchase_invoice", lambda *a, **k: pi)

    called = {"n": 0}

    def boom(*_a, **_k):
        called["n"] += 1
        raise AssertionError("should not create JE")

    monkeypatch.setattr(settle, "create_journal_entry", boom)
    result = settle.settle_ap_invoice(
        MagicMock(),
        tenant_id="ws-a",
        company_id="co-a",
        invoice_id="inv-3",
        idempotency_key="k1",
    )
    assert result["duplicate"] is True
    assert result["journal_entry_id"] == "je-dup"
    assert "fully_settled" in result
    assert result["fully_settled"] is False
    assert result["outstanding_after"] == 100.0
    assert result["amount"] == 400.0
    assert called["n"] == 0


def test_same_key_after_partial_is_idempotent_not_overpay(monkeypatch):
    """Retrying the same settlement key after a partial must return duplicate, not re-apply total."""
    inv = {"id": "inv-r", "invoice_number": "INV-R", "company_id": "co-a", "total_amount": 1000}
    existing = _JE(
        id="je-part",
        reference="inv-r|partial-1",
        lines=[_Line("3001", debit=400.0)],
    )
    pi = _pi("600", "INV-R")
    monkeypatch.setattr(settle, "fetch_supabase_invoice", lambda _id: inv)
    monkeypatch.setattr(settle, "_find_settlement_je", lambda *a, **k: existing)
    monkeypatch.setattr(settle, "_lock_purchase_invoice", lambda *a, **k: pi)
    monkeypatch.setattr(
        settle,
        "create_journal_entry",
        lambda **_kw: (_ for _ in ()).throw(AssertionError("no create")),
    )
    result = settle.settle_ap_invoice(
        MagicMock(),
        tenant_id="ws-a",
        company_id="co-a",
        invoice_id="inv-r",
        amount=1000.0,  # client mistakenly sends original total
        idempotency_key="partial-1",
    )
    assert result["duplicate"] is True
    assert result["fully_settled"] is False
    assert result["outstanding_after"] == 600.0


def test_different_keys_allow_second_partial(monkeypatch):
    inv = {"id": "inv-d", "invoice_number": "INV-D", "company_id": "co-a", "total_amount": 1000}
    pi = _pi("600", "INV-D")
    created = {}
    monkeypatch.setattr(settle, "fetch_supabase_invoice", lambda _id: inv)
    monkeypatch.setattr(settle, "_find_settlement_je", lambda *a, **k: None)
    monkeypatch.setattr(settle, "_lock_purchase_invoice", lambda *a, **k: pi)

    def fake_create(**kwargs):
        created["kwargs"] = kwargs
        return _JE(id="je-2", reference=kwargs.get("reference"))

    monkeypatch.setattr(settle, "create_journal_entry", fake_create)
    result = settle.settle_ap_invoice(
        MagicMock(),
        tenant_id="ws-a",
        company_id="co-a",
        invoice_id="inv-d",
        amount=600.0,
        idempotency_key="partial-2",
    )
    assert result["duplicate"] is False
    assert result["fully_settled"] is True
    assert created["kwargs"]["reference"] == "inv-d|partial-2"


def test_missing_supporting_ap_fail_closed(monkeypatch):
    inv = {"id": "inv-m", "invoice_number": "INV-M", "company_id": "co-a", "total_amount": 100}
    monkeypatch.setattr(settle, "fetch_supabase_invoice", lambda _id: inv)

    def missing(*_a, **_k):
        raise settle.ApSettlementError(
            "SUPPORTING_AP_MISSING",
            "No UAE purchase invoice for INV-M",
        )

    monkeypatch.setattr(settle, "_lock_purchase_invoice", missing)
    with pytest.raises(settle.ApSettlementError) as ei:
        settle.settle_ap_invoice(
            MagicMock(),
            tenant_id="ws-a",
            company_id="co-a",
            invoice_id="inv-m",
        )
    assert ei.value.code == "SUPPORTING_AP_MISSING"


def test_company_isolation_rejects_foreign_invoice(monkeypatch):
    inv = {"id": "inv-x", "invoice_number": "INV-X", "company_id": "co-b", "total_amount": 100}
    monkeypatch.setattr(settle, "fetch_supabase_invoice", lambda _id: inv)
    with pytest.raises(settle.ApSettlementError) as ei:
        settle.settle_ap_invoice(
            MagicMock(),
            tenant_id="ws-a",
            company_id="co-a",
            invoice_id="inv-x",
        )
    assert ei.value.code == "COMPANY_MISMATCH"


def test_overpayment_rejected(monkeypatch):
    inv = {"id": "inv-4", "invoice_number": "INV-4", "company_id": "co-a", "total_amount": 100}
    pi = _pi("100", "INV-4")
    monkeypatch.setattr(settle, "fetch_supabase_invoice", lambda _id: inv)
    monkeypatch.setattr(settle, "_find_settlement_je", lambda *a, **k: None)
    monkeypatch.setattr(settle, "_lock_purchase_invoice", lambda *a, **k: pi)
    with pytest.raises(settle.ApSettlementError) as ei:
        settle.settle_ap_invoice(
            MagicMock(),
            tenant_id="ws-a",
            company_id="co-a",
            invoice_id="inv-4",
            amount=150,
        )
    assert ei.value.code == "OVERPAYMENT"


def test_period_lock_propagates_and_rolls_back(monkeypatch):
    inv = {"id": "inv-5", "invoice_number": "INV-5", "company_id": "co-a", "total_amount": 100}
    pi = _pi("100", "INV-5")
    monkeypatch.setattr(settle, "fetch_supabase_invoice", lambda _id: inv)
    monkeypatch.setattr(settle, "_find_settlement_je", lambda *a, **k: None)
    monkeypatch.setattr(settle, "_lock_purchase_invoice", lambda *a, **k: pi)

    def locked(*_a, **_k):
        raise PeriodControlError("PERIOD_LOCKED", "Period locked")

    monkeypatch.setattr(settle, "create_journal_entry", locked)
    db = MagicMock()
    with pytest.raises(PeriodControlError):
        settle.settle_ap_invoice(
            db,
            tenant_id="ws-a",
            company_id="co-a",
            invoice_id="inv-5",
        )
    db.rollback.assert_called()


def test_je_ok_outstanding_update_failure_rolls_back(monkeypatch):
    inv = {"id": "inv-6", "invoice_number": "INV-6", "company_id": "co-a", "total_amount": 100}
    pi = _pi("100", "INV-6")
    monkeypatch.setattr(settle, "fetch_supabase_invoice", lambda _id: inv)
    monkeypatch.setattr(settle, "_find_settlement_je", lambda *a, **k: None)
    monkeypatch.setattr(settle, "_lock_purchase_invoice", lambda *a, **k: pi)
    monkeypatch.setattr(
        settle,
        "create_journal_entry",
        lambda **kw: _JE(id="je-atom", reference=kw.get("reference")),
    )
    db = MagicMock()
    db.commit.side_effect = RuntimeError("outstanding persist failed")
    with pytest.raises(settle.ApSettlementError) as ei:
        settle.settle_ap_invoice(
            db,
            tenant_id="ws-a",
            company_id="co-a",
            invoice_id="inv-6",
            amount=100,
        )
    assert ei.value.code == "JE_FAILED"
    db.rollback.assert_called()


def test_concurrent_settlement_same_key_single_je(monkeypatch):
    """Two concurrent requests with the same key produce one JE (lock + re-check)."""
    inv = {
        "id": "inv-c",
        "invoice_number": "INV-C",
        "company_id": "co-a",
        "total_amount": 1000.0,
    }
    pi = _pi("1000", "INV-C")
    row_lock = threading.Lock()
    state = {"je": None, "creates": 0}
    barrier = threading.Barrier(2)
    results: list[dict] = []
    errors: list[BaseException] = []

    def lock_pi(*_a, **_k):
        row_lock.acquire()
        return pi

    def find_je(*_a, **_k):
        return state["je"]

    def fake_create(**kwargs):
        state["creates"] += 1
        time.sleep(0.05)
        je = _JE(
            id=f"je-c-{state['creates']}",
            reference=kwargs.get("reference"),
            lines=[_Line("3001", debit=1000.0)],
        )
        state["je"] = je
        return je

    monkeypatch.setattr(settle, "fetch_supabase_invoice", lambda _id: inv)
    monkeypatch.setattr(settle, "_lock_purchase_invoice", lock_pi)
    monkeypatch.setattr(settle, "_find_settlement_je", find_je)
    monkeypatch.setattr(settle, "create_journal_entry", fake_create)

    def make_db():
        db = MagicMock()

        def commit():
            if row_lock.locked():
                try:
                    row_lock.release()
                except RuntimeError:
                    pass

        def rollback():
            if row_lock.locked():
                try:
                    row_lock.release()
                except RuntimeError:
                    pass

        db.commit.side_effect = commit
        db.rollback.side_effect = rollback
        return db

    def worker():
        try:
            barrier.wait(timeout=5)
            out = settle.settle_ap_invoice(
                make_db(),
                tenant_id="ws-a",
                company_id="co-a",
                invoice_id="inv-c",
                amount=None,
                idempotency_key="same-key",
            )
            results.append(out)
        except BaseException as exc:  # noqa: BLE001 — collect for assertion
            errors.append(exc)
        finally:
            # Duplicate path returns without commit; release simulated FOR UPDATE.
            if row_lock.locked():
                try:
                    row_lock.release()
                except RuntimeError:
                    pass

    t1 = threading.Thread(target=worker)
    t2 = threading.Thread(target=worker)
    t1.start()
    t2.start()
    t1.join(timeout=10)
    t2.join(timeout=10)

    assert not errors, f"workers failed: {errors}"
    assert len(results) == 2
    assert state["creates"] == 1
    assert sum(1 for r in results if r.get("duplicate")) == 1
    assert sum(1 for r in results if not r.get("duplicate")) == 1
    for r in results:
        assert "fully_settled" in r
        assert r["journal_entry_id"] == state["je"].id


def test_reconcile_flags_control_diff(monkeypatch):
    db = MagicMock()
    monkeypatch.setattr(settle, "gl_balance_3001", lambda *a, **k: 5000.0)
    monkeypatch.setattr(
        settle,
        "supporting_open_ap",
        lambda *a, **k: {"total_outstanding": 4800.0, "items": []},
    )

    class _SB:
        def table(self, *_a, **_k):
            return self

        def select(self, *_a, **_k):
            return self

        def eq(self, *_a, **_k):
            return self

        def execute(self):
            return SimpleNamespace(data=[])

    monkeypatch.setattr("app.core.supabase.get_supabase", lambda: _SB())

    q = MagicMock()
    q.join.return_value = q
    q.filter.return_value = q
    q.all.return_value = []
    db.query.return_value = q

    report = settle.reconcile_ap_control(db, tenant_id="ws-a", company_id="co-a", tolerance=1.0)
    assert report["difference"] == 200.0
    assert any(e["code"] == "CONTROL_DIFF" for e in report["exceptions"])
    assert report["default_bank_account_code"] == "1002"


def test_reconcile_flags_ops_paid_without_settle(monkeypatch):
    db = MagicMock()
    monkeypatch.setattr(settle, "gl_balance_3001", lambda *a, **k: 0.0)
    monkeypatch.setattr(
        settle,
        "supporting_open_ap",
        lambda *a, **k: {"total_outstanding": 0.0, "items": []},
    )

    class _SB:
        def table(self, *_a, **_k):
            return self

        def select(self, *_a, **_k):
            return self

        def eq(self, *_a, **_k):
            return self

        order = range = eq

        def execute(self):
            return SimpleNamespace(
                data=[
                    {
                        "id": "inv-paid",
                        "invoice_number": "PAID-1",
                        "payment_status": "paid",
                        "status": "Paid",
                        "total_amount": 200,
                    }
                ]
            )

    monkeypatch.setattr("app.core.supabase.get_supabase", lambda: _SB())

    q = MagicMock()
    q.join.return_value = q
    q.filter.return_value = q
    q.first.return_value = None
    q.all.return_value = []
    db.query.return_value = q

    report = settle.reconcile_ap_control(db, tenant_id="ws-a", company_id="co-a")
    assert any(e["code"] == "OPS_PAID_NO_SETTLE_JE" for e in report["exceptions"])


def test_reconcile_flags_duplicate_settlement_jes(monkeypatch):
    db = MagicMock()
    monkeypatch.setattr(settle, "gl_balance_3001", lambda *a, **k: 0.0)
    monkeypatch.setattr(
        settle,
        "supporting_open_ap",
        lambda *a, **k: {"total_outstanding": 0.0, "items": []},
    )

    class _SB:
        def table(self, *_a, **_k):
            return self

        def select(self, *_a, **_k):
            return self

        def eq(self, *_a, **_k):
            return self

        def execute(self):
            return SimpleNamespace(data=[])

    monkeypatch.setattr("app.core.supabase.get_supabase", lambda: _SB())

    dup_a = _JE(id="je-a", reference="inv-dup|k1")
    dup_b = _JE(id="je-b", reference="inv-dup|k1")
    call_n = {"n": 0}

    def query_side_effect(*_a, **_k):
        call_n["n"] += 1
        q = MagicMock()
        q.join.return_value = q
        q.filter.return_value = q
        # settle_jes query, support numbers query, wrong-account query
        if call_n["n"] == 1:
            q.all.return_value = [dup_a, dup_b]
        else:
            q.all.return_value = []
        q.first.return_value = None
        return q

    db.query.side_effect = query_side_effect
    report = settle.reconcile_ap_control(db, tenant_id="ws-a", company_id="co-a")
    assert any(e["code"] == "DUPLICATE_SETTLEMENT_JE" for e in report["exceptions"])
    assert report["ok"] is False


def test_reconcile_flags_missing_supporting_ap(monkeypatch):
    db = MagicMock()
    monkeypatch.setattr(settle, "gl_balance_3001", lambda *a, **k: 100.0)
    monkeypatch.setattr(
        settle,
        "supporting_open_ap",
        lambda *a, **k: {"total_outstanding": 0.0, "items": []},
    )
    monkeypatch.setattr(
        settle,
        "fetch_supabase_invoice",
        lambda iid: {"id": iid, "invoice_number": "ORPHAN-1"} if iid == "inv-orphan" else None,
    )

    class _SB:
        def table(self, *_a, **_k):
            return self

        def select(self, *_a, **_k):
            return self

        def eq(self, *_a, **_k):
            return self

        def execute(self):
            return SimpleNamespace(data=[])

    monkeypatch.setattr("app.core.supabase.get_supabase", lambda: _SB())

    orphan_je = _JE(id="je-orph", reference="inv-orphan|k1")
    call_n = {"n": 0}

    def query_side_effect(*_a, **_k):
        call_n["n"] += 1
        q = MagicMock()
        q.join.return_value = q
        q.filter.return_value = q
        if call_n["n"] == 1:
            q.all.return_value = [orphan_je]
        else:
            # supporting PI numbers empty
            q.all.return_value = []
        q.first.return_value = None
        return q

    db.query.side_effect = query_side_effect
    report = settle.reconcile_ap_control(db, tenant_id="ws-a", company_id="co-a")
    assert any(e["code"] == "MISSING_SUPPORTING_AP" for e in report["exceptions"])


def test_payment_run_supabase_sync_failure_sets_pending_status(monkeypatch):
    run = SimpleNamespace(
        id="run-1",
        run_number="PR-2026-001",
        workspace_id="ws-a",
        company_id="co-a",
        status="approved",
        payment_date=date.today(),
        bank_account="1002",
        approved_by="approver",
        created_by="maker",
        invoice_ids=["inv-1"],
        journal_entry_id=None,
        executed_at=None,
        extra={},
    )
    item = SimpleNamespace(invoice_id="inv-1", amount_aed=500.0, vendor_name="V")

    db = MagicMock()
    q = MagicMock()
    q.filter.return_value = q
    q.all.return_value = [item]
    q.first.return_value = None
    db.query.return_value = q

    monkeypatch.setattr(payrun, "ensure_payment_runs_table", lambda: None)
    monkeypatch.setattr(
        payrun,
        "_mark_invoice_payment_status",
        lambda **_kw: (_ for _ in ()).throw(RuntimeError("supabase unavailable")),
    )
    monkeypatch.setattr(
        "app.services.ap_settlement_service.settle_ap_invoice",
        lambda *a, **k: {
            "ok": True,
            "journal_entry_id": "je-sync",
            "amount": 500.0,
            "fully_settled": True,
            "bank_account_code": "1002",
        },
    )

    out = payrun.execute_run(db, run)
    assert out.status == "executed_sync_pending"
    assert out.extra["sync_status"] == "failed_retryable"
    assert out.extra["supabase_sync_failures"][0]["invoice_id"] == "inv-1"
    assert out.extra["supabase_sync_failures"][0]["retryable"] is True
    assert out.extra["settlements"]["inv-1"]["amount_settled"] == 500.0


def test_payment_run_partial_abort_records_progress(monkeypatch):
    run = SimpleNamespace(
        id="run-2",
        run_number="PR-2026-002",
        workspace_id="ws-a",
        company_id="co-a",
        status="approved",
        payment_date=date.today(),
        bank_account="1002",
        approved_by="approver",
        created_by="maker",
        invoice_ids=["inv-ok", "inv-bad"],
        journal_entry_id=None,
        executed_at=None,
        extra={},
    )
    items = [
        SimpleNamespace(invoice_id="inv-ok", amount_aed=100.0, vendor_name="A"),
        SimpleNamespace(invoice_id="inv-bad", amount_aed=200.0, vendor_name="B"),
    ]
    db = MagicMock()
    q = MagicMock()
    q.filter.return_value = q
    q.all.return_value = items
    q.first.return_value = None
    db.query.return_value = q
    monkeypatch.setattr(payrun, "ensure_payment_runs_table", lambda: None)

    def settle_side(*_a, **kwargs):
        if kwargs.get("invoice_id") == "inv-bad":
            raise settle.ApSettlementError("SUPPORTING_AP_MISSING", "missing")
        return {
            "ok": True,
            "journal_entry_id": "je-ok",
            "amount": 100.0,
            "fully_settled": True,
            "bank_account_code": "1002",
        }

    monkeypatch.setattr(
        "app.services.ap_settlement_service.settle_ap_invoice",
        settle_side,
    )
    monkeypatch.setattr(
        "app.services.ap_settlement_service.ApSettlementError",
        settle.ApSettlementError,
    )

    monkeypatch.setattr(
        payrun, "_mark_invoice_payment_status", lambda **_kw: {"ok": True, "rows": 1}
    )

    with pytest.raises(ValueError) as ei:
        payrun.execute_run(db, run)
    assert "SUPPORTING_AP_MISSING" in str(ei.value)
    assert run.status == "execute_aborted"
    assert run.extra.get("execute_aborted", {}).get("invoice_id") == "inv-bad"
    assert run.extra.get("settlement_journal_entry_ids") == ["je-ok"]
    assert run.extra["settlements"]["inv-ok"]["amount_settled"] == 100.0

    # Bank file must be blocked — must not export original amounts for both invoices.
    with pytest.raises(ValueError) as bank_ei:
        payrun.build_bank_file_csv(db, run)
    assert "execute_aborted" in str(bank_ei.value).lower() or "blocked" in str(bank_ei.value).lower()


def test_remittance_and_bank_use_settled_not_invoice_gross():
    """Invoice gross 1000, actual settlement 600 — exports must show 600 paid."""
    run = SimpleNamespace(
        id="run-remit",
        run_number="PR-2026-003",
        status="executed",
        executed_at=None,
        workspace_id="ws-a",
        company_id="co-a",
        extra={
            "line_details": {
                "inv-9": {
                    "invoice_number": "SUP-INV-9",
                    "net_amount": 952.38,
                    "vat_amount": 47.62,
                    "gross_amount": 1000.0,
                    "vendor_name": "Vendor Nine",
                }
            },
            "settlements": {
                "inv-9": {
                    "amount_settled": 600.0,
                    "fully_settled": True,
                    "journal_entry_id": "je-600",
                }
            },
        },
    )
    item = SimpleNamespace(invoice_id="inv-9", amount_aed=1000.0, vendor_name="Vendor Nine")
    db = MagicMock()
    q = MagicMock()
    q.filter.return_value = q
    q.all.return_value = [item]
    db.query.return_value = q

    remit = payrun.build_remittance_csv(db, run)
    header = remit.splitlines()[0]
    row = remit.splitlines()[1]
    assert "invoice_gross_amount" in header
    assert "amount_paid" in header
    assert "SUP-INV-9" in row
    assert "1000.00" in row  # invoice gross retained
    assert "600.00" in row  # amount paid = settled

    from unittest.mock import patch

    with patch.object(payrun, "vendor_iban_map", return_value={}):
        bank = payrun.build_bank_file_csv(db, run)
    bank_row = bank.splitlines()[1]
    assert "600.00" in bank_row
    assert "1000.00" not in bank_row


def test_mark_invoice_payment_status_zero_rows_fails(monkeypatch):
    class _Res:
        def __init__(self, data):
            self.data = data

    class _Q:
        def __init__(self):
            self._filters = {}

        def update(self, *_a, **_k):
            return self

        def eq(self, k, v):
            self._filters[k] = v
            return self

        def select(self, *_a, **_k):
            return self

        def execute(self):
            return _Res([])

    class _SB:
        def table(self, *_a, **_k):
            return _Q()

    monkeypatch.setattr("app.core.supabase.get_supabase", lambda: _SB())
    with pytest.raises(payrun.SupabaseSyncUpdateError) as ei:
        payrun._mark_invoice_payment_status(
            invoice_id="inv-z",
            company_id="co-a",
            workspace_id="ws-a",
            payload={"payment_status": "paid"},
        )
    assert ei.value.code == "SYNC_ZERO_ROWS"


def test_mark_invoice_payment_status_one_row_ok(monkeypatch):
    class _Res:
        def __init__(self, data):
            self.data = data

    class _Q:
        def update(self, *_a, **_k):
            return self

        def eq(self, *_a, **_k):
            return self

        def select(self, *_a, **_k):
            return self

        def execute(self):
            return _Res([{"id": "inv-1"}])

    class _SB:
        def table(self, *_a, **_k):
            return _Q()

    monkeypatch.setattr("app.core.supabase.get_supabase", lambda: _SB())
    out = payrun._mark_invoice_payment_status(
        invoice_id="inv-1",
        company_id="co-a",
        workspace_id="ws-a",
        payload={"payment_status": "paid"},
    )
    assert out["rows"] == 1


def test_mark_invoice_payment_status_multiple_rows_fails(monkeypatch):
    class _Res:
        def __init__(self, data):
            self.data = data

    class _Q:
        def update(self, *_a, **_k):
            return self

        def eq(self, *_a, **_k):
            return self

        def select(self, *_a, **_k):
            return self

        def execute(self):
            return _Res([{"id": "a"}, {"id": "b"}])

    class _SB:
        def table(self, *_a, **_k):
            return _Q()

    monkeypatch.setattr("app.core.supabase.get_supabase", lambda: _SB())
    with pytest.raises(payrun.SupabaseSyncUpdateError) as ei:
        payrun._mark_invoice_payment_status(
            invoice_id="inv-m",
            company_id="co-a",
            workspace_id="ws-a",
            payload={"payment_status": "paid"},
        )
    assert ei.value.code == "SYNC_MULTIPLE_ROWS"


def test_mark_zero_workspace_rows_does_not_company_only_fallback(monkeypatch):
    """Cross-workspace safety: zero rows on workspace filter must not update via company-only."""
    class _Res:
        def __init__(self, data):
            self.data = data

    update_scopes: list[set[str]] = []

    class _Q:
        def __init__(self):
            self._filters: dict[str, str] = {}
            self._is_update = False

        def update(self, *_a, **_k):
            self._is_update = True
            self._filters = {}
            return self

        def select(self, *_a, **_k):
            return self

        def eq(self, k, v):
            self._filters[k] = v
            return self

        def limit(self, *_a, **_k):
            return self

        def execute(self):
            if self._is_update:
                update_scopes.append(set(self._filters.keys()))
                # Workspace-filtered update matches nothing (invoice is on another workspace).
                # Company-only would wrongly match — that path must never run.
                if "workspace_id" in self._filters:
                    return _Res([])
                return _Res([{"id": "inv-cross"}])
            return _Res(
                [
                    {
                        "id": "inv-cross",
                        "company_id": "co-a",
                        "workspace_id": "ws-b",
                    }
                ]
            )

    class _SB:
        def table(self, *_a, **_k):
            return _Q()

    monkeypatch.setattr("app.core.supabase.get_supabase", lambda: _SB())
    with pytest.raises(payrun.SupabaseSyncUpdateError) as ei:
        payrun._mark_invoice_payment_status(
            invoice_id="inv-cross",
            company_id="co-a",
            workspace_id="ws-a",
            payload={"payment_status": "paid"},
        )
    assert ei.value.code == "SYNC_ZERO_ROWS"
    assert len(update_scopes) == 1
    assert "workspace_id" in update_scopes[0]
    assert update_scopes[0] == {"id", "company_id", "workspace_id"}


def test_mark_missing_workspace_column_rejects_cross_workspace_invoice(monkeypatch):
    """Schema without workspace_id column: ownership check must fail closed on mismatch."""
    class _Res:
        def __init__(self, data):
            self.data = data

    updated = {"n": 0}

    class _Q:
        def __init__(self):
            self._filters = {}
            self._is_update = False

        def update(self, *_a, **_k):
            self._is_update = True
            return self

        def select(self, *_a, **_k):
            return self

        def eq(self, k, v):
            self._filters[k] = v
            return self

        def limit(self, *_a, **_k):
            return self

        def execute(self):
            if self._is_update and "workspace_id" in self._filters:
                raise RuntimeError("Could not find the 'workspace_id' column of 'invoices'")
            if self._is_update:
                updated["n"] += 1
                return _Res([{"id": "inv-x"}])
            # Ownership fetch — invoice belongs to ws-b
            return _Res(
                [{"id": "inv-x", "company_id": "co-a", "workspace_id": "ws-b"}]
            )

    class _SB:
        def table(self, *_a, **_k):
            return _Q()

    monkeypatch.setattr("app.core.supabase.get_supabase", lambda: _SB())
    with pytest.raises(payrun.SupabaseSyncUpdateError) as ei:
        payrun._mark_invoice_payment_status(
            invoice_id="inv-x",
            company_id="co-a",
            workspace_id="ws-a",
            payload={"payment_status": "paid"},
        )
    assert ei.value.code == "SYNC_WORKSPACE_MISMATCH"
    assert updated["n"] == 0


def test_retry_sync_retains_failure_on_zero_rows(monkeypatch):
    run = SimpleNamespace(
        id="run-z",
        run_number="PR-Z",
        workspace_id="ws-a",
        company_id="co-a",
        status="executed_sync_pending",
        extra={
            "settlements": {"inv-1": {"amount_settled": 50.0, "fully_settled": True}},
            "supabase_sync_failures": [
                {
                    "invoice_id": "inv-1",
                    "retryable": True,
                    "fully_settled": True,
                    "target_payment_status": "paid",
                }
            ],
            "sync_status": "failed_retryable",
        },
    )
    db = MagicMock()
    monkeypatch.setattr(payrun, "ensure_payment_runs_table", lambda: None)

    def zero(**_kw):
        raise payrun.SupabaseSyncUpdateError("SYNC_ZERO_ROWS", "zero")

    monkeypatch.setattr(payrun, "_mark_invoice_payment_status", zero)
    out = payrun.retry_supabase_sync(db, run)
    assert out.status == "executed_sync_pending"
    assert out.extra["sync_status"] == "failed_retryable"
    assert out.extra["supabase_sync_failures"][0]["invoice_id"] == "inv-1"


def test_retry_supabase_sync_no_second_je(monkeypatch):
    run = SimpleNamespace(
        id="run-retry",
        run_number="PR-2026-R",
        workspace_id="ws-a",
        company_id="co-a",
        status="executed_sync_pending",
        extra={
            "settlements": {
                "inv-1": {
                    "amount_settled": 500.0,
                    "fully_settled": True,
                    "journal_entry_id": "je-existing",
                }
            },
            "supabase_sync_failures": [
                {
                    "invoice_id": "inv-1",
                    "error": "timeout",
                    "retryable": True,
                    "fully_settled": True,
                    "target_payment_status": "paid",
                    "journal_entry_id": "je-existing",
                }
            ],
            "sync_status": "failed_retryable",
        },
    )
    db = MagicMock()
    q = MagicMock()
    q.filter.return_value = q
    q.first.return_value = None
    db.query.return_value = q
    monkeypatch.setattr(payrun, "ensure_payment_runs_table", lambda: None)
    settle_calls = {"n": 0}

    def no_settle(*_a, **_k):
        settle_calls["n"] += 1
        raise AssertionError("retry must not settle again")

    monkeypatch.setattr("app.services.ap_settlement_service.settle_ap_invoice", no_settle)
    monkeypatch.setattr(
        payrun,
        "_mark_invoice_payment_status",
        lambda **_kw: None,
    )
    out = payrun.retry_supabase_sync(db, run)
    assert settle_calls["n"] == 0
    assert out.status == "executed"
    assert out.extra["sync_status"] == "ok"
    assert out.extra["sync_retry_attempts"]


def test_execute_run_passes_amount_none(monkeypatch):
    """Payment-run must not pass original item amount into settlement."""
    run = SimpleNamespace(
        id="run-3",
        run_number="PR-2026-004",
        workspace_id="ws-a",
        company_id="co-a",
        status="approved",
        payment_date=date.today(),
        bank_account="1002",
        approved_by="a",
        created_by="m",
        invoice_ids=["inv-amt"],
        journal_entry_id=None,
        executed_at=None,
        extra={},
    )
    item = SimpleNamespace(invoice_id="inv-amt", amount_aed=1000.0, vendor_name="V")
    db = MagicMock()
    q = MagicMock()
    q.filter.return_value = q
    q.all.return_value = [item]
    q.first.return_value = None
    db.query.return_value = q
    monkeypatch.setattr(payrun, "ensure_payment_runs_table", lambda: None)
    seen = {}

    def capture(*_a, **kwargs):
        seen.update(kwargs)
        return {
            "ok": True,
            "journal_entry_id": "je-a",
            "amount": 600.0,
            "fully_settled": True,
        }

    monkeypatch.setattr("app.services.ap_settlement_service.settle_ap_invoice", capture)
    monkeypatch.setattr(payrun, "_mark_invoice_payment_status", lambda **_kw: None)
    out = payrun.execute_run(db, run)
    assert seen.get("amount") is None
    assert seen.get("bank_account_code") == "1002"
    assert out.status == "executed"
    assert out.extra["settlements"]["inv-amt"]["amount_settled"] == 600.0
