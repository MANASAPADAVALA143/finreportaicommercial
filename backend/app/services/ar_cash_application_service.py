"""AR Cash Application — apply one receipt (or pool of receipts) to multiple invoices.

Design:
  - A receipt JE (DR bank / CR 1100) is posted ONCE via record_ar_receipt for the
    full received amount against a "receipt invoice" (single-invoice mode), OR a
    new receipt-only JE is created here for unallocated/multi-invoice receipts.
  - Allocations in `uae_cash_allocations` track how the receipt is consumed.
  - Invoice outstanding balances are updated atomically per allocation.
  - Idempotency is enforced at the allocation level via idempotency_key.
  - All amounts use Decimal(15,2); no float arithmetic in accounting paths.
  - Concurrency: invoices are locked FOR UPDATE before update.
"""
from __future__ import annotations

import logging
import uuid
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy.orm import Session

from app.exceptions.period_control import PeriodControlError
from app.models.uae_accounting_full import (
    UAECashAllocation,
    UAEJournalEntry,
    UAEJournalLine,
    UAESalesInvoice,
)
from app.services.ar_invoice_post_service import AR_RECEIVABLE_CODE, AR_RECEIVABLE_NAME
from app.services.uae_journal_service import create_journal_entry

logger = logging.getLogger(__name__)

AR_RECEIPT_SOURCE = "AR_RECEIPT"
AR_CASH_APP_SOURCE = "AR_CASH_APP"
_TWO = Decimal("0.01")
_ZERO = Decimal("0.00")


class CashApplicationError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _d(v: Any) -> Decimal:
    """Quantise to 2 dp, half-up."""
    try:
        return Decimal(str(v if v is not None else 0)).quantize(_TWO, rounding=ROUND_HALF_UP)
    except Exception as exc:
        raise CashApplicationError("invalid_amount", f"Not a valid number: {v}") from exc


def _new_id() -> str:
    return str(uuid.uuid4())


# ── Existing receipt lookup ───────────────────────────────────────────────────

def _receipt_je(db: Session, *, tenant_id: str, company_id: str | None, receipt_je_id: str) -> UAEJournalEntry:
    q = db.query(UAEJournalEntry).filter(
        UAEJournalEntry.id == receipt_je_id,
        UAEJournalEntry.tenant_id == tenant_id,
        # Only unallocated cash-application receipts may be applied; AR_RECEIPT journals
        # already reduced their invoice and re-applying them would double count.
        UAEJournalEntry.source == AR_CASH_APP_SOURCE,
        UAEJournalEntry.status == "posted",
    )
    if company_id:
        q = q.filter(UAEJournalEntry.company_id == company_id)
    je = q.first()
    if je is None:
        raise CashApplicationError(
            "receipt_not_found",
            f"No posted AR receipt JE {receipt_je_id} found for this tenant/company.",
        )
    return je


def _receipt_total(je: UAEJournalEntry) -> Decimal:
    """Total bank debit on this receipt JE = total received."""
    return _d(sum(
        _d(line.debit)
        for line in je.lines
        if line.account_code != AR_RECEIVABLE_CODE
    ))


def _already_allocated(db: Session, *, receipt_je_id: str) -> Decimal:
    rows = db.query(UAECashAllocation).filter_by(receipt_je_id=receipt_je_id).all()
    return _d(sum(_d(r.allocated_amount) for r in rows))


def _unallocated_balance(db: Session, *, receipt_je_id: str, receipt_total: Decimal) -> Decimal:
    return _d(receipt_total - _already_allocated(db, receipt_je_id=receipt_je_id))


# ── Post a new unallocated receipt (no specific invoice yet) ──────────────────

