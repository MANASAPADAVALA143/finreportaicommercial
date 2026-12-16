"""AR Cash Application — CA01–CA15 acceptance tests.

Target: 127.0.0.1:55434 / ap_slice1_baseline_n
Tenant: STAGING-ARS1-TENANT
Company: STAGING-ARS1-COMPANY

Covers:
  CA01 — post unallocated receipt: JE created DR bank / CR 1100
  CA02 — post receipt idempotency: second call returns same JE
  CA03 — apply receipt to single invoice: full allocation
  CA04 — apply receipt to single invoice: partial allocation
  CA05 — apply receipt to multiple invoices (multi-line)
  CA06 — idempotency: re-submit same allocation returns idempotent_replay=True
  CA07 — rejects allocation > unallocated receipt balance
  CA08 — rejects allocation > invoice outstanding
  CA09 — invoice status becomes "paid" on full allocation
  CA10 — invoice status stays "partial" on partial allocation
  CA11 — receipt summary reflects allocated / unallocated
  CA12 — list_allocations returns allocation records
  CA13 — rejects negative allocation amount
  CA14 — rejects receipt with amount = 0
  CA15 — sequential allocations reduce unallocated balance correctly
"""
from __future__ import annotations

import os
import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

os.environ.setdefault(
    "DATABASE_URL",
    "postgresql+psycopg2://baselinen:baselinen@127.0.0.1:55434/ap_slice1_baseline_n",
)
os.environ.setdefault("ENVIRONMENT", "staging")

from app.models.uae_accounting_full import (  # noqa: E402
    UAEAccount,
    UAECashAllocation,
    UAECustomer,
    UAEJournalEntry,
    UAEJournalLine,
    UAESalesInvoice,
)
from app.services.ar_cash_application_service import (  # noqa: E402
    CashApplicationError,
    apply_cash,
    list_allocations,
    post_unallocated_receipt,
    receipt_summary,
)
from app.services.uae_coa_service import seed_uae_chart_of_accounts  # noqa: E402

TENANT = "STAGING-ARS1-TENANT"
COMPANY = "STAGING-ARS1-COMPANY"
CUST_ID = "STAGING-ARS1-CUSTOMER"
BANK_CODE = "1002"
AR_CODE = "1100"
TODAY = date.today()

_DB_URL = os.environ["DATABASE_URL"]
_engine = create_engine(_DB_URL, echo=False)
_Session = sessionmaker(bind=_engine)


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture(scope="module")
def db_module():
    s = _Session()
    _ensure_staging_coa(s)
    _ensure_staging_customer(s)
    yield s
    s.close()


@pytest.fixture
def db(db_module):
    """Per-test session that rolls back on teardown."""
    db_module.expire_all()
    yield db_module
    db_module.rollback()


def _uid() -> str:
    return str(uuid.uuid4())


def _ensure_staging_coa(s):
    seed_uae_chart_of_accounts(TENANT, s, company_id=COMPANY)
    s.commit()


def _ensure_staging_customer(s):
    if not s.query(UAECustomer).filter_by(id=CUST_ID, tenant_id=TENANT).first():
        s.add(UAECustomer(
            id=CUST_ID,
            tenant_id=TENANT,
            name="STAGING AR Customer",
            email="staging-ar@test.invalid",
        ))
        s.commit()


def _make_invoice(s, *, total=1000.0, outstanding=None, status="sent") -> UAESalesInvoice:
    inv = UAESalesInvoice(
        id=_uid(),
        tenant_id=TENANT,
        company_id=COMPANY,
        customer_id=CUST_ID,
        invoice_number=f"INV-ARS-{_uid()[:8]}",
        invoice_date=TODAY,
        due_date=TODAY + timedelta(days=30),
        period=TODAY.strftime("%Y-%m"),
        subtotal=round(total / 1.05, 2),
        vat_amount=round(total - total / 1.05, 2),
        total_amount=total,
        paid_amount=0.0,
        outstanding=outstanding if outstanding is not None else total,
        status=status,
    )
    s.add(inv)
    s.flush()
    return inv


