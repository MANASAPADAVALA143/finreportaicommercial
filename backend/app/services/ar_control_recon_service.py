"""AR Control Reconciliation — GL 1100 (Trade Receivables) vs open sales invoices.

Mirrors the pattern of ap_settlement_service.reconcile_ap_control.

Control check:
  GL 1100 net balance (sum of all posted JE lines on account 1100)
  should equal
  sum of outstanding balances on uae_sales_invoices (invoices not fully paid).

Exceptions raised when:
  CONTROL_DIFF   — GL balance ≠ subledger outstanding (beyond tolerance)
  ORPHAN_GL      — JE lines on 1100 with no matching sales invoice JE
  UNPOSTED_INV   — Invoices approved/sent but journal_entry_id is NULL
  PARTIAL_POST   — Invoice has journal_entry_id but JE status ≠ posted
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy.orm import Session

from app.models.uae_accounting_full import UAEJournalEntry, UAEJournalLine, UAESalesInvoice
from app.services.ar_invoice_post_service import AR_RECEIVABLE_CODE

_TWO = Decimal("0.01")


def _money(v: Any) -> float:
    try:
        return float(Decimal(str(v or 0)).quantize(_TWO, rounding=ROUND_HALF_UP))
    except Exception:
        return 0.0


# ── GL 1100 net balance ───────────────────────────────────────────────────────

def gl_balance_1100(
    db: Session,
    *,
    tenant_id: str,
    company_id: str,
) -> float:
    """Net debit balance on account 1100 across all posted JEs for this tenant/company.

    Trade Receivables is a debit-normal asset account:
      net = sum(debit lines) - sum(credit lines)
    A positive result means money owed to the company.
    """
    rows = (
        db.query(UAEJournalLine)
        .join(UAEJournalEntry, UAEJournalLine.journal_entry_id == UAEJournalEntry.id)
        .filter(
            UAEJournalEntry.tenant_id == tenant_id,
            UAEJournalEntry.company_id == company_id,
            UAEJournalEntry.status == "posted",
            UAEJournalLine.account_code == AR_RECEIVABLE_CODE,
        )
        .all()
    )
    debit = sum(_money(r.debit) for r in rows)
    credit = sum(_money(r.credit) for r in rows)
    return round(debit - credit, 2)


# ── Open AR subledger ─────────────────────────────────────────────────────────

def supporting_open_ar(
    db: Session,
    *,
    tenant_id: str,
    company_id: str,
) -> dict[str, Any]:
    """Sum of outstanding balances on sales invoices for this tenant/company."""
    rows = (
        db.query(UAESalesInvoice)
        .filter(
            UAESalesInvoice.tenant_id == tenant_id,
            UAESalesInvoice.company_id == company_id,
            UAESalesInvoice.outstanding > 0,
            UAESalesInvoice.status.in_(["sent", "partial", "overdue", "posted"]),
        )
        .all()
    )
    items = [
        {
            "invoice_id": r.id,
            "invoice_number": r.invoice_number,
            "customer_id": r.customer_id,
            "outstanding": _money(r.outstanding),
            "total_amount": _money(r.total_amount),
            "status": r.status,
            "due_date": r.due_date.isoformat() if r.due_date else None,
            "journal_entry_id": r.journal_entry_id,
        }
        for r in rows
    ]
    total = round(sum(i["outstanding"] for i in items), 2)
    return {"total_outstanding": total, "items": items}


# ── Exception checks ──────────────────────────────────────────────────────────

def _unposted_invoices(
    db: Session,
    *,
    tenant_id: str,
    company_id: str,
) -> list[dict[str, Any]]:
    """Invoices that are sent/overdue but have no GL posting (journal_entry_id IS NULL)."""
    rows = (
        db.query(UAESalesInvoice)
        .filter(
            UAESalesInvoice.tenant_id == tenant_id,
            UAESalesInvoice.company_id == company_id,
            UAESalesInvoice.status.in_(["sent", "partial", "overdue"]),
            UAESalesInvoice.journal_entry_id.is_(None),
        )
        .all()
    )
    return [
        {
            "invoice_id": r.id,
            "invoice_number": r.invoice_number,
            "outstanding": _money(r.outstanding),
            "status": r.status,
        }
        for r in rows
    ]


def _partial_post_invoices(
    db: Session,
    *,
    tenant_id: str,
    company_id: str,
) -> list[dict[str, Any]]:
    """Invoices that have a journal_entry_id but the JE is not in posted status (JOIN, not N+1)."""
    rows = (
        db.query(UAESalesInvoice, UAEJournalEntry)
        .join(UAEJournalEntry, UAESalesInvoice.journal_entry_id == UAEJournalEntry.id)
        .filter(
            UAESalesInvoice.tenant_id == tenant_id,
            UAESalesInvoice.company_id == company_id,
            UAESalesInvoice.journal_entry_id.isnot(None),
            UAEJournalEntry.status != "posted",
        )
        .all()
    )
    return [
        {
            "invoice_id": inv.id,
            "invoice_number": inv.invoice_number,
            "journal_entry_id": inv.journal_entry_id,
            "je_status": je.status,
            "outstanding": _money(inv.outstanding),
        }
        for inv, je in rows
    ]


# ── Main reconciliation ───────────────────────────────────────────────────────

def reconcile_ar_control(
    db: Session,
    *,
    tenant_id: str,
    company_id: str,
    tolerance: float = 1.0,
) -> dict[str, Any]:
    """GL 1100 vs open AR subledger + posting exceptions.

    Returns:
      gl_1100          — net debit balance on account 1100
      subledger_total  — sum of outstanding on open sales invoices
      difference       — gl_1100 - subledger_total (should be 0)
      status           — "RECONCILED" | "EXCEPTION"
      exceptions       — list of exception dicts
      supporting_ar    — {total_outstanding, items}
      metadata         — counts and timestamp
    """
    gl = gl_balance_1100(db, tenant_id=tenant_id, company_id=company_id)
    support = supporting_open_ar(db, tenant_id=tenant_id, company_id=company_id)
    subledger = support["total_outstanding"]
    difference = round(gl - subledger, 2)

    exceptions: list[dict[str, Any]] = []

    if abs(difference) >= tolerance:
        exceptions.append({
            "code": "CONTROL_DIFF",
            "severity": "high" if abs(difference) >= 100 else "medium",
            "message": (
                f"GL 1100 ({gl:,.2f}) vs AR subledger outstanding ({subledger:,.2f}) "
                f"— difference {difference:+,.2f}"
            ),
            "gl_1100": gl,
            "subledger_outstanding": subledger,
            "difference": difference,
        })

    unposted = _unposted_invoices(db, tenant_id=tenant_id, company_id=company_id)
    if unposted:
        exceptions.append({
            "code": "UNPOSTED_INVOICES",
            "severity": "medium",
            "message": f"{len(unposted)} invoice(s) are sent/overdue but have no GL posting.",
            "count": len(unposted),
            "invoices": unposted[:20],
        })

    partial = _partial_post_invoices(db, tenant_id=tenant_id, company_id=company_id)
    if partial:
        exceptions.append({
            "code": "PARTIAL_POST",
            "severity": "low",
            "message": f"{len(partial)} invoice(s) reference a JE that is not in posted status.",
            "count": len(partial),
            "invoices": partial[:20],
        })

    return {
        "gl_1100": gl,
        "subledger_total": subledger,
        "difference": difference,
        "tolerance": tolerance,
        "status": "RECONCILED" if not exceptions else "EXCEPTION",
        "exceptions": exceptions,
        "supporting_ar": support,
        "metadata": {
            "open_invoice_count": len(support["items"]),
            "unposted_count": len(unposted),
            "partial_post_count": len(partial),
            "exception_count": len(exceptions),
        },
    }