def post_unallocated_receipt(
    db: Session,
    *,
    tenant_id: str,
    company_id: str | None,
    customer_id: str,
    amount: Any,
    payment_date: date,
    bank_account_code: str,
    reference: str | None = None,
    idempotency_key: str | None = None,
    actor: str | None = None,
) -> dict[str, Any]:
    """Post a receipt JE (DR bank / CR 1100) without allocating it to any invoice.

    Returns the receipt_je_id which can then be passed to apply_cash().
    Idempotent on idempotency_key or reference.
    """
    amt = _d(amount)
    if amt <= _ZERO:
        raise CashApplicationError("amount_must_be_positive", "Receipt amount must be positive")

    idem = str(idempotency_key or reference or f"UNALLOC-{customer_id}-{payment_date}-{amt}-{bank_account_code}")[:200]

    existing = (
        db.query(UAEJournalEntry)
        .filter(
            UAEJournalEntry.tenant_id == tenant_id,
            UAEJournalEntry.source == AR_CASH_APP_SOURCE,
            UAEJournalEntry.reference == idem,
        )
        .first()
    )
    if existing:
        return {"ok": True, "idempotent_replay": True, "receipt_je_id": existing.id,
                "unallocated_amount": float(_unallocated_balance(db, receipt_je_id=existing.id,
                                                                  receipt_total=_receipt_total(existing)))}

    je_lines = [
        {"account_code": bank_account_code, "account_name": "Bank",
         "debit": float(amt), "credit": 0.0, "description": f"Receipt from customer {customer_id}"},
        {"account_code": AR_RECEIVABLE_CODE, "account_name": AR_RECEIVABLE_NAME,
         "debit": 0.0, "credit": float(amt), "description": f"AR receipt {reference or ''}"},
    ]
    je = create_journal_entry(
        tenant_id=tenant_id,
        entry_date=payment_date,
        description=f"Unallocated AR receipt — {reference or idem}",
        lines=je_lines,
        reference=idem,
        source=AR_CASH_APP_SOURCE,
        company_id=company_id,
        db=db,
        auto_post=True,
        commit=False,
    )
    db.commit()
    return {"ok": True, "idempotent_replay": False, "receipt_je_id": je.id,
            "unallocated_amount": float(amt)}


# ── Core: apply a receipt to one or more invoices ────────────────────────────

def apply_cash(
    db: Session,
    *,
    tenant_id: str,
    company_id: str | None,
    receipt_je_id: str,
    allocations: list[dict[str, Any]],
    allocation_date: date,
    actor: str | None = None,
) -> dict[str, Any]:
    """Apply a posted receipt JE to one or more invoices.

    `allocations` is a list of:
        {"invoice_id": str, "amount": Decimal|float|str,
         "idempotency_key": str (optional), "notes": str (optional)}

    Rules enforced:
    - Total allocation ≤ unallocated receipt balance.
    - Each allocation ≤ invoice outstanding.
    - Idempotent: duplicate idempotency_key → returns existing allocation.
    - Atomic: all allocations committed together; rollback on any failure.
    - Cross-company: invoice tenant/company must match receipt tenant/company.
    """
    if not allocations:
        raise CashApplicationError("empty_allocations", "At least one allocation is required")

    je = _receipt_je(db, tenant_id=tenant_id, company_id=company_id, receipt_je_id=receipt_je_id)
    receipt_total = _receipt_total(je)
    already = _already_allocated(db, receipt_je_id=receipt_je_id)
    unallocated = _d(receipt_total - already)

    results: list[dict[str, Any]] = []
    new_total = _ZERO

    # Pre-validate all allocations before writing any.
    # Idempotent replays do NOT count against the unallocated balance check.
    parsed: list[dict[str, Any]] = []
    for item in allocations:
        inv_id = str(item.get("invoice_id") or "").strip()
        if not inv_id:
            raise CashApplicationError("missing_invoice_id", "invoice_id is required for each allocation")
        amt = _d(item.get("amount", 0))
        if amt <= _ZERO:
            raise CashApplicationError("amount_must_be_positive", f"Allocation amount for {inv_id} must be positive")
        idem = str(item.get("idempotency_key") or f"CA-{receipt_je_id}-{inv_id}-{amt}")[:200]
        # Check idempotency early so replays are excluded from balance check
        existing_alloc = (
            db.query(UAECashAllocation)
            .filter(
                UAECashAllocation.tenant_id == tenant_id,
                UAECashAllocation.idempotency_key == idem,
            )
            .first()
        )
        is_replay = existing_alloc is not None
        parsed.append({"invoice_id": inv_id, "amount": amt, "idem": idem,
                        "notes": item.get("notes"), "existing": existing_alloc, "is_replay": is_replay})
        if not is_replay:
            new_total = _d(new_total + amt)

    if _d(new_total) > unallocated + Decimal("0.009"):
        raise CashApplicationError(
            "exceeds_unallocated",
            f"Total allocation {new_total} exceeds unallocated receipt balance {unallocated}",
        )

    try:
        for item in parsed:
            inv_id, amt, idem = item["invoice_id"], item["amount"], item["idem"]
            existing_alloc = item["existing"]

            # Idempotency replay
            if existing_alloc:
                results.append({
                    "invoice_id": inv_id, "allocated": float(existing_alloc.allocated_amount),
                    "idempotent_replay": True, "allocation_id": existing_alloc.id,
                })
                continue

            # Lock invoice
            inv_q = db.query(UAESalesInvoice).filter(
                UAESalesInvoice.id == inv_id,
                UAESalesInvoice.tenant_id == tenant_id,
            )
            if company_id:
                inv_q = inv_q.filter(UAESalesInvoice.company_id == company_id)
            inv = inv_q.with_for_update().first()
            if inv is None:
                raise CashApplicationError("invoice_not_found", f"Invoice {inv_id} not found or access denied")

            outstanding = _d(inv.outstanding)
            if outstanding <= _ZERO:
                raise CashApplicationError(
                    "invoice_already_paid",
                    f"Invoice {inv.invoice_number or inv_id} has no outstanding balance",
                )
            if amt > outstanding + Decimal("0.009"):
                raise CashApplicationError(
                    "allocation_exceeds_outstanding",
                    f"Allocation {amt} exceeds invoice {inv.invoice_number or inv_id} outstanding {outstanding}",
                )

            alloc = UAECashAllocation(
                id=_new_id(),
                tenant_id=tenant_id,
                company_id=company_id,
                receipt_je_id=receipt_je_id,
                invoice_id=inv_id,
                allocated_amount=float(amt),
                allocation_date=allocation_date,
                idempotency_key=idem,
                notes=item.get("notes"),
                created_by=actor,
            )
            db.add(alloc)

            new_outstanding = _d(outstanding - amt)
            inv.paid_amount = float(_d(_d(inv.paid_amount) + amt))
            inv.outstanding = float(new_outstanding)
            if new_outstanding <= Decimal("0.009"):
                inv.status = "paid"
                inv.paid_date = allocation_date
            else:
                inv.status = "partial"
            db.add(inv)

            results.append({
                "invoice_id": inv_id,
                "invoice_number": inv.invoice_number,
                "allocated": float(amt),
                "outstanding_after": float(new_outstanding),
                "status": inv.status,
                "idempotent_replay": False,
                "allocation_id": alloc.id,
            })

        db.commit()
    except (CashApplicationError, PeriodControlError):
        db.rollback()
        raise
    except Exception:
        db.rollback()
        logger.exception("apply_cash failed for receipt_je_id=%s — rolled back", receipt_je_id)
        raise

    allocated_this_call = _d(sum(_d(r["allocated"]) for r in results))
    new_unallocated = _d(receipt_total - _already_allocated(db, receipt_je_id=receipt_je_id))

    return {
        "ok": True,
        "receipt_je_id": receipt_je_id,
        "receipt_total": float(receipt_total),
        "allocated_this_call": float(allocated_this_call),
        "unallocated_remaining": float(new_unallocated),
        "allocations": results,
    }