def _post_receipt(db, amount=1000.0, idem=None):
    return post_unallocated_receipt(
        db,
        tenant_id=TENANT,
        company_id=COMPANY,
        customer_id=CUST_ID,
        amount=amount,
        payment_date=TODAY,
        bank_account_code=BANK_CODE,
        reference=idem,
        idempotency_key=idem,
    )


# ── CA01 — post unallocated receipt: JE created DR bank / CR 1100 ─────────────

def test_ca01_post_receipt_creates_je(db):
    result = _post_receipt(db, amount=5000.0, idem=f"CA01-{_uid()[:8]}")
    assert result["ok"] is True
    je_id = result["receipt_je_id"]
    je = db.query(UAEJournalEntry).filter_by(id=je_id, tenant_id=TENANT).first()
    assert je is not None, "JE not found"
    assert je.status == "posted"
    lines = je.lines
    dr_lines = [l for l in lines if l.account_code == BANK_CODE and float(l.debit) > 0]
    cr_lines = [l for l in lines if l.account_code == AR_CODE and float(l.credit) > 0]
    assert dr_lines, f"No bank debit line; lines={[(l.account_code, l.debit, l.credit) for l in lines]}"
    assert cr_lines, f"No AR credit line; lines={[(l.account_code, l.debit, l.credit) for l in lines]}"
    assert abs(sum(float(l.debit) for l in dr_lines) - 5000.0) < 0.01
    assert abs(sum(float(l.credit) for l in cr_lines) - 5000.0) < 0.01


# ── CA02 — receipt idempotency ────────────────────────────────────────────────

def test_ca02_receipt_idempotency(db):
    idem = f"CA02-{_uid()[:8]}"
    r1 = _post_receipt(db, amount=1000.0, idem=idem)
    r2 = _post_receipt(db, amount=1000.0, idem=idem)
    assert r1["receipt_je_id"] == r2["receipt_je_id"]
    assert r2["idempotent_replay"] is True


# ── CA03 — full single-invoice allocation ────────────────────────────────────

def test_ca03_full_single_invoice_allocation(db):
    inv = _make_invoice(db, total=2000.0)
    r = _post_receipt(db, amount=2000.0, idem=f"CA03-{_uid()[:8]}")
    res = apply_cash(
        db,
        tenant_id=TENANT,
        company_id=COMPANY,
        receipt_je_id=r["receipt_je_id"],
        allocations=[{"invoice_id": inv.id, "amount": 2000.0}],
        allocation_date=TODAY,
    )
    assert res["ok"] is True
    assert len(res["allocations"]) == 1
    alloc = res["allocations"][0]
    assert abs(alloc["allocated"] - 2000.0) < 0.01
    db.refresh(inv)
    assert abs(float(inv.outstanding)) < 0.01
    assert inv.status == "paid"


# ── CA04 — partial single-invoice allocation ─────────────────────────────────

def test_ca04_partial_allocation(db):
    inv = _make_invoice(db, total=3000.0)
    r = _post_receipt(db, amount=3000.0, idem=f"CA04-{_uid()[:8]}")
    res = apply_cash(
        db,
        tenant_id=TENANT,
        company_id=COMPANY,
        receipt_je_id=r["receipt_je_id"],
        allocations=[{"invoice_id": inv.id, "amount": 1000.0}],
        allocation_date=TODAY,
    )
    assert res["ok"] is True
    alloc = res["allocations"][0]
    assert abs(alloc["allocated"] - 1000.0) < 0.01
    assert abs(alloc["outstanding_after"] - 2000.0) < 0.01
    assert alloc["status"] == "partial"
    db.refresh(inv)
    assert abs(float(inv.outstanding) - 2000.0) < 0.01
    assert inv.status == "partial"


# ── CA05 — multi-invoice allocation ──────────────────────────────────────────

def test_ca05_multi_invoice_allocation(db):
    inv1 = _make_invoice(db, total=1500.0)
    inv2 = _make_invoice(db, total=2500.0)
    r = _post_receipt(db, amount=4000.0, idem=f"CA05-{_uid()[:8]}")
    res = apply_cash(
        db,
        tenant_id=TENANT,
        company_id=COMPANY,
        receipt_je_id=r["receipt_je_id"],
        allocations=[
            {"invoice_id": inv1.id, "amount": 1500.0},
            {"invoice_id": inv2.id, "amount": 2500.0},
        ],
        allocation_date=TODAY,
    )
    assert res["ok"] is True
    assert len(res["allocations"]) == 2
    db.refresh(inv1); db.refresh(inv2)
    assert abs(float(inv1.outstanding)) < 0.01
    assert abs(float(inv2.outstanding)) < 0.01
    assert inv1.status == "paid"
    assert inv2.status == "paid"
    assert abs(res["unallocated_remaining"]) < 0.01


