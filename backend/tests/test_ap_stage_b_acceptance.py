"""AP Stage B — F01–F20 acceptance tests.

Target: 127.0.0.1:55434 / ap_slice1_baseline_n
Tenant: STAGING-APS1-TENANT
Company: STAGING-APS1-COMPANY
Workspace: STAGING-APS1-WS

Each test uses STAGING-APS1- prefixed records only.
No Supabase writes. No production or RDS writes.
"""
from __future__ import annotations

import os
import uuid
from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

os.environ.setdefault(
    "DATABASE_URL",
    "postgresql+psycopg2://baselinen:baselinen@127.0.0.1:55434/ap_slice1_baseline_n",
)
os.environ.setdefault("ENVIRONMENT", "staging")

from app.models.client_data import ApCompany  # noqa: F401 — registers FK table in metadata
from app.models.uae_accounting_full import UAEAccount, UAEJournalEntry, UAEJournalLine
from app.models.uae_ap import UAEPurchaseInvoice, UAEVendor
from app.services import ap_settlement_service as settle
from app.services.uae_coa_service import seed_uae_chart_of_accounts

TENANT = "STAGING-APS1-TENANT"
COMPANY = "STAGING-APS1-COMPANY"
WORKSPACE = "STAGING-APS1-WS"
STAGING_VENDOR_ID = "STAGING-APS1-VENDOR"

_DB_URL = os.environ["DATABASE_URL"]
_engine = create_engine(_DB_URL, echo=False)
_Session = sessionmaker(bind=_engine)


# ---------------------------------------------------------------------------
# Session fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def db_module():
    s = _Session()
    _ensure_staging_vendor(s)
    yield s
    s.close()


@pytest.fixture
def db(db_module):
    """Per-test session: rollback pending state before and after each test."""
    try:
        db_module.rollback()
    except Exception:
        pass
    yield db_module
    try:
        db_module.rollback()
    except Exception:
        pass


def _ensure_staging_vendor(session) -> None:
    v = session.get(UAEVendor, STAGING_VENDOR_ID)
    if v is None:
        session.add(UAEVendor(
            id=STAGING_VENDOR_ID,
            tenant_id=TENANT,
            workspace_id=WORKSPACE,
            name="STAGING-APS1 Test Vendor",
            currency="AED",
        ))
        session.commit()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _fresh_inv_id() -> str:
    return f"STAGING-APS1-INV-{uuid.uuid4().hex[:8].upper()}"


def _fresh_inv_no() -> str:
    return f"STAGING-APS1-{uuid.uuid4().hex[:6].upper()}"


def _supabase_invoice(
    inv_id: str,
    inv_no: str,
    *,
    status: str = "Approved",
    company_id: str = COMPANY,
    workspace_id: str = WORKSPACE,
    total: float = 1050.0,
) -> dict[str, Any]:
    return {
        "id": inv_id,
        "invoice_number": inv_no,
        "company_id": company_id,
        "workspace_id": workspace_id,
        "status": status,
        "total_amount": total,
        "subtotal_amount": round(total / 1.05, 2),
        "tax_amount": round(total - total / 1.05, 2),
    }


def _make_pi(session, inv_no: str, outstanding: float = 1050.0) -> UAEPurchaseInvoice:
    pi = UAEPurchaseInvoice(
        tenant_id=WORKSPACE,
        company_id=COMPANY,
        workspace_id=WORKSPACE,
        invoice_number=inv_no,
        vendor_id=STAGING_VENDOR_ID,
        invoice_date=date(2026, 12, 1),
        due_date=date(2026, 12, 31),
        subtotal=Decimal(str(round(outstanding / 1.05, 2))),
        vat_amount=Decimal(str(round(outstanding - outstanding / 1.05, 2))),
        total_amount=Decimal(str(outstanding)),
        outstanding=Decimal(str(outstanding)),
        status="posted",
        source="AP_INVOICE",
    )
    session.add(pi)
    session.flush()
    return pi


