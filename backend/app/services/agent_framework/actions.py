"""Actions an agent may prepare and a person may approve.

`prepare` checks the facts and builds the payload (all figures come from the database, not the model).
`execute` runs only from approvals.decide() and calls an existing business service, which re-validates
everything itself. No action posts to the general ledger or pays anyone.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Callable

from sqlalchemy.orm import Session

from app.models.agent_framework import AgentApproval
from app.models.uae_accounting_full import (
    UAEBankAccount, UAEBankStatement, UAEBankStatementLine, UAEJournalEntry, UAEJournalLine, UAESalesInvoice,
)
from app.services.agent_framework.core import PREPARE, Tool, ToolContext, ToolInputError, obj

APPROVAL_DAYS = 7
MAX_PER_EXECUTION = 5
_ID = {"type": "string", "minLength": 1, "maxLength": 64}
_WHY = {"type": "string", "minLength": 10, "maxLength": 2000,
        "description": "Why, citing the evidence you found. The approver reads this."}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def payload_sha(action: str, payload: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps([action, payload], sort_keys=True, default=str).encode()).hexdigest()


def request_approval(ctx: ToolContext, action: str, title: str, rationale: str, amount: Any,
                     payload: dict[str, Any]) -> dict[str, Any]:
    sha = payload_sha(action, payload)
    q = ctx.db.query(AgentApproval).filter(
        AgentApproval.workspace_id == ctx.ws, AgentApproval.company_id == ctx.company, AgentApproval.payload_sha == sha)
    same = q.filter(AgentApproval.status == "pending").first()
    if same and same.expires_at.replace(tzinfo=same.expires_at.tzinfo or timezone.utc) > _now():
        return {"approval_id": same.id, "status": "pending", "note": "The same request is already waiting for approval."}
    if q.filter(AgentApproval.status == "rejected", AgentApproval.decided_at > _now() - timedelta(days=30)).first():
        raise ToolInputError("A person rejected this exact request in the last 30 days. Do not ask again.")
    if len(ctx.approvals) >= MAX_PER_EXECUTION:
        raise ToolInputError(f"At most {MAX_PER_EXECUTION} approval requests per run")
    row = AgentApproval(
        execution_id=ctx.execution.id, workspace_id=ctx.ws, company_id=ctx.company, agent_key=ctx.execution.agent_key,
        action_type=action, title=title[:300], rationale=rationale, amount=amount, payload_json=payload, payload_sha=sha,
        requested_by=ctx.execution.requested_by, requested_by_user_id=ctx.execution.requested_by_user_id,
        expires_at=_now() + timedelta(days=APPROVAL_DAYS))
    ctx.db.add(row)
    ctx.db.commit()
    ctx.approvals.append(row)
    return {"approval_id": row.id, "status": "pending", "title": row.title,
            "note": "Waiting for a person. Nothing has been changed, sent or paid."}


# ── Bank match ───────────────────────────────────────────────────────────────

def _prepare_bank_match(ctx: ToolContext, a: dict) -> dict:
    line = (ctx.db.query(UAEBankStatementLine)
            .join(UAEBankStatement, UAEBankStatementLine.statement_id == UAEBankStatement.id)
            .join(UAEBankAccount, UAEBankStatement.bank_account_id == UAEBankAccount.id)
            .filter(UAEBankStatementLine.id == a["statement_line_id"], UAEBankStatement.tenant_id == ctx.ws,
                    UAEBankAccount.company_id == ctx.company).first())
    gl = (ctx.db.query(UAEJournalLine, UAEJournalEntry)
          .join(UAEJournalEntry, UAEJournalLine.journal_entry_id == UAEJournalEntry.id)
          .filter(UAEJournalLine.id == a["journal_line_id"], UAEJournalEntry.tenant_id == ctx.ws,
                  UAEJournalEntry.company_id == ctx.company, UAEJournalEntry.status == "posted",
                  UAEJournalLine.account_code.like("10%")).first())
    if line is None or gl is None:
        raise ToolInputError("Bank statement line or posted bank ledger line not found for this company")
    if line.match_status == "matched":
        raise ToolInputError("That bank statement line is already matched")
    bank = Decimal(line.credit or 0) - Decimal(line.debit or 0)
    book = Decimal(gl[0].debit or 0) - Decimal(gl[0].credit or 0)
    if abs(bank - book) >= Decimal("0.01"):
        raise ToolInputError(f"Amounts differ (bank {bank}, ledger {book}); a match needs equal amounts")
    if ctx.db.query(UAEBankStatementLine.id).filter(UAEBankStatementLine.matched_journal_line_id == gl[0].id).first():
        raise ToolInputError("That ledger line is already matched to another statement line")
    same_ref = bool((line.reference or "").strip()) and (line.reference or "").strip() == (gl[1].reference or "").strip()
    if not same_ref and _bank_match_is_ambiguous(ctx, line, bank):
        raise ToolInputError("More than one bank or ledger line has this amount around this date. Report it for a person to decide")
    payload = {"statement_line_id": line.id, "journal_line_id": gl[0].id, "amount": float(bank),
               "bank_date": str(line.transaction_date), "bank_description": line.description,
               "ledger_entry": gl[1].entry_number, "ledger_date": str(gl[1].entry_date),
               "ledger_description": gl[1].description}
    return request_approval(ctx, "confirm_bank_match",
                            f"Match bank line of {line.transaction_date} for {bank:,.2f} to ledger entry {gl[1].entry_number}",
                            a["rationale"], abs(bank), payload)


def _bank_match_is_ambiguous(ctx: ToolContext, line: UAEBankStatementLine, amount: Decimal, days: int = 7) -> bool:
    from app.services.uae_bank_recon_service import _get_unmatched_gl_entries

    if not line.transaction_date:
        return True
    lo, hi = line.transaction_date - timedelta(days=days), line.transaction_date + timedelta(days=days)
    ledger = [e for e in _get_unmatched_gl_entries(ctx.ws, lo, hi, ctx.db, ctx.company) if abs(e["amount"] - float(amount)) < 0.01]
    bank = (ctx.db.query(UAEBankStatementLine)
            .join(UAEBankStatement, UAEBankStatementLine.statement_id == UAEBankStatement.id)
            .join(UAEBankAccount, UAEBankStatement.bank_account_id == UAEBankAccount.id)
            .filter(UAEBankStatement.tenant_id == ctx.ws, UAEBankAccount.company_id == ctx.company,
                    UAEBankStatementLine.match_status != "matched", UAEBankStatementLine.transaction_date.between(lo, hi)).all())
    return len(ledger) > 1 or sum(abs(Decimal(b.credit or 0) - Decimal(b.debit or 0) - amount) < Decimal("0.01") for b in bank) > 1


def _run_bank_match(db: Session, ws: str, company: str, p: dict, actor: str) -> dict:
    from app.services.uae_bank_recon_service import confirm_bank_match

    return confirm_bank_match(db, tenant_id=ws, company_id=company, statement_line_id=p["statement_line_id"],
                              journal_line_id=p["journal_line_id"], actor=actor)


# ── Receipt allocation ───────────────────────────────────────────────────────

def _check_payer(db: Session, ws: str, company: str, receipt_je_id: str, invoices: list[UAESalesInvoice]) -> None:
    """Raise if it is not certain that this receipt pays these invoices. Checked when proposed and again when run."""
    from app.services.ar_receipt_match import allocation_problem, open_receipts

    receipt = next((r for r in open_receipts(db, ws, company) if r["receipt_je_id"] == receipt_je_id), None)
    if receipt is None:
        raise ToolInputError("This receipt has nothing left to allocate")
    open_invoices = db.query(UAESalesInvoice).filter(
        UAESalesInvoice.tenant_id == ws, UAESalesInvoice.company_id == company, UAESalesInvoice.outstanding > 0,
        UAESalesInvoice.status.in_(("sent", "posted", "overdue", "partial"))).all()
    for inv in invoices:
        if problem := allocation_problem(receipt, inv, open_invoices):
            raise ToolInputError(problem)


def _prepare_allocation(ctx: ToolContext, a: dict) -> dict:
    from app.services.ar_cash_application_service import CashApplicationError, receipt_summary

    try:
        receipt = receipt_summary(ctx.db, tenant_id=ctx.ws, company_id=ctx.company, receipt_je_id=a["receipt_je_id"])
    except CashApplicationError as exc:
        raise ToolInputError(exc.message) from exc
    items, total, chosen = [], Decimal(0), []
    if len({x["invoice_id"] for x in a["allocations"]}) != len(a["allocations"]):
        raise ToolInputError("Each invoice may appear once")
    for x in a["allocations"]:
        inv = ctx.db.query(UAESalesInvoice).filter(
            UAESalesInvoice.id == x["invoice_id"], UAESalesInvoice.tenant_id == ctx.ws,
            UAESalesInvoice.company_id == ctx.company).first()
        if inv is None:
            raise ToolInputError("Invoice not found for this company")
        amount = Decimal(str(x["amount"])).quantize(Decimal("0.01"))
        if amount <= 0 or amount > Decimal(str(inv.outstanding or 0)):
            raise ToolInputError(f"{inv.invoice_number} has {inv.outstanding} outstanding")
        total += amount
        chosen.append(inv)
        items.append({"invoice_id": inv.id, "invoice_number": inv.invoice_number, "amount": float(amount)})
    if total > Decimal(str(receipt["unallocated"])):
        raise ToolInputError(f"Only {receipt['unallocated']} of this receipt is unallocated")
    _check_payer(ctx.db, ctx.ws, ctx.company, a["receipt_je_id"], chosen)
    return request_approval(
        ctx, "allocate_receipt", f"Allocate {total:,.2f} of a customer receipt to {', '.join(i['invoice_number'] for i in items)}",
        a["rationale"], total, {"receipt_je_id": a["receipt_je_id"], "allocations": items})


def _run_allocation(db: Session, ws: str, company: str, p: dict, actor: str) -> dict:
    from app.services.ar_cash_application_service import apply_cash

    _check_payer(db, ws, company, p["receipt_je_id"], db.query(UAESalesInvoice).filter(
        UAESalesInvoice.tenant_id == ws, UAESalesInvoice.company_id == company,
        UAESalesInvoice.id.in_([i["invoice_id"] for i in p["allocations"]])).all())
    return apply_cash(db, tenant_id=ws, company_id=company, receipt_je_id=p["receipt_je_id"],
                      allocations=[{"invoice_id": i["invoice_id"], "amount": i["amount"]} for i in p["allocations"]],
                      allocation_date=date.today(), actor=actor)


# ── Collection email ─────────────────────────────────────────────────────────

# A model-written sentence must never carry payment details, links or new figures.
_UNSAFE_NOTE = re.compile(r"\d|https?:|www\.|@|iban|swift|account (number|details)|bank (account|details)", re.I)


def _prepare_email(ctx: ToolContext, a: dict) -> dict:
    from app.services.dunning_service import DunningError, draft_invoice_reminder

    note = (a.get("personal_note") or "").strip()
    if _UNSAFE_NOTE.search(note):
        raise ToolInputError("personal_note may not contain figures, links, addresses or bank details")
    try:
        d = draft_invoice_reminder(ctx.db, tenant_id=ctx.ws, company_id=ctx.company, invoice_id=a["invoice_id"], note=note)
    except DunningError as exc:
        raise ToolInputError(str(exc)) from exc
    return request_approval(ctx, "send_collection_email",
                            f"Email {d['customer_name']} about overdue invoice {d['invoice_number']}",
                            a["rationale"], Decimal(str(d["outstanding"])), d)


def _run_email(db: Session, ws: str, company: str, p: dict, actor: str) -> dict:
    from app.services.dunning_service import send_drafted_reminder

    return send_drafted_reminder(db, tenant_id=ws, company_id=company, draft=p)


# ── Draft payment run ────────────────────────────────────────────────────────

def _prepare_run(ctx: ToolContext, a: dict) -> dict:
    from app.services.ap_payment_run_service import _invoices_in_open_runs, list_eligible_invoices

    ids = list(dict.fromkeys(a["invoice_ids"]))
    try:
        eligible = {str(r["id"]): r for r in list_eligible_invoices(ctx.db, workspace_id=ctx.ws, company_id=ctx.company)}
    except ValueError as exc:
        raise ToolInputError(str(exc)) from exc
    missing = [i for i in ids if i not in eligible]
    if missing:
        raise ToolInputError(f"Not approved, already paid or not this company's: {', '.join(missing[:5])}")
    busy = _invoices_in_open_runs(ctx.db, workspace_id=ctx.ws, company_id=ctx.company, invoice_ids=ids)
    if busy:
        raise ToolInputError(f"Already in an open payment run: {', '.join(busy)}")
    rows = [{"invoice_id": i, "invoice_number": eligible[i]["invoice_number"], "vendor_name": eligible[i]["vendor_name"],
             "amount": eligible[i]["amount"], "due_date": eligible[i]["due_date"]} for i in ids]
    total = sum((Decimal(str(r["amount"])) for r in rows), Decimal(0))
    return request_approval(ctx, "create_draft_payment_run", f"Create a draft payment run of {len(rows)} invoice(s) for {total:,.2f}",
                            a["rationale"], total, {"invoices": rows, "total": float(total)})


def _run_payment_run(db: Session, ws: str, company: str, p: dict, actor: str) -> dict:
    from app.services.ap_payment_run_service import create_payment_run, list_eligible_invoices

    now = {str(r["id"]): r for r in list_eligible_invoices(db, workspace_id=ws, company_id=company)}
    for r in p["invoices"]:
        if r["invoice_id"] not in now or abs(now[r["invoice_id"]]["amount"] - r["amount"]) >= 0.01:
            raise ValueError(f"{r['invoice_number']} has changed since this was prepared; ask the agent to prepare it again")
    run = create_payment_run(db, workspace_id=ws, company_id=company, invoice_ids=[r["invoice_id"] for r in p["invoices"]],
                             created_by=actor, notes="Prepared by the AP agent and approved for drafting")
    return {"payment_run_id": run.id, "run_number": run.run_number, "status": run.status,
            "note": "Draft only. It still needs the normal submit, approve and execute steps; nothing has been paid."}


@dataclass(frozen=True)
class Action:
    label: str
    effect: str
    execute: Callable[[Session, str, str, dict, str], dict]


ACTIONS: dict[str, Action] = {
    "confirm_bank_match": Action("Bank match", "Links the bank statement line to the ledger line. The ledger is not changed.", _run_bank_match),
    "allocate_receipt": Action("Receipt allocation", "Applies a receipt that is already posted to the invoices listed. No journal is posted.", _run_allocation),
    "send_collection_email": Action("Collection email", "Sends exactly the email shown to the customer's address on file.", _run_email),
    "create_draft_payment_run": Action("Draft payment run", "Creates a draft run. Nothing is paid until it is submitted, approved and executed in Accounts Payable.", _run_payment_run),
}

ACTION_TOOLS = [
    Tool("propose_bank_match", "Ask a person to confirm that a bank statement line and a posted ledger line are the same transaction. Amounts must be equal.",
         PREPARE, obj(["statement_line_id", "journal_line_id", "rationale"], statement_line_id=_ID, journal_line_id=_ID, rationale=_WHY),
         _prepare_bank_match),
    Tool("propose_receipt_allocation", "Ask a person to approve applying an unallocated customer receipt to open invoices.",
         PREPARE, obj(["receipt_je_id", "allocations", "rationale"], receipt_je_id=_ID, rationale=_WHY,
                      allocations={"type": "array", "minItems": 1, "maxItems": 20, "items": obj(
                          ["invoice_id", "amount"], invoice_id=_ID, amount={"type": "number", "minimum": 0.01})}),
         _prepare_allocation),
    Tool("draft_collection_email", "Draft a reminder for one overdue invoice, for a person to read and approve before it is sent. The figures and payment wording come from the system; you may add one short personal sentence.",
         PREPARE, obj(["invoice_id", "rationale"], invoice_id=_ID, rationale=_WHY,
                      personal_note={"type": "string", "maxLength": 400}), _prepare_email),
    Tool("propose_payment_run", "Ask a person to approve creating a DRAFT payment run. It does not pay anyone. Leave out invoices with an unresolved exception.",
         PREPARE, obj(["invoice_ids", "rationale"], rationale=_WHY,
                      invoice_ids={"type": "array", "items": _ID, "minItems": 1, "maxItems": 50}), _prepare_run),
]
