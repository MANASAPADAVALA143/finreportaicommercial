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

import re
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.uae_accounting_full import UAECashAllocation, UAEJournalEntry, UAEJournalLine, UAESalesInvoice
from app.services.ar_invoice_post_service import AR_RECEIVABLE_CODE

# AR_RECEIPT_SOURCE is "AR_RECEIPT"; AR_CASH_APP_SOURCE is "AR_CASH_APP"
_AR_SOURCES = {"AR_RECEIPT", "AR_CASH_APP", "AR_INVOICE", "AR_CREDIT_NOTE", "AR_CREDIT_NOTE_VOID"}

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
    """Outstanding on open sales invoices whose GL journal is POSTED (the GL-comparable subledger).

    Invoices with no journal, or a journal not in posted status, are not in GL 1100 and so
    are excluded here; they are reported separately as UNPOSTED_INVOICES / PARTIAL_POST.
    """
    rows = (
        db.query(UAESalesInvoice)
        .join(UAEJournalEntry, UAESalesInvoice.journal_entry_id == UAEJournalEntry.id)
        .filter(
            UAESalesInvoice.tenant_id == tenant_id,
            UAESalesInvoice.company_id == company_id,
            UAESalesInvoice.outstanding > 0,
            UAESalesInvoice.status.in_(["sent", "partial", "overdue", "posted"]),
            UAEJournalEntry.status == "posted",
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


# ── Orphan GL lines ───────────────────────────────────────────────────────────

def _orphan_gl_lines(
    db: Session,
    *,
    tenant_id: str,
    company_id: str,
) -> list[dict[str, Any]]:
    """JE lines on account 1100 whose JE is NOT linked to any sales invoice.

    Legitimate 1100 postings come from AR invoice JEs and AR receipt JEs.
    Any other source is an orphan (manual entry, error, unmatched receipt).
    """
    # Collect all JE IDs linked to sales invoices (invoice JEs + receipt JEs via UAECashAllocation)
    invoice_je_ids: set[str] = set(
        r[0]
        for r in db.query(UAESalesInvoice.journal_entry_id)
        .filter(
            UAESalesInvoice.tenant_id == tenant_id,
            UAESalesInvoice.company_id == company_id,
            UAESalesInvoice.journal_entry_id.isnot(None),
        )
        .all()
        if r[0]
    )
    receipt_je_ids: set[str] = set(
        r[0]
        for r in db.query(UAECashAllocation.receipt_je_id)
        .filter(
            UAECashAllocation.tenant_id == tenant_id,
            UAECashAllocation.company_id == company_id,
        )
        .all()
        if r[0]
    )
    # Also collect receipt JEs from uae_journal_entries with AR_RECEIPT / AR_CASH_APP source
    ar_source_je_ids: set[str] = set(
        r[0]
        for r in db.query(UAEJournalEntry.id)
        .filter(
            UAEJournalEntry.tenant_id == tenant_id,
            UAEJournalEntry.company_id == company_id,
            UAEJournalEntry.source.in_(list(_AR_SOURCES)),
        )
        .all()
        if r[0]
    )
    known_je_ids = invoice_je_ids | receipt_je_ids | ar_source_je_ids

    # Find JE lines on 1100 from JEs NOT in the known set
    rows = (
        db.query(UAEJournalLine, UAEJournalEntry)
        .join(UAEJournalEntry, UAEJournalLine.journal_entry_id == UAEJournalEntry.id)
        .filter(
            UAEJournalEntry.tenant_id == tenant_id,
            UAEJournalEntry.company_id == company_id,
            UAEJournalEntry.status == "posted",
            UAEJournalLine.account_code == AR_RECEIVABLE_CODE,
        )
        .all()
    )
    orphans = []
    for line, je in rows:
        if je.id not in known_je_ids:
            orphans.append({
                "journal_entry_id": je.id,
                "entry_date": je.entry_date.isoformat() if je.entry_date else None,
                "source": je.source,
                "description": je.description,
                "debit": _money(line.debit),
                "credit": _money(line.credit),
                "net": _money((line.debit or 0) - (line.credit or 0)),
            })
    return orphans


# ── Unapplied receipts ────────────────────────────────────────────────────────

def _unapplied_receipts(
    db: Session,
    *,
    tenant_id: str,
    company_id: str | None,
) -> dict[str, Any]:
    """Cash-application receipts (AR_CASH_APP) with an unallocated balance.

    DR bank / CR 1100 entries that have reduced GL 1100 but not yet any invoice outstanding.
    Direct single-invoice receipts (AR_RECEIPT) reduce the invoice immediately and are never unapplied.
    """
    # Get all posted AR receipt JEs
    je_q = db.query(UAEJournalEntry).filter(
        UAEJournalEntry.tenant_id == tenant_id,
        UAEJournalEntry.status == "posted",
        UAEJournalEntry.source == "AR_CASH_APP",
    )
    if company_id:
        je_q = je_q.filter(UAEJournalEntry.company_id == company_id)
    receipt_jes = je_q.all()

    if not receipt_jes:
        # Nothing to allocate, so do not touch uae_cash_allocations (absent until migration 038).
        return {"count": 0, "total_unapplied": 0.0, "items": []}

    # Sum allocated amounts per receipt JE
    alloc_sums = dict(
        db.query(UAECashAllocation.receipt_je_id, func.sum(UAECashAllocation.allocated_amount))
        .filter(UAECashAllocation.tenant_id == tenant_id)
        .group_by(UAECashAllocation.receipt_je_id)
        .all()
    )

    unapplied = []
    total_unapplied = 0.0
    for je in receipt_jes:
        # Total receipt amount = sum of credit lines on 1100 (the offset to bank debit)
        total = sum(
            _money(line.credit)
            for line in je.lines
            if line.account_code == AR_RECEIVABLE_CODE
        )
        allocated = _money(alloc_sums.get(je.id, 0))
        balance = round(total - allocated, 2)
        if balance > 0.01:
            # post_unallocated_receipt records the payer on the bank line.
            payer = next((m.group(1) for line in je.lines
                          if (m := re.fullmatch(r"Receipt from customer (\S+)", (line.description or "").strip()))), None)
            unapplied.append({
                "receipt_je_id": je.id,
                "entry_date": je.entry_date.isoformat() if je.entry_date else None,
                "receipt_total": total,
                "allocated": allocated,
                "unallocated_balance": balance,
                "description": je.description,
                "customer_id": payer,
            })
            total_unapplied += balance

    return {
        "count": len(unapplied),
        "total_unapplied": round(total_unapplied, 2),
        "items": unapplied,
    }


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
    unapplied = _unapplied_receipts(db, tenant_id=tenant_id, company_id=company_id)
    subledger = support["total_outstanding"]
    # Unapplied cash has already credited 1100 but not yet reduced any invoice, so the
    # expected GL balance is invoices outstanding LESS unapplied cash.
    expected_gl = round(subledger - unapplied["total_unapplied"], 2)
    difference = round(gl - expected_gl, 2)

    exceptions: list[dict[str, Any]] = []

    if abs(difference) >= tolerance:
        exceptions.append({
            "code": "CONTROL_DIFF",
            "severity": "high" if abs(difference) >= 100 else "medium",
            "message": (
                f"GL 1100 ({gl:,.2f}) vs expected ({expected_gl:,.2f} = AR outstanding {subledger:,.2f} less unapplied cash) "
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

    orphans = _orphan_gl_lines(db, tenant_id=tenant_id, company_id=company_id)
    if orphans:
        orphan_net = round(sum(o["net"] for o in orphans), 2)
        exceptions.append({
            "code": "ORPHAN_GL",
            "severity": "high",
            "message": (
                f"{len(orphans)} GL line(s) on account 1100 have no matching AR source "
                f"(net {orphan_net:+,.2f}). Manual JE or unmatched receipt."
            ),
            "count": len(orphans),
            "net_amount": orphan_net,
            "lines": orphans[:20],
        })

    if unapplied["count"] > 0:
        exceptions.append({
            "code": "UNAPPLIED_RECEIPTS",
            "severity": "medium",
            "message": (
                f"{unapplied['count']} receipt(s) have an unallocated balance of "
                f"{unapplied['total_unapplied']:,.2f} — cash received but not matched to invoices."
            ),
            "count": unapplied["count"],
            "total_unapplied": unapplied["total_unapplied"],
            "receipts": unapplied["items"],
        })

    return {
        "gl_1100": gl,
        "subledger_total": subledger,
        "unapplied_cash": unapplied["total_unapplied"],
        "expected_gl_1100": expected_gl,
        "difference": difference,
        "tolerance": tolerance,
        "status": "RECONCILED" if not exceptions else "EXCEPTION",
        "exceptions": exceptions,
        "supporting_ar": support,
        "unapplied_receipts": unapplied,
        "metadata": {
            "open_invoice_count": len(support["items"]),
            "unposted_count": len(unposted),
            "partial_post_count": len(partial),
            "orphan_gl_count": len(orphans),
            "unapplied_receipt_count": unapplied["count"],
            "exception_count": len(exceptions),
        },
    }