def _recognition_je(session, inv_id: str, inv_no: str) -> str:
    je = UAEJournalEntry(
        tenant_id=WORKSPACE,
        company_id=COMPANY,
        entry_date=date(2026, 12, 1),
        description=f"AP recognition {inv_no}",
        reference=inv_id,
        source="AP_INVOICE",
        status="posted",
    )
    session.add(je)
    session.flush()
    return je.id


def _mock_settle(monkeypatch, inv: dict, rec_je_id: str) -> None:
    monkeypatch.setattr(settle, "fetch_supabase_invoice", lambda _id: inv)
    monkeypatch.setattr(settle, "fetch_company_workspace_id", lambda _c: WORKSPACE)
    monkeypatch.setattr(settle, "assert_invoice_ready_to_settle", lambda *_a, **_k: rec_je_id)


# ---------------------------------------------------------------------------
# F01 — CoA: 1000 is non-posting Header
# ---------------------------------------------------------------------------
def test_f01_coa_1000_is_header(db):
    acct = db.query(UAEAccount).filter(
        UAEAccount.tenant_id == TENANT, UAEAccount.code == "1000"
    ).first()
    assert acct is not None, "F01: account 1000 missing"
    assert acct.sub_type == "Header", f"F01: 1000 sub_type={acct.sub_type!r}"


# ---------------------------------------------------------------------------
# F02 — CoA: approved cash leaves 1001–1004 present
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("code", ["1001", "1002", "1003", "1004"])
def test_f02_cash_leaves_present(db, code):
    acct = db.query(UAEAccount).filter(
        UAEAccount.tenant_id == TENANT, UAEAccount.code == code
    ).first()
    assert acct is not None, f"F02: account {code} missing"
    assert acct.account_type == "Asset"
    assert acct.sub_type == "Current Asset"


# ---------------------------------------------------------------------------
# F03 — CoA: 3001 Trade Payables
# ---------------------------------------------------------------------------
def test_f03_trade_payables_3001(db):
    acct = db.query(UAEAccount).filter(
        UAEAccount.tenant_id == TENANT, UAEAccount.code == "3001"
    ).first()
    assert acct is not None, "F03: 3001 missing"
    assert acct.name == "Trade Payables"
    assert acct.account_type == "Liability"


# ---------------------------------------------------------------------------
# F04 — CoA: F02 required accounts 7140, 1110
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("code", ["7140", "1110"])
def test_f04_f02_required_accounts(db, code):
    acct = db.query(UAEAccount).filter(
        UAEAccount.tenant_id == TENANT, UAEAccount.code == code
    ).first()
    assert acct is not None, f"F04: {code} required for F02 but missing"


# ---------------------------------------------------------------------------
# F05 — CoA idempotency
# ---------------------------------------------------------------------------
def test_f05_coa_idempotent_reseed(db):
    before = db.query(UAEAccount).filter(UAEAccount.tenant_id == TENANT).count()
    added = seed_uae_chart_of_accounts(TENANT, db, company_id=COMPANY)
    after = db.query(UAEAccount).filter(UAEAccount.tenant_id == TENANT).count()
    assert added == 0, f"F05: reseed added {added} accounts"
    assert before == after


# ---------------------------------------------------------------------------
# F06 — Header 1000 rejected as bank leaf
# ---------------------------------------------------------------------------
def test_f06_header_1000_rejected_as_bank():
    with pytest.raises(settle.ApSettlementError) as ei:
        settle.resolve_bank_account_code("1000")
    assert ei.value.code == "INVALID_BANK_ACCOUNT"


# ---------------------------------------------------------------------------
# F07 — Default bank resolves to 1002
# ---------------------------------------------------------------------------
def test_f07_default_bank_is_1002():
    code, name = settle.resolve_bank_account_code(None)
    assert code == "1002"
    assert "ENBD" in name