# ── CA06 — allocation idempotency ─────────────────────────────────────────────

def test_ca06_allocation_idempotency(db):
    inv = _make_invoice(db, total=1000.0)
    r = _post_receipt(db, amount=1000.0, idem=f"CA06-{_uid()[:8]}")
    idem_alloc = f"IDEM-ALLOC-{_uid()[:8]}"
    apply_cash(
        db,
        tenant_id=TENANT,
        company_id=COMPANY,
        receipt_je_id=r["receipt_je_id"],
        allocations=[{"invoice_id": inv.id, "amount": 1000.0, "idempotency_key": idem_alloc}],
        allocation_date=TODAY,
    )
    # Second call with same key
    res2 = apply_cash(
        db,
        tenant_id=TENANT,
        company_id=COMPANY,
        receipt_je_id=r["receipt_je_id"],
        allocations=[{"invoice_id": inv.id, "amount": 1000.0, "idempotency_key": idem_alloc}],
        allocation_date=TODAY,
    )
    assert res2["allocations"][0]["idempotent_replay"] is True


# ── CA07 — rejects allocation > unallocated balance ──────────────────────────

def test_ca07_rejects_allocation_exceeds_unallocated(db):
    inv = _make_invoice(db, total=5000.0)
    r = _post_receipt(db, amount=1000.0, idem=f"CA07-{_uid()[:8]}")
    with pytest.raises(CashApplicationError) as exc_info:
        apply_cash(
            db,
            tenant_id=TENANT,
            company_id=COMPANY,
            receipt_je_id=r["receipt_je_id"],
            allocations=[{"invoice_id": inv.id, "amount": 2000.0}],
            allocation_date=TODAY,
        )
    assert exc_info.value.code == "exceeds_unallocated"


# ── CA08 — rejects allocation > invoice outstanding ───────────────────────────

def test_ca08_rejects_allocation_exceeds_outstanding(db):
    inv = _make_invoice(db, total=500.0)
    r = _post_receipt(db, amount=5000.0, idem=f"CA08-{_uid()[:8]}")
    with pytest.raises(CashApplicationError) as exc_info:
        apply_cash(
            db,
            tenant_id=TENANT,
            company_id=COMPANY,
            receipt_je_id=r["receipt_je_id"],
            allocations=[{"invoice_id": inv.id, "amount": 1000.0}],
            allocation_date=TODAY,
        )
    assert exc_info.value.code == "allocation_exceeds_outstanding"


# ── CA09 — invoice status becomes "paid" on full allocation ──────────────────

def test_ca09_invoice_status_paid_on_full_alloc(db):
    inv = _make_invoice(db, total=750.0)
    r = _post_receipt(db, amount=750.0, idem=f"CA09-{_uid()[:8]}")
    apply_cash(
        db, tenant_id=TENANT, company_id=COMPANY,
        receipt_je_id=r["receipt_je_id"],
        allocations=[{"invoice_id": inv.id, "amount": 750.0}],
        allocation_date=TODAY,
    )
    db.refresh(inv)
    assert inv.status == "paid"
    assert abs(float(inv.outstanding)) < 0.01
    assert inv.paid_date == TODAY


# ── CA10 — invoice status stays "partial" on partial allocation ───────────────

def test_ca10_invoice_status_partial(db):
    inv = _make_invoice(db, total=1000.0)
    r = _post_receipt(db, amount=1000.0, idem=f"CA10-{_uid()[:8]}")
    apply_cash(
        db, tenant_id=TENANT, company_id=COMPANY,
        receipt_je_id=r["receipt_je_id"],
        allocations=[{"invoice_id": inv.id, "amount": 400.0}],
        allocation_date=TODAY,
    )
    db.refresh(inv)
    assert inv.status == "partial"
    assert abs(float(inv.outstanding) - 600.0) < 0.01


