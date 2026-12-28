"""Who paid, and for which invoice: the one rule for linking unallocated customer receipts to invoices.

An equal amount is never proof on its own, because two customers can owe the same sum. Identity comes from
the invoice number on the receipt, or from the customer recorded when the receipt was posted. Anything else
is ambiguous and goes to a person.
"""
from __future__ import annotations

import re
from collections import defaultdict
from typing import Any, Iterable

from sqlalchemy.orm import Session

from app.models.uae_accounting_full import UAESalesInvoice

COVERED = "receipt_covers_invoice"
REVIEW = "receipt_needs_review"
_CENT = 0.009


def names_invoice(invoice_number: str | None, text: str | None) -> bool:
    """The whole number appears in the text ("INV-1" is not named by "INV-10")."""
    number = (invoice_number or "").strip()
    return bool(number) and re.search(rf"(?<![A-Za-z0-9]){re.escape(number)}(?![A-Za-z0-9])", text or "", re.I) is not None


def names_customer(customer_name: str | None, text: str | None) -> bool:
    words = lambda s: " ".join(re.findall(r"\w+", (s or "").lower()))  # noqa: E731
    name = words(customer_name)
    return len(name) >= 5 and f" {name} " in f" {words(text)} "


def open_receipts(db: Session, tenant_id: str, company_id: str) -> list[dict[str, Any]]:
    from app.services.ar_control_recon_service import _unapplied_receipts

    return _unapplied_receipts(db, tenant_id=tenant_id, company_id=company_id)["items"]


def reminder_holds(invoices: Iterable[UAESalesInvoice], receipts: list[dict[str, Any]]) -> dict[str, str]:
    """Invoice id -> COVERED or REVIEW for overdue invoices that must not be chased yet.

    A customer's unallocated cash holds every invoice it could pay in full. If it cannot pay all of them, it is
    unclear which one was paid, so they are held for review. Another customer's receipt never holds an invoice.
    """
    invoices = list(invoices)
    holds: dict[str, str] = {}
    cash: dict[str, float] = defaultdict(float)
    for r in receipts:
        payer = r.get("customer_id")
        named = [i for i in invoices if names_invoice(i.invoice_number, r["description"])]
        if named:
            certain = (len(named) == 1 and payer in (None, named[0].customer_id)
                       and r["unallocated_balance"] >= float(named[0].outstanding or 0) - _CENT)
            for i in named:
                holds[i.id] = COVERED if certain else REVIEW
        elif payer:
            cash[payer] += r["unallocated_balance"]
        else:
            for i in invoices:
                if abs(r["unallocated_balance"] - float(i.outstanding or 0)) <= _CENT:
                    holds.setdefault(i.id, REVIEW)
    for payer, total in cash.items():
        payable = [i for i in invoices if i.customer_id == payer and i.id not in holds and float(i.outstanding or 0) <= total + _CENT]
        enough = sum(float(i.outstanding or 0) for i in payable) <= total + _CENT
        holds.update({i.id: COVERED if enough else REVIEW for i in payable})
    return holds


def allocation_candidates(receipt: dict[str, Any], invoices: Iterable[UAESalesInvoice]) -> tuple[list[UAESalesInvoice], UAESalesInvoice | None]:
    """(invoices this receipt may pay, the single one that is certain or None)."""
    invoices = list(invoices)
    payer, balance = receipt.get("customer_id"), receipt["unallocated_balance"]
    named = [i for i in invoices if names_invoice(i.invoice_number, receipt["description"])]
    same = [i for i in invoices if abs(float(i.outstanding or 0) - balance) <= _CENT and (not payer or i.customer_id == payer)]
    if named:
        certain = named[0] if len(named) == 1 and payer in (None, named[0].customer_id) else None
    else:
        certain = same[0] if payer and len(same) == 1 else None
    return list({i.id: i for i in [*named, *same]}.values()), certain


def allocation_problem(receipt: dict[str, Any], invoice: UAESalesInvoice, open_invoices: Iterable[UAESalesInvoice]) -> str | None:
    """Why an agent may not propose applying this receipt to this invoice, or None."""
    payer = receipt.get("customer_id")
    if payer and payer != invoice.customer_id:
        return f"This receipt is from a different customer than {invoice.invoice_number}"
    if names_invoice(invoice.invoice_number, receipt["description"]):
        return None
    if not payer:
        return "The receipt does not show who paid. An equal amount is not proof; a person must identify the customer"
    twins = [i for i in open_invoices if i.customer_id == payer and abs(float(i.outstanding or 0) - float(invoice.outstanding or 0)) <= _CENT]
    if len(twins) > 1:
        return f"This customer has {len(twins)} open invoices for the same amount; a person must choose"
    return None