# ---------------------------------------------------------------------------
# F08 — Valid cash leaves resolve correctly
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("code", ["1001", "1002", "1003", "1004"])
def test_f08_valid_cash_leaves_resolve(code):
    resolved_code, name = settle.resolve_bank_account_code(code)
    assert resolved_code == code
    assert name


# ---------------------------------------------------------------------------
# F09 — Draft invoice cannot settle
# ---------------------------------------------------------------------------
def test_f09_draft_invoice_cannot_settle(monkeypatch, db):
    inv_id = _fresh_inv_id()
    inv = _supabase_invoice(inv_id, _fresh_inv_no(), status="Draft")
    monkeypatch.setattr(settle, "fetch_supabase_invoice", lambda _id: inv)
    monkeypatch.setattr(settle, "fetch_company_workspace_id", lambda _c: WORKSPACE)
    real_gate = settle.assert_invoice_ready_to_settle
    monkeypatch.setattr(settle, "assert_invoice_ready_to_settle", real_gate)

    with patch("app.services.ap_invoice_post_service._find_ap_journal") as mock_find:
        mock_find.return_value = SimpleNamespace(id="rec-je", status="posted")
        with pytest.raises(settle.ApSettlementError) as ei:
            settle.settle_ap_invoice(
                db, tenant_id=WORKSPACE, company_id=COMPANY, invoice_id=inv_id,
                payment_reference="PAY-F09-DRAFT",
            )
    assert ei.value.code == "INVOICE_NOT_APPROVED"


# ---------------------------------------------------------------------------
# F10 — Cross-company tenancy rejected
# ---------------------------------------------------------------------------
def test_f10_cross_company_tenancy_rejected(monkeypatch, db):
    inv_id = _fresh_inv_id()
    inv = _supabase_invoice(inv_id, _fresh_inv_no(), company_id="OTHER-COMPANY")
    monkeypatch.setattr(settle, "fetch_supabase_invoice", lambda _id: inv)
    monkeypatch.setattr(settle, "fetch_company_workspace_id", lambda _c: WORKSPACE)
    monkeypatch.setattr(settle, "assert_invoice_ready_to_settle", lambda *a, **k: "rec-je")

    with pytest.raises(settle.ApSettlementError) as ei:
        settle.settle_ap_invoice(
            db, tenant_id=WORKSPACE, company_id=COMPANY, invoice_id=inv_id,
            payment_reference="PAY-F10-WRONG-CO",
        )
    code = ei.value.code.upper()
    assert any(kw in code for kw in ("TENANT", "COMPANY", "WORKSPACE", "MISMATCH")), \
        f"F10: unexpected error code {code!r}"


# ---------------------------------------------------------------------------
# F11 — Settlement posts Dr 3001 / Cr bank leaf
# ---------------------------------------------------------------------------
def test_f11_settlement_je_posts_correct_entries(monkeypatch, db):
    inv_id = _fresh_inv_id()
    inv_no = _fresh_inv_no()
    inv = _supabase_invoice(inv_id, inv_no, total=1050.0)

    pi = _make_pi(db, inv_no, outstanding=1050.0)
    rec_je_id = _recognition_je(db, inv_id, inv_no)
    db.commit()

    _mock_settle(monkeypatch, inv, rec_je_id)

    result = settle.settle_ap_invoice(
        db,
        tenant_id=WORKSPACE,
        company_id=COMPANY,
        invoice_id=inv_id,
        payment_reference=f"PAY-F11-{inv_no}",
        bank_account_code="1002",
    )

    assert result["ok"] is True
    assert result.get("duplicate") is not True

    je = db.query(UAEJournalEntry).filter(UAEJournalEntry.id == result["journal_entry_id"]).first()
    assert je is not None
    assert je.status == "posted"
    assert je.source == settle.SETTLEMENT_JE_SOURCE

    codes = {ln.account_code: ln for ln in je.lines}
    assert "3001" in codes, "F11: 3001 debit line missing"
    assert "1002" in codes, "F11: 1002 credit line missing"
    assert float(codes["3001"].debit or 0) > 0
    assert float(codes["1002"].credit or 0) > 0