# ── Read helpers (for frontend) ───────────────────────────────────────────────

def list_allocations(
    db: Session,
    *,
    tenant_id: str,
    company_id: str | None,
    receipt_je_id: str | None = None,
    invoice_id: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    q = db.query(UAECashAllocation).filter(UAECashAllocation.tenant_id == tenant_id)
    if company_id:
        q = q.filter(UAECashAllocation.company_id == company_id)
    if receipt_je_id:
        q = q.filter(UAECashAllocation.receipt_je_id == receipt_je_id)
    if invoice_id:
        q = q.filter(UAECashAllocation.invoice_id == invoice_id)
    rows = q.order_by(UAECashAllocation.created_at.desc()).limit(limit).all()
    return [
        {
            "id": r.id,
            "receipt_je_id": r.receipt_je_id,
            "invoice_id": r.invoice_id,
            "allocated_amount": float(_d(r.allocated_amount)),
            "allocation_date": r.allocation_date.isoformat() if r.allocation_date else None,
            "reference": r.reference,
            "idempotency_key": r.idempotency_key,
            "created_at": r.created_at.isoformat() if r.created_at else None,
            "created_by": r.created_by,
        }
        for r in rows
    ]


def receipt_summary(
    db: Session,
    *,
    tenant_id: str,
    company_id: str | None,
    receipt_je_id: str,
) -> dict[str, Any]:
    je = _receipt_je(db, tenant_id=tenant_id, company_id=company_id, receipt_je_id=receipt_je_id)
    total = _receipt_total(je)
    allocated = _already_allocated(db, receipt_je_id=receipt_je_id)
    allocs = list_allocations(db, tenant_id=tenant_id, company_id=company_id, receipt_je_id=receipt_je_id)
    return {
        "receipt_je_id": receipt_je_id,
        "receipt_total": float(total),
        "allocated": float(allocated),
        "unallocated": float(_d(total - allocated)),
        "allocations": allocs,
    }