# ── CA11 — receipt_summary reflects allocated / unallocated ──────────────────

def test_ca11_receipt_summary(db):
    inv = _make_invoice(db, total=2000.0)
    r = _post_receipt(db, amount=2000.0, idem=f"CA11-{_uid()[:8]}")
    apply_cash(
        db, tenant_id=TENANT, company_id=COMPANY,
        receipt_je_id=r["receipt_je_id"],
        allocations=[{"invoice_id": inv.id, "amount": 800.0}],
        allocation_date=TODAY,
    )
    s = receipt_summary(db, tenant_id=TENANT, company_id=COMPANY, receipt_je_id=r["receipt_je_id"])
    assert abs(s["receipt_total"] - 2000.0) < 0.01
    assert abs(s["allocated"] - 800.0) < 0.01
    assert abs(s["unallocated"] - 1200.0) < 0.01
    assert len(s["allocations"]) == 1


# ── CA12 — list_allocations returns allocation records ───────────────────────

def test_ca12_list_allocations(db):
    inv = _make_invoice(db, total=1000.0)
    r = _post_receipt(db, amount=1000.0, idem=f"CA12-{_uid()[:8]}")
    apply_cash(
        db, tenant_id=TENANT, company_id=COMPANY,
        receipt_je_id=r["receipt_je_id"],
        allocations=[{"invoice_id": inv.id, "amount": 1000.0}],
        allocation_date=TODAY,
    )
    rows = list_allocations(db, tenant_id=TENANT, company_id=COMPANY, receipt_je_id=r["receipt_je_id"])
    assert len(rows) >= 1
    assert any(row["invoice_id"] == inv.id for row in rows)


# ── CA13 — rejects negative allocation amount ────────────────────────────────

def test_ca13_rejects_negative_amount(db):
    inv = _make_invoice(db, total=1000.0)
    r = _post_receipt(db, amount=1000.0, idem=f"CA13-{_uid()[:8]}")
    with pytest.raises(CashApplicationError) as exc_info:
        apply_cash(
            db, tenant_id=TENANT, company_id=COMPANY,
            receipt_je_id=r["receipt_je_id"],
            allocations=[{"invoice_id": inv.id, "amount": -100.0}],
            allocation_date=TODAY,
        )
    assert "positive" in exc_info.value.code or "positive" in exc_info.value.message.lower()


# ── CA14 — rejects receipt with amount = 0 ───────────────────────────────────

def test_ca14_rejects_zero_receipt(db):
    with pytest.raises(CashApplicationError) as exc_info:
        _post_receipt(db, amount=0.0, idem=f"CA14-{_uid()[:8]}")
    assert "positive" in exc_info.value.message.lower()


# ── CA15 — sequential allocations reduce unallocated correctly ───────────────

def test_ca15_sequential_allocations(db):
    inv1 = _make_invoice(db, total=1000.0)
    inv2 = _make_invoice(db, total=1500.0)
    inv3 = _make_invoice(db, total=500.0)
    r = _post_receipt(db, amount=3000.0, idem=f"CA15-{_uid()[:8]}")

    # Apply first batch
    res1 = apply_cash(
        db, tenant_id=TENANT, company_id=COMPANY,
        receipt_je_id=r["receipt_je_id"],
        allocations=[{"invoice_id": inv1.id, "amount": 1000.0}],
        allocation_date=TODAY,
    )
    assert abs(res1["unallocated_remaining"] - 2000.0) < 0.01

    # Apply second batch
    res2 = apply_cash(
        db, tenant_id=TENANT, company_id=COMPANY,
        receipt_je_id=r["receipt_je_id"],
        allocations=[
            {"invoice_id": inv2.id, "amount": 1500.0},
            {"invoice_id": inv3.id, "amount": 500.0},
        ],
        allocation_date=TODAY,
    )
    assert abs(res2["unallocated_remaining"]) < 0.01

    # Summary
    s = receipt_summary(db, tenant_id=TENANT, company_id=COMPANY, receipt_je_id=r["receipt_je_id"])
    assert abs(s["allocated"] - 3000.0) < 0.01
    assert abs(s["unallocated"]) < 0.01
    assert len(s["allocations"]) == 3