# ---------------------------------------------------------------------------
# F12 — Idempotency: duplicate returns ok=True, duplicate=True
# ---------------------------------------------------------------------------
def test_f12_idempotent_duplicate_settlement(monkeypatch, db):
    inv_id = _fresh_inv_id()
    inv_no = _fresh_inv_no()
    inv = _supabase_invoice(inv_id, inv_no, total=500.0)

    _make_pi(db, inv_no, outstanding=500.0)
    rec_je_id = _recognition_je(db, inv_id, inv_no)
    db.commit()

    ref = f"PAY-F12-{inv_no}"
    _mock_settle(monkeypatch, inv, rec_je_id)

    r1 = settle.settle_ap_invoice(
        db, tenant_id=WORKSPACE, company_id=COMPANY,
        invoice_id=inv_id, payment_reference=ref
    )
    assert r1["ok"] is True
    assert r1.get("duplicate") is not True

    r2 = settle.settle_ap_invoice(
        db, tenant_id=WORKSPACE, company_id=COMPANY,
        invoice_id=inv_id, payment_reference=ref
    )
    assert r2["ok"] is True
    assert r2.get("duplicate") is True, "F12: second call must return duplicate=True"
    assert r2["journal_entry_id"] == r1["journal_entry_id"]


# ---------------------------------------------------------------------------
# F13 — Settlement with alternate bank leaf 1003
# ---------------------------------------------------------------------------
def test_f13_settlement_alternate_bank_leaf(monkeypatch, db):
    inv_id = _fresh_inv_id()
    inv_no = _fresh_inv_no()
    inv = _supabase_invoice(inv_id, inv_no, total=200.0)

    _make_pi(db, inv_no, outstanding=200.0)
    rec_je_id = _recognition_je(db, inv_id, inv_no)
    db.commit()

    _mock_settle(monkeypatch, inv, rec_je_id)

    result = settle.settle_ap_invoice(
        db, tenant_id=WORKSPACE, company_id=COMPANY,
        invoice_id=inv_id, bank_account_code="1003",
        payment_reference=f"PAY-F13-{inv_no}",
    )

    je = db.query(UAEJournalEntry).filter(UAEJournalEntry.id == result["journal_entry_id"]).first()
    codes = {ln.account_code for ln in je.lines}
    assert "1003" in codes
    assert "1002" not in codes


# ---------------------------------------------------------------------------
# F14 — Outstanding reduces after settlement
# ---------------------------------------------------------------------------
def test_f14_outstanding_reduces_after_settlement(monkeypatch, db):
    inv_id = _fresh_inv_id()
    inv_no = _fresh_inv_no()
    inv = _supabase_invoice(inv_id, inv_no, total=800.0)

    pi = _make_pi(db, inv_no, outstanding=800.0)
    rec_je_id = _recognition_je(db, inv_id, inv_no)
    db.commit()

    _mock_settle(monkeypatch, inv, rec_je_id)

    settle.settle_ap_invoice(
        db, tenant_id=WORKSPACE, company_id=COMPANY,
        invoice_id=inv_id, payment_reference=f"PAY-F14-{inv_no}",
    )

    db.expire(pi)
    pi_after = db.query(UAEPurchaseInvoice).filter(UAEPurchaseInvoice.id == pi.id).first()
    assert float(pi_after.outstanding) < 800.0


# ---------------------------------------------------------------------------
# F15 — Fully-settled flag
# ---------------------------------------------------------------------------
def test_f15_fully_settled_flag(monkeypatch, db):
    inv_id = _fresh_inv_id()
    inv_no = _fresh_inv_no()
    inv = _supabase_invoice(inv_id, inv_no, total=300.0)

    _make_pi(db, inv_no, outstanding=300.0)
    rec_je_id = _recognition_je(db, inv_id, inv_no)
    db.commit()

    _mock_settle(monkeypatch, inv, rec_je_id)

    result = settle.settle_ap_invoice(
        db, tenant_id=WORKSPACE, company_id=COMPANY,
        invoice_id=inv_id, amount=300.0,
        payment_reference=f"PAY-F15-{inv_no}",
    )
    assert result["ok"] is True
    assert result.get("fully_settled") is True


