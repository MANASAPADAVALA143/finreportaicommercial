"""AP settlement — Dr Trade Payables 3001 / Cr approved cash leaf (idempotent).

Slice 1 remediation:
- Row lock on supporting UAEPurchaseInvoice (fail-closed if missing)
- JE + outstanding in one transaction (create_journal_entry commit=False)
- Duplicate responses return outstanding / fully_settled
- Default bank leaf 1002 (not header 1000)
"""

from __future__ import annotations

import logging
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from app.exceptions.period_control import PeriodControlError
from app.models.uae_accounting_full import UAEJournalEntry, UAEJournalLine
from app.models.uae_ap import UAEPurchaseInvoice
from app.services.uae_journal_service import create_journal_entry, reverse_journal_entry

logger = logging.getLogger(__name__)

AP_PAYABLE_CODE = "3001"
AP_PAYABLE_NAME = "Trade Payables"
# 1000 is a CoA header (CURRENT ASSETS) — not a valid posting leaf.
DEFAULT_CASH_BANK_CODE = "1002"
DEFAULT_CASH_BANK_NAME = "Cash at Bank - ENBD"
APPROVED_CASH_LEAF_CODES = frozenset({"1001", "1002", "1003", "1004"})
CASH_LEAF_NAMES = {
    "1001": "Cash in Hand - AED",
    "1002": "Cash at Bank - ENBD",
    "1003": "Cash at Bank - FAB",
    "1004": "Cash at Bank - ADCB",
}
# Back-compat aliases used by payment-run constants
CASH_BANK_CODE = DEFAULT_CASH_BANK_CODE
CASH_BANK_NAME = DEFAULT_CASH_BANK_NAME

SETTLEMENT_JE_SOURCE = "AP_SETTLEMENT"
LEGACY_PAYMENT_RUN_SOURCE = "ap_payment_run"


class ApSettlementError(ValueError):
    """Domain error with stable code for API mapping."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _money(v: Any) -> float:
    try:
        return round(float(v or 0), 2)
    except (TypeError, ValueError):
        return 0.0


def _settlement_reference(invoice_id: str, idempotency_key: str) -> str:
    raw = f"{invoice_id}|{(idempotency_key or 'settle').strip() or 'settle'}"
    return raw[:100]


def resolve_bank_account_code(bank_account_code: str | None) -> tuple[str, str]:
    """Return (code, name) for an approved cash leaf.

    Default 1002 only when no account was selected (None/blank).
    Explicit invalid codes (including header 1000) are rejected — never remapped.
    """
    raw = (bank_account_code or "").strip()
    code = raw or DEFAULT_CASH_BANK_CODE
    if code == "1000":
        raise ApSettlementError(
            "INVALID_BANK_ACCOUNT",
            "Account 1000 is a CURRENT ASSETS header, not a posting account. "
            "Use an approved cash leaf (1001–1004); default is 1002 Cash at Bank – ENBD.",
        )
    if code not in APPROVED_CASH_LEAF_CODES:
        raise ApSettlementError(
            "INVALID_BANK_ACCOUNT",
            f"Bank account {code} is not an approved AP settlement cash leaf "
            f"(allowed: {', '.join(sorted(APPROVED_CASH_LEAF_CODES))})",
        )
    return code, CASH_LEAF_NAMES.get(code, DEFAULT_CASH_BANK_NAME)


def fetch_company_workspace_id(company_id: str) -> str | None:
    """Resolve Supabase companies.workspace_id for a company (None if unknown)."""
    cid = (company_id or "").strip()
    if not cid:
        return None
    try:
        from app.core.supabase import get_supabase

        res = (
            get_supabase()
            .table("companies")
            .select("id,workspace_id")
            .eq("id", cid)
            .limit(1)
            .execute()
        )
        rows = list(res.data or [])
        if not rows:
            return None
        return str(rows[0].get("workspace_id") or "").strip() or None
    except Exception as exc:
        logger.warning("Company workspace lookup failed for %s: %s", cid, exc)
        return None


def assert_invoice_tenancy(
    inv: dict[str, Any],
    *,
    company_id: str,
    workspace_id: str,
) -> None:
    """Fail-closed ownership: invoice company required; workspace must match company.

    Tenancy model (InvoiceFlow):
    - ``invoices.company_id`` is the invoice ownership key (required).
    - ``companies.workspace_id`` binds the company to a workspace.
    - Optional ``invoices.workspace_id``, when present, must match the request workspace.
    """
    inv_company = str(inv.get("company_id") or "").strip()
    if not inv_company:
        raise ApSettlementError(
            "COMPANY_REQUIRED",
            "Invoice is missing company_id; settlement refuses unsigned ownership",
        )
    if inv_company != company_id:
        raise ApSettlementError(
            "COMPANY_MISMATCH",
            "Invoice does not belong to the requested company",
        )

    company_ws = fetch_company_workspace_id(company_id)
    if not company_ws:
        raise ApSettlementError(
            "WORKSPACE_UNVERIFIED",
            "Cannot verify company workspace ownership; settlement refused",
        )
    if company_ws != workspace_id:
        raise ApSettlementError(
            "WORKSPACE_MISMATCH",
            "Company does not belong to the requested workspace",
        )

    inv_ws = str(inv.get("workspace_id") or "").strip()
    if inv_ws and inv_ws != workspace_id:
        raise ApSettlementError(
            "WORKSPACE_MISMATCH",
            "Invoice workspace_id does not match the requested workspace",
        )


def _find_settlement_je(
    db: Session,
    *,
    tenant_id: str,
    company_id: str | None,
    reference: str,
) -> UAEJournalEntry | None:
    q = db.query(UAEJournalEntry).filter(
        UAEJournalEntry.tenant_id == tenant_id,
        UAEJournalEntry.source.in_([SETTLEMENT_JE_SOURCE, LEGACY_PAYMENT_RUN_SOURCE]),
        UAEJournalEntry.reference == reference,
        UAEJournalEntry.status == "posted",
    )
    if company_id:
        q = q.filter(UAEJournalEntry.company_id == company_id)
    return q.first()


def _lock_purchase_invoice(
    db: Session,
    *,
    tenant_id: str,
    company_id: str | None,
    invoice_number: str,
) -> UAEPurchaseInvoice:
    """Fail-closed + concurrency: supporting AP row must exist; lock it for update."""
    q = db.query(UAEPurchaseInvoice).filter(
        UAEPurchaseInvoice.tenant_id == tenant_id,
        UAEPurchaseInvoice.invoice_number == invoice_number,
    )
    if company_id:
        q = q.filter(UAEPurchaseInvoice.company_id == company_id)
    pi = q.order_by(UAEPurchaseInvoice.created_at.desc()).with_for_update().first()
    if pi is None and company_id:
        # Retry without company filter only to detect orphan mismatch — still fail closed.
        any_pi = (
            db.query(UAEPurchaseInvoice)
            .filter(
                UAEPurchaseInvoice.tenant_id == tenant_id,
                UAEPurchaseInvoice.invoice_number == invoice_number,
            )
            .first()
        )
        if any_pi is not None:
            raise ApSettlementError(
                "COMPANY_MISMATCH",
                "Supporting purchase invoice belongs to a different company",
            )
    if pi is None:
        raise ApSettlementError(
            "SUPPORTING_AP_MISSING",
            f"No UAE purchase invoice for {invoice_number}. "
            "Post the AP invoice to GL before settlement.",
        )
    return pi


def _settlement_state_from_pi(pi: UAEPurchaseInvoice) -> dict[str, Any]:
    outstanding = _money(pi.outstanding)
    return {
        "outstanding_after": outstanding,
        "fully_settled": outstanding <= 0.009,
    }


def fetch_supabase_invoice(invoice_id: str) -> dict[str, Any] | None:
    from app.services.ap_invoice_post_service import _fetch_supabase_invoice

    return _fetch_supabase_invoice(invoice_id)


def assert_invoice_ready_to_settle(
    db: Session,
    inv: dict[str, Any],
    *,
    tenant_id: str,
    invoice_id: str,
) -> str:
    """Fail-closed: invoice must be approved/posted and have a posted recognition JE.

    Returns the recognition journal entry id. Never settle draft/rejected/cancelled/
    unposted invoices merely because a supporting purchase-invoice row exists.
    """
    status = str(inv.get("status") or "").strip().lower()
    payment_status = str(inv.get("payment_status") or "").strip().lower()
    approval_status = str(inv.get("approval_status") or "").strip().lower()

    blocked = {"draft", "rejected", "cancelled", "canceled", "void", "voided"}
    if status in blocked:
        raise ApSettlementError(
            "INVOICE_NOT_APPROVED",
            f"Invoice status '{inv.get('status')}' cannot be settled",
        )
    if payment_status in {"cancelled", "canceled"}:
        raise ApSettlementError(
            "INVOICE_NOT_APPROVED",
            "Invoice payment_status is cancelled; cannot settle",
        )

    approved_like = (
        status in {"approved", "posted"}
        or "approv" in status
        or approval_status in {"approved", "posted"}
        or inv.get("je_posted") is True
    )
    if not approved_like:
        raise ApSettlementError(
            "INVOICE_NOT_APPROVED",
            "Invoice must be Approved/Posted (or have GL recognition posted) before settlement",
        )

    from app.services.ap_invoice_post_service import _find_ap_journal

    recognition = _find_ap_journal(invoice_id, tenant_id, db)
    if recognition is None:
        raise ApSettlementError(
            "RECOGNITION_JE_MISSING",
            "No posted AP invoice-recognition journal (source=AP_INVOICE) found; "
            "post the invoice to GL before settlement",
        )
    if str(getattr(recognition, "status", "") or "").strip().lower() != "posted":
        raise ApSettlementError(
            "RECOGNITION_JE_NOT_POSTED",
            "Invoice-recognition journal exists but is not posted; cannot settle",
        )
    return str(recognition.id)


def settle_ap_invoice(
    db: Session,
    *,
    tenant_id: str,
    company_id: str,
    invoice_id: str,
    amount: float | None = None,
    payment_reference: str | None = None,
    payment_date: date | None = None,
    idempotency_key: str | None = None,
    bank_account_code: str | None = None,
    actor: str | None = None,
) -> dict[str, Any]:
    """Post settlement JE and reduce UAEPurchaseInvoice.outstanding atomically.

    Concurrency: SELECT … FOR UPDATE on supporting purchase invoice, then re-check
    idempotency key before insert. Fail-closed if supporting AP row is missing.
    Requires approved/posted ops status and a posted AP_INVOICE recognition JE.
    """
    company_id = (company_id or "").strip()
    invoice_id = (invoice_id or "").strip()
    tenant_id = (tenant_id or "").strip()
    if not company_id:
        raise ApSettlementError("COMPANY_REQUIRED", "company_id is required")
    if not invoice_id:
        raise ApSettlementError("INVOICE_REQUIRED", "invoice_id is required")
    if not tenant_id:
        raise ApSettlementError("TENANT_REQUIRED", "tenant_id / workspace_id is required")

    inv = fetch_supabase_invoice(invoice_id)
    if not inv:
        raise ApSettlementError("INVOICE_NOT_FOUND", f"Invoice {invoice_id} not found")

    assert_invoice_tenancy(inv, company_id=company_id, workspace_id=tenant_id)
    recognition_je_id = assert_invoice_ready_to_settle(
        db, inv, tenant_id=tenant_id, invoice_id=invoice_id
    )

    invoice_number = str(inv.get("invoice_number") or "").strip() or invoice_id
    key = (idempotency_key or payment_reference or "full").strip() or "full"
    reference = _settlement_reference(invoice_id, key)
    bank_code, bank_name = resolve_bank_account_code(bank_account_code)

    # Serialise settlements for this supporting AP row.
    pi = _lock_purchase_invoice(
        db,
        tenant_id=tenant_id,
        company_id=company_id,
        invoice_number=invoice_number,
    )

    # Re-check after lock (second concurrent request sees first insert).
    existing = _find_settlement_je(
        db, tenant_id=tenant_id, company_id=company_id, reference=reference
    )
    if existing:
        state = _settlement_state_from_pi(pi)
        settle_amt = 0.0
        for line in existing.lines or []:
            if (line.account_code or "") == AP_PAYABLE_CODE:
                settle_amt += _money(line.debit)
        # Release FOR UPDATE — no writes on idempotent hit.
        db.rollback()
        return {
            "ok": True,
            "duplicate": True,
            "journal_entry_id": existing.id,
            "je_reference": existing.entry_number or existing.id,
            "invoice_id": invoice_id,
            "invoice_number": invoice_number,
            "amount": settle_amt,
            "outstanding_before": state["outstanding_after"],
            "outstanding_after": state["outstanding_after"],
            "fully_settled": state["fully_settled"],
            "message": "Settlement already posted (idempotent)",
        }

    outstanding = _money(pi.outstanding)
    if outstanding <= 0:
        raise ApSettlementError(
            "ALREADY_SETTLED",
            f"Invoice {invoice_number} has no outstanding AP balance",
        )

    # Never default to original invoice total — use current outstanding.
    pay_amt = _money(amount) if amount is not None else outstanding
    if pay_amt <= 0:
        raise ApSettlementError("INVALID_AMOUNT", "Settlement amount must be positive")
    if pay_amt - outstanding > 0.009:
        raise ApSettlementError(
            "OVERPAYMENT",
            f"Amount {pay_amt} exceeds outstanding {outstanding}",
        )

    entry_date = payment_date or date.today()
    desc = (
        f"AP settle {invoice_number}"
        + (f" ({payment_reference})" if payment_reference else "")
        + (f" by {actor}" if actor else "")
    )

    outstanding_after = round(outstanding - pay_amt, 2)
    if outstanding_after <= 0.009:
        outstanding_after = 0.0

    try:
        je = create_journal_entry(
            tenant_id=tenant_id,
            entry_date=entry_date,
            description=desc[:500],
            lines=[
                {
                    "account_code": AP_PAYABLE_CODE,
                    "account_name": AP_PAYABLE_NAME,
                    "debit": pay_amt,
                    "credit": 0.0,
                    "description": f"Settle AP — {invoice_number}",
                },
                {
                    "account_code": bank_code,
                    "account_name": bank_name,
                    "debit": 0.0,
                    "credit": pay_amt,
                    "description": f"Bank payment — {invoice_number}",
                },
            ],
            reference=reference,
            source=SETTLEMENT_JE_SOURCE,
            company_id=company_id,
            db=db,
            auto_post=True,
            initial_status="posted",
            commit=False,  # same transaction as outstanding update
        )
        pi.outstanding = Decimal(str(outstanding_after))
        if outstanding_after <= 0.009:
            pi.status = "paid"
        db.add(pi)
        db.commit()
    except PeriodControlError:
        db.rollback()
        raise
    except ApSettlementError:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        logger.exception("AP settlement failed atomically for %s", invoice_id)
        raise ApSettlementError(
            "JE_FAILED",
            str(exc) or "Settlement journal + outstanding update failed; rolled back",
        ) from exc

    return {
        "ok": True,
        "duplicate": False,
        "journal_entry_id": je.id,
        "je_reference": je.entry_number or je.id,
        "recognition_journal_entry_id": recognition_je_id,
        "invoice_id": invoice_id,
        "invoice_number": invoice_number,
        "amount": pay_amt,
        "outstanding_before": outstanding,
        "outstanding_after": outstanding_after,
        "fully_settled": outstanding_after <= 0.009,
        "bank_account_code": bank_code,
        "message": "Settlement posted",
    }


def reverse_ap_settlement(
    db: Session,
    *,
    tenant_id: str,
    company_id: str,
    journal_entry_id: str,
    reversal_date: date | None = None,
) -> dict[str, Any]:
    """Reverse a posted AP_SETTLEMENT JE and restore outstanding when possible.

    Out of Slice 1 acceptance scope for API exposure — helper retained for tests.
    """
    je = (
        db.query(UAEJournalEntry)
        .filter(
            UAEJournalEntry.id == journal_entry_id,
            UAEJournalEntry.tenant_id == tenant_id,
        )
        .first()
    )
    if not je:
        raise ApSettlementError("JE_NOT_FOUND", "Settlement journal not found")
    if company_id and je.company_id and je.company_id != company_id:
        raise ApSettlementError("COMPANY_MISMATCH", "Journal company mismatch")
    if (je.source or "") not in (SETTLEMENT_JE_SOURCE, LEGACY_PAYMENT_RUN_SOURCE):
        raise ApSettlementError("NOT_SETTLEMENT", "Journal is not an AP settlement")

    settle_amt = 0.0
    for line in je.lines or []:
        if (line.account_code or "") == AP_PAYABLE_CODE:
            settle_amt += _money(line.debit)

    rev = reverse_journal_entry(
        je_id=je.id,
        tenant_id=tenant_id,
        reversal_date=reversal_date or date.today(),
        db=db,
    )

    ref = je.reference or ""
    invoice_id = ref.split("|", 1)[0].strip()
    if invoice_id and settle_amt > 0:
        inv = fetch_supabase_invoice(invoice_id)
        if inv:
            invoice_number = str(inv.get("invoice_number") or "").strip()
            try:
                pi = _lock_purchase_invoice(
                    db,
                    tenant_id=tenant_id,
                    company_id=company_id,
                    invoice_number=invoice_number,
                )
                restored = round(_money(pi.outstanding) + settle_amt, 2)
                pi.outstanding = Decimal(str(restored))
                if pi.status == "paid":
                    pi.status = "posted"
                db.add(pi)
                db.commit()
            except ApSettlementError:
                db.rollback()

    return {
        "ok": True,
        "reversal_journal_entry_id": rev.id,
        "original_journal_entry_id": je.id,
        "amount_restored": settle_amt,
    }


def gl_balance_3001(
    db: Session,
    *,
    tenant_id: str,
    company_id: str,
) -> float:
    rows = (
        db.query(UAEJournalLine)
        .join(UAEJournalEntry, UAEJournalLine.journal_entry_id == UAEJournalEntry.id)
        .filter(
            UAEJournalEntry.tenant_id == tenant_id,
            UAEJournalEntry.company_id == company_id,
            UAEJournalEntry.status == "posted",
            UAEJournalLine.account_code == AP_PAYABLE_CODE,
        )
        .all()
    )
    debit = sum(_money(r.debit) for r in rows)
    credit = sum(_money(r.credit) for r in rows)
    return round(credit - debit, 2)


def supporting_open_ap(
    db: Session,
    *,
    tenant_id: str,
    company_id: str,
) -> dict[str, Any]:
    rows = (
        db.query(UAEPurchaseInvoice)
        .filter(
            UAEPurchaseInvoice.tenant_id == tenant_id,
            UAEPurchaseInvoice.company_id == company_id,
            UAEPurchaseInvoice.outstanding > 0,
        )
        .all()
    )
    items = [
        {
            "purchase_invoice_id": r.id,
            "invoice_number": r.invoice_number,
            "outstanding": _money(r.outstanding),
            "status": r.status,
        }
        for r in rows
    ]
    total = round(sum(i["outstanding"] for i in items), 2)
    return {"total_outstanding": total, "items": items}


def reconcile_ap_control(
    db: Session,
    *,
    tenant_id: str,
    company_id: str,
    tolerance: float = 1.0,
) -> dict[str, Any]:
    """GL 3001 vs open supporting AP + duplicate / missing-support / ops exceptions."""
    gl = gl_balance_3001(db, tenant_id=tenant_id, company_id=company_id)
    support = supporting_open_ap(db, tenant_id=tenant_id, company_id=company_id)
    supporting = support["total_outstanding"]
    difference = round(gl - supporting, 2)

    exceptions: list[dict[str, Any]] = []
    if abs(difference) >= tolerance:
        exceptions.append(
            {
                "code": "CONTROL_DIFF",
                "severity": "high" if abs(difference) >= 100 else "medium",
                "message": f"GL 3001 ({gl}) vs supporting open AP ({supporting}) diff={difference}",
                "gl_3001": gl,
                "supporting_open_ap": supporting,
                "difference": difference,
            }
        )

    # Duplicate settlement JEs: same invoice_id prefix with >1 posted settlement.
    settle_jes = (
        db.query(UAEJournalEntry)
        .filter(
            UAEJournalEntry.tenant_id == tenant_id,
            UAEJournalEntry.company_id == company_id,
            UAEJournalEntry.status == "posted",
            UAEJournalEntry.source.in_([SETTLEMENT_JE_SOURCE, LEGACY_PAYMENT_RUN_SOURCE]),
        )
        .all()
    )
    by_invoice: dict[str, list[UAEJournalEntry]] = defaultdict(list)
    for je in settle_jes:
        ref = je.reference or ""
        iid = ref.split("|", 1)[0].strip()
        if iid:
            by_invoice[iid].append(je)
    for iid, jes in by_invoice.items():
        # Multiple JEs with the *same* full reference = true duplicate race residue.
        by_ref: dict[str, list[UAEJournalEntry]] = defaultdict(list)
        for je in jes:
            by_ref[je.reference or ""].append(je)
        for ref, group in by_ref.items():
            if len(group) > 1:
                exceptions.append(
                    {
                        "code": "DUPLICATE_SETTLEMENT_JE",
                        "severity": "critical",
                        "message": f"Duplicate settlement journals for reference {ref}",
                        "invoice_id": iid,
                        "journal_entry_ids": [g.id for g in group],
                        "count": len(group),
                    }
                )

    # Settlement JE whose invoice_number has no supporting PI (or PI missing entirely).
    support_numbers = {
        r.invoice_number
        for r in db.query(UAEPurchaseInvoice)
        .filter(
            UAEPurchaseInvoice.tenant_id == tenant_id,
            UAEPurchaseInvoice.company_id == company_id,
        )
        .all()
    }
    for je in settle_jes:
        # Prefer matching via supabase id → number when possible; else description.
        ref = je.reference or ""
        iid = ref.split("|", 1)[0].strip()
        inv = fetch_supabase_invoice(iid) if iid else None
        inv_no = str((inv or {}).get("invoice_number") or "").strip()
        if inv_no and inv_no not in support_numbers:
            exceptions.append(
                {
                    "code": "MISSING_SUPPORTING_AP",
                    "severity": "critical",
                    "message": (
                        f"Settlement JE {je.entry_number or je.id} has no supporting "
                        f"UAE purchase invoice for {inv_no}"
                    ),
                    "invoice_id": iid,
                    "invoice_number": inv_no,
                    "journal_entry_id": je.id,
                }
            )

    try:
        from app.core.supabase import get_supabase

        sb = get_supabase()
        res = (
            sb.table("invoices")
            .select("id,invoice_number,total_amount,payment_status,status,company_id")
            .eq("company_id", company_id)
            .execute()
        )
        for row in list(res.data or []):
            ps = str(row.get("payment_status") or "").strip().lower()
            st = str(row.get("status") or "").strip().lower()
            if ps != "paid" and st != "paid":
                continue
            iid = str(row.get("id") or "")
            if not iid:
                continue
            found = (
                db.query(UAEJournalEntry)
                .filter(
                    UAEJournalEntry.tenant_id == tenant_id,
                    UAEJournalEntry.company_id == company_id,
                    UAEJournalEntry.source.in_(
                        [SETTLEMENT_JE_SOURCE, LEGACY_PAYMENT_RUN_SOURCE]
                    ),
                    UAEJournalEntry.status == "posted",
                    UAEJournalEntry.reference.like(f"{iid}|%"),
                )
                .first()
            )
            if not found:
                exceptions.append(
                    {
                        "code": "OPS_PAID_NO_SETTLE_JE",
                        "severity": "critical",
                        "message": (
                            f"Invoice {row.get('invoice_number')} marked Paid in ops "
                            "without AP_SETTLEMENT journal"
                        ),
                        "invoice_id": iid,
                        "invoice_number": row.get("invoice_number"),
                        "amount": _money(row.get("total_amount")),
                    }
                )
    except Exception as exc:
        logger.warning("Supabase ops-paid scan failed: %s", exc)
        exceptions.append(
            {
                "code": "OPS_SCAN_UNAVAILABLE",
                "severity": "medium",
                "message": f"Could not scan Supabase paid invoices: {exc}",
            }
        )

    wrong = (
        db.query(UAEJournalLine)
        .join(UAEJournalEntry, UAEJournalLine.journal_entry_id == UAEJournalEntry.id)
        .filter(
            UAEJournalEntry.tenant_id == tenant_id,
            UAEJournalEntry.company_id == company_id,
            UAEJournalEntry.status == "posted",
            UAEJournalEntry.source == LEGACY_PAYMENT_RUN_SOURCE,
            UAEJournalLine.account_code == "2100",
            UAEJournalLine.debit > 0,
        )
        .all()
    )
    for line in wrong:
        exceptions.append(
            {
                "code": "SETTLE_WRONG_ACCOUNT",
                "severity": "critical",
                "message": "Legacy settlement debited 2100 instead of 3001",
                "journal_entry_id": line.journal_entry_id,
                "amount": _money(line.debit),
            }
        )

    blocking = {
        "OPS_PAID_NO_SETTLE_JE",
        "DUPLICATE_SETTLEMENT_JE",
        "MISSING_SUPPORTING_AP",
        "SETTLE_WRONG_ACCOUNT",
    }
    return {
        "ok": abs(difference) < tolerance
        and not any(e["code"] in blocking for e in exceptions),
        "as_of": datetime.utcnow().isoformat() + "Z",
        "company_id": company_id,
        "workspace_id": tenant_id,
        "control_account": AP_PAYABLE_CODE,
        "gl_balance_3001": gl,
        "supporting_open_ap": supporting,
        "difference": difference,
        "tolerance": tolerance,
        "supporting_items": support["items"],
        "exceptions": exceptions,
        "default_bank_account_code": DEFAULT_CASH_BANK_CODE,
    }