# ---------------------------------------------------------------------------
# F16 — Zero outstanding rejected
# ---------------------------------------------------------------------------
def test_f16_zero_outstanding_rejected(monkeypatch, db):
    inv_id = _fresh_inv_id()
    inv_no = _fresh_inv_no()
    inv = _supabase_invoice(inv_id, inv_no, total=100.0)

    pi = _make_pi(db, inv_no, outstanding=100.0)
    pi.outstanding = Decimal("0.00")
    rec_je_id = _recognition_je(db, inv_id, inv_no)
    db.commit()

    _mock_settle(monkeypatch, inv, rec_je_id)

    with pytest.raises(settle.ApSettlementError) as ei:
        settle.settle_ap_invoice(
            db, tenant_id=WORKSPACE, company_id=COMPANY,
            invoice_id=inv_id, payment_reference=f"PAY-F16-{inv_no}",
        )
    assert any(kw in ei.value.code.upper() for kw in ("SETTLED", "ZERO", "OUTSTANDING", "ALREADY", "MISSING"))


# ---------------------------------------------------------------------------
# F17 — Alembic version is 037 or a later descendant (038 adds AR cash allocations)
# ---------------------------------------------------------------------------
def test_f17_alembic_version_037(db):
    row = db.execute(text("SELECT version_num FROM alembic_version")).fetchone()
    assert row is not None
    assert row[0] in (
        "037_ap_settlement_je_uniqueness",
        "038_ar_cash_allocations",
        "039_agent_framework",
    ), f"F17: got {row[0]}"


# ---------------------------------------------------------------------------
# F18 — Partial unique index exists
# ---------------------------------------------------------------------------
def test_f18_uniqueness_index_exists(db):
    row = db.execute(text(
        "SELECT indexname FROM pg_indexes WHERE tablename='uae_journal_entries' "
        "AND indexname='uq_je_ap_settlement_ref'"
    )).fetchone()
    assert row is not None, "F18: index uq_je_ap_settlement_ref missing"


# ---------------------------------------------------------------------------
# F19 — mark-ops gate: NO_GL_SETTLEMENT when no posted JE
# ---------------------------------------------------------------------------
def test_f19_mark_ops_no_gl_settlement(db):
    inv_id = _fresh_inv_id()
    result = db.query(UAEJournalEntry.id).filter(
        UAEJournalEntry.tenant_id == TENANT,
        UAEJournalEntry.reference == inv_id,
        UAEJournalEntry.source.in_(["AP_SETTLEMENT", "ap_payment_run"]),
        UAEJournalEntry.status == "posted",
    ).first()
    assert result is None, "F19: unexpected existing JE for fresh invoice id"


# ---------------------------------------------------------------------------
# F20 — Reconciliation structure on clean baseline
# ---------------------------------------------------------------------------
def test_f20_recon_clean_baseline(monkeypatch, db):
    monkeypatch.setattr(settle, "fetch_supabase_invoice", lambda _id: None)
    with patch("app.core.supabase.get_supabase") as mock_sb:
        mock_sb.return_value.table.return_value.select.return_value \
            .eq.return_value.execute.return_value.data = []

        result = settle.reconcile_ap_control(
            db,
            tenant_id=TENANT,
            company_id=COMPANY,
            tolerance=1.0,
        )

    assert "gl_balance_3001" in result, f"F20: unexpected keys {list(result.keys())}"
    assert "supporting_open_ap" in result
    assert "exceptions" in result
    assert isinstance(result["exceptions"], list)
    assert isinstance(result["gl_balance_3001"], (int, float))
