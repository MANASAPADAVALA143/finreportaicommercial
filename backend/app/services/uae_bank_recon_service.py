"""
UAE Bank Reconciliation Service
================================
Three-step AI-assisted matching for UAE bank formats:
  Step 1 – Exact match  (amount + date + reference)
  Step 2 – Fuzzy match  (amount within 0.01 + date ±3 days)
  Step 3 – Claude AI    (semantic description matching)

Supported statement formats:
  ENBD, FAB, ADCB, RAKBank, DIB  (CSV + text patterns)
"""
from __future__ import annotations

import csv
import io
import logging
import re
import uuid
from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.models.uae_accounting_full import (
    UAEBankAccount,
    UAEBankStatement,
    UAEBankStatementLine,
    UAEJournalEntry,
    UAEJournalLine,
)

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Bank format parsers
# ---------------------------------------------------------------------------

OPEN_LINE_STATUSES = ("unmatched", "suggested")

_DATE_FMTS = ["%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%d %b %Y", "%d-%b-%Y", "%d/%m/%y"]


def _parse_date(s: str) -> date | None:
    s = s.strip()
    for fmt in _DATE_FMTS:
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    return None


def _to_float(s: str) -> float:
    """Strip currency symbols and commas, return float."""
    s = re.sub(r"[^\d.\-]", "", s.replace(",", ""))
    return float(s) if s else 0.0


def parse_enbd_csv(text: str) -> list[dict[str, Any]]:
    """ENBD Emirates NBD CSV format."""
    lines = []
    reader = csv.DictReader(io.StringIO(text))
    for row in reader:
        # ENBD columns: Date, Description, Debit Amount, Credit Amount, Balance
        txn_date = _parse_date(row.get("Date", ""))
        if not txn_date:
            continue
        debit  = _to_float(row.get("Debit Amount",  "0"))
        credit = _to_float(row.get("Credit Amount", "0"))
        amount = credit - debit          # positive = money in
        lines.append({
            "txn_date":    txn_date,
            "description": row.get("Description", "").strip(),
            "amount":      amount,
            "reference":   row.get("Reference", "").strip(),
            "balance":     _to_float(row.get("Balance", "0")),
        })
    return lines


def parse_fab_csv(text: str) -> list[dict[str, Any]]:
    """FAB (First Abu Dhabi Bank) CSV format."""
    lines = []
    reader = csv.DictReader(io.StringIO(text))
    for row in reader:
        # FAB columns: Transaction Date, Narrative, Withdrawals, Deposits, Running Balance
        txn_date = _parse_date(row.get("Transaction Date", ""))
        if not txn_date:
            continue
        withdrawals = _to_float(row.get("Withdrawals", "0"))
        deposits    = _to_float(row.get("Deposits",    "0"))
        amount      = deposits - withdrawals
        lines.append({
            "txn_date":    txn_date,
            "description": row.get("Narrative", "").strip(),
            "amount":      amount,
            "reference":   "",
            "balance":     _to_float(row.get("Running Balance", "0")),
        })
    return lines


def parse_adcb_csv(text: str) -> list[dict[str, Any]]:
    """ADCB (Abu Dhabi Commercial Bank) CSV format."""
    lines = []
    reader = csv.DictReader(io.StringIO(text))
    for row in reader:
        # ADCB: Value Date, Description, Debit, Credit, Balance
        txn_date = _parse_date(row.get("Value Date", "") or row.get("Transaction Date", ""))
        if not txn_date:
            continue
        debit  = _to_float(row.get("Debit",  "0"))
        credit = _to_float(row.get("Credit", "0"))
        amount = credit - debit
        lines.append({
            "txn_date":    txn_date,
            "description": row.get("Description", "").strip(),
            "amount":      amount,
            "reference":   row.get("Cheque No", "").strip(),
            "balance":     _to_float(row.get("Balance", "0")),
        })
    return lines


def parse_rakbank_csv(text: str) -> list[dict[str, Any]]:
    """RAKBank CSV format."""
    lines = []
    reader = csv.DictReader(io.StringIO(text))
    for row in reader:
        txn_date = _parse_date(row.get("Date", "") or row.get("Transaction Date", ""))
        if not txn_date:
            continue
        debit  = _to_float(row.get("Debit",  "0"))
        credit = _to_float(row.get("Credit", "0"))
        amount = credit - debit
        lines.append({
            "txn_date":    txn_date,
            "description": row.get("Particulars", row.get("Description", "")).strip(),
            "amount":      amount,
            "reference":   row.get("Ref No", "").strip(),
            "balance":     _to_float(row.get("Balance", "0")),
        })
    return lines


def parse_dib_csv(text: str) -> list[dict[str, Any]]:
    """DIB (Dubai Islamic Bank) CSV format."""
    lines = []
    reader = csv.DictReader(io.StringIO(text))
    for row in reader:
        txn_date = _parse_date(row.get("Transaction Date", "") or row.get("Date", ""))
        if not txn_date:
            continue
        debit  = _to_float(row.get("Withdrawal", row.get("Debit",  "0")))
        credit = _to_float(row.get("Deposit",    row.get("Credit", "0")))
        amount = credit - debit
        lines.append({
            "txn_date":    txn_date,
            "description": row.get("Description", row.get("Narration", "")).strip(),
            "amount":      amount,
            "reference":   row.get("Transaction Ref", "").strip(),
            "balance":     _to_float(row.get("Balance", "0")),
        })
    return lines


_BANK_PARSERS = {
    "ENBD":    parse_enbd_csv,
    "FAB":     parse_fab_csv,
    "ADCB":    parse_adcb_csv,
    "RAKBank": parse_rakbank_csv,
    "DIB":     parse_dib_csv,
}


def parse_bank_statement(text: str, bank_name: str) -> list[dict[str, Any]]:
    """Auto-detect or use specified bank parser."""
    parser = _BANK_PARSERS.get(bank_name)
    if not parser:
        # Auto-detect by header inspection
        first_line = text.split("\n")[0].lower()
        if "narrative" in first_line:
            parser = parse_fab_csv
        elif "value date" in first_line:
            parser = parse_adcb_csv
        elif "particulars" in first_line:
            parser = parse_rakbank_csv
        elif "withdrawal" in first_line or "narration" in first_line:
            parser = parse_dib_csv
        else:
            parser = parse_enbd_csv   # default
    return parser(text)


# ---------------------------------------------------------------------------
# Import statement into DB
# ---------------------------------------------------------------------------

def import_bank_statement(
    tenant_id: str,
    bank_account_id: str,
    statement_date: date,
    opening_balance: float,
    closing_balance: float,
    csv_text: str,
    bank_name: str,
    db: Session,
) -> UAEBankStatement:
    """Parse CSV and persist statement + lines."""
    rows = parse_bank_statement(csv_text, bank_name)

    stmt = UAEBankStatement(
        id              = str(uuid.uuid4()),
        tenant_id       = tenant_id,
        bank_account_id = bank_account_id,
        statement_date  = statement_date,
        opening_balance = opening_balance,
        closing_balance = closing_balance,
        status          = "pending",
    )
    db.add(stmt)
    db.flush()

    for row in rows:
        amt = row["amount"]   # positive = credit (money in)
        line = UAEBankStatementLine(
            id              = str(uuid.uuid4()),
            statement_id    = stmt.id,
            transaction_date= row["txn_date"],
            description     = row["description"],
            debit           = max(-amt, 0),   # money out
            credit          = max(amt,  0),   # money in
            reference       = row["reference"],
            balance         = row["balance"],
            match_status    = "unmatched",
        )
        db.add(line)

    db.commit()
    db.refresh(stmt)
    logger.info("Imported %d bank statement lines for account %s", len(rows), bank_account_id)
    return stmt


# ---------------------------------------------------------------------------
# Three-step matching engine
# ---------------------------------------------------------------------------

def _get_unmatched_gl_entries(
    tenant_id: str,
    from_date: date,
    to_date: date,
    db: Session,
    company_id: str | None = None,
) -> list[dict[str, Any]]:
    """Posted cash/bank JE lines (account codes 10xx) not already matched to a bank statement line."""
    q = (
        db.query(UAEJournalLine.id, UAEJournalLine.debit, UAEJournalLine.credit, UAEJournalEntry.id,
                 UAEJournalEntry.entry_date, UAEJournalEntry.description, UAEJournalEntry.reference)
        .join(UAEJournalEntry, UAEJournalLine.journal_entry_id == UAEJournalEntry.id)
        .filter(
            UAEJournalEntry.tenant_id == tenant_id,
            UAEJournalEntry.status == "posted",
            UAEJournalEntry.entry_date >= from_date,
            UAEJournalEntry.entry_date <= to_date,
            UAEJournalLine.account_code.like("10%"),
        )
        .order_by(UAEJournalEntry.entry_date, UAEJournalEntry.id, UAEJournalLine.id)
    )
    if company_id:
        q = q.filter(UAEJournalEntry.company_id == company_id)
    rows = q.all()
    line_ids = [r[0] for r in rows]
    already_matched: set[str] = set()
    for start in range(0, len(line_ids), 500):
        already_matched |= {lid for (lid,) in db.query(UAEBankStatementLine.matched_journal_line_id).filter(
            UAEBankStatementLine.matched_journal_line_id.in_(line_ids[start:start + 500]))}
    return [
        {
            "je_id": je_id, "line_id": line_id, "entry_date": entry_date, "description": description,
            "reference": reference or "",
            # positive = debit (cash in); float so it compares with statement amounts
            "amount": float(debit or 0) - float(credit or 0),
        }
        for line_id, debit, credit, je_id, entry_date, description, reference in rows
        if line_id not in already_matched
    ]


def _by_amount(gl_entries: list[dict[str, Any]]) -> dict[int, list[dict[str, Any]]]:
    """Candidates keyed by amount in cents (both match steps require the amount to agree to 0.01)."""
    index: dict[int, list[dict[str, Any]]] = {}
    for pos, entry in enumerate(gl_entries):
        entry["_pos"] = pos
        index.setdefault(round(entry["amount"] * 100), []).append(entry)
    return index


def _candidates(index: dict[int, list[dict[str, Any]]], amount: float) -> list[dict[str, Any]]:
    cents = round(amount * 100)
    return index.get(cents, []) + index.get(cents - 1, []) + index.get(cents + 1, [])


def _bl_amount(bl: UAEBankStatementLine) -> float:
    """Net amount: positive = credit (money in), negative = debit (money out)."""
    return float(bl.credit or 0) - float(bl.debit or 0)


def _exact_match(
    bank_line: UAEBankStatementLine,
    gl_entries: list[dict[str, Any]],
    matched_gl: set[str],
) -> dict[str, Any] | None:
    """Step 1: exact amount + date + reference."""
    bl_amt  = _bl_amount(bank_line)
    bl_date = bank_line.transaction_date
    for entry in gl_entries:
        if entry["line_id"] in matched_gl:
            continue
        amount_ok = abs(bl_amt - entry["amount"]) < 0.01
        date_ok   = bl_date == entry["entry_date"]
        ref_ok    = (
            bank_line.reference
            and entry["reference"]
            and bank_line.reference.strip() == entry["reference"].strip()
        )
        if amount_ok and date_ok and ref_ok:
            return entry
    return None


def _fuzzy_matches(
    bank_lines: list[UAEBankStatementLine],
    index: Any,
    matched_gl: set[str],
) -> tuple[dict[str, dict[str, Any]], set[str]]:
    """Step 2: amount within 0.01 + date ±3 days, only where exactly one bank line and one ledger line fit.

    Returns ({statement line id: ledger entry}, {ambiguous statement line ids}). Two customers can pay the same
    amount in the same week, so lines with more than one possible partner are left for a person.
    """
    options: dict[str, list[dict[str, Any]]] = {}
    wanted: dict[str, int] = defaultdict(int)
    for bl in bank_lines:
        amount = _bl_amount(bl)
        options[bl.id] = [
            e for e in _candidates(index, amount)
            if e["line_id"] not in matched_gl and abs(amount - e["amount"]) < 0.01
            and abs((bl.transaction_date - e["entry_date"]).days) <= 3
        ]
        for e in options[bl.id]:
            wanted[e["line_id"]] += 1
    single = {k: v[0] for k, v in options.items() if len(v) == 1 and wanted[v[0]["line_id"]] == 1}
    return single, {k for k, v in options.items() if v and k not in single}


def _ai_match(
    bank_line: UAEBankStatementLine,
    gl_entries: list[dict[str, Any]],
    matched_gl: set[str],
) -> dict[str, Any] | None:
    """
    Step 3: Claude AI semantic matching (a suggestion only; a person confirms it).
    Skipped if the AI provider is not configured (returns None).
    """
    from app.services import llm_service

    if not llm_service.is_configured():
        return None

    # Only try entries within ±7 days and amount within 5%
    bl_amt  = _bl_amount(bank_line)
    bl_date = bank_line.transaction_date
    candidates = []
    for entry in gl_entries:
        if entry["line_id"] in matched_gl:
            continue
        date_diff   = abs((bl_date - entry["entry_date"]).days)
        amount_diff = abs(bl_amt - entry["amount"])
        amount_pct  = amount_diff / max(abs(bl_amt), 1)
        if date_diff <= 7 and amount_pct <= 0.05:
            candidates.append(entry)

    if not candidates:
        return None

    try:
        candidates_text = "\n".join(
            f'{i+1}. Date:{e["entry_date"]} Amt:{e["amount"]:.2f} Desc:{(e["description"] or "")[:80]}'
            for i, e in enumerate(candidates)
        )

        reply = llm_service.invoke(
            f"Bank statement line:\n"
            f"  Date: {bl_date}  Amount: {bl_amt:.2f}\n"
            f"  Description: {(bank_line.description or '')[:120]}\n\n"
            f"GL candidates:\n{candidates_text}\n\n"
            "Reply with ONLY the candidate number (1,2,3…) that best matches, "
            "or 0 if none match. No explanation.",
            max_tokens=50,
        )
        choice = int(re.search(r"\d+", reply).group())
        if 1 <= choice <= len(candidates):
            return candidates[choice - 1]
    except Exception as exc:
        logger.warning("AI match failed: %s", exc)
    return None


def run_reconciliation(
    tenant_id: str,
    statement_id: str,
    db: Session,
    *,
    company_id: str | None = None,
    use_ai: bool = True,
) -> dict[str, Any]:
    """
    Run three-step matching for all unmatched lines in a statement.

    `company_id` limits candidate ledger lines to that company (defaults to the bank
    account's company). `use_ai=False` skips the model step so results are repeatable.
    AI matches are stored as "suggested" for a person to confirm; only the deterministic
    steps mark a line matched.
    Returns summary: {total, exact, fuzzy, ai, unmatched}
    """
    stmt = db.query(UAEBankStatement).filter_by(id=statement_id, tenant_id=tenant_id).first()
    if not stmt:
        raise ValueError(f"Statement {statement_id} not found")
    if company_id is None and stmt.bank_account is not None:
        company_id = stmt.bank_account.company_id

    bank_lines = (
        db.query(UAEBankStatementLine)
        .filter(UAEBankStatementLine.statement_id == statement_id,
                UAEBankStatementLine.match_status.in_(OPEN_LINE_STATUSES))
        .all()
    )

    # Fetch GL entries spanning statement period ±7 days
    dates = [line.transaction_date for line in bank_lines if line.transaction_date]
    if not dates:
        return {"total": 0, "exact": 0, "fuzzy": 0, "ai": 0, "unmatched": 0}

    from_date = min(dates) - timedelta(days=7)
    to_date   = max(dates) + timedelta(days=7)
    gl_entries = _get_unmatched_gl_entries(tenant_id, from_date, to_date, db, company_id)
    index = _by_amount(gl_entries)

    matched_gl: set[str] = set()
    counts = {"exact": 0, "fuzzy": 0, "ai": 0, "unmatched": 0}

    # Each method runs over every line before the next, so a date-only match cannot take a
    # ledger line that another statement line identifies by its reference.
    remaining = [bl for bl in bank_lines if bl.transaction_date]
    undated = len(bank_lines) - len(remaining)
    def _link(bl: UAEBankStatementLine, entry: dict[str, Any], method: str) -> None:
        bl.match_status = "matched"
        bl.matched_journal_line_id = entry["line_id"]
        bl.ai_narration = f"matched:{method}"
        matched_gl.add(entry["line_id"])
        counts[method] += 1

    still_open = []
    for bl in remaining:
        entry = _exact_match(bl, sorted(_candidates(index, _bl_amount(bl)), key=lambda e: e["_pos"]), matched_gl)
        if entry:
            _link(bl, entry, "exact")
        else:
            still_open.append(bl)
    single, ambiguous = _fuzzy_matches(still_open, index, matched_gl)
    remaining = []
    for bl in still_open:
        if bl.id in single:
            _link(bl, single[bl.id], "fuzzy")
            continue
        if bl.id in ambiguous:
            bl.ai_narration = "review:more than one line has this amount and date"
        remaining.append(bl)
    for bl in remaining if use_ai else []:
        match = _ai_match(bl, gl_entries, matched_gl)
        if match:
            bl.match_status = "suggested"
            bl.ai_narration = f"suggested:ai:{match['line_id']}"
            matched_gl.add(match["line_id"])
            counts["ai"] += 1
    counts["unmatched"] = undated + len(remaining) - counts["ai"]

    # Update statement status (a suggestion is still open until someone confirms it)
    settled = counts["exact"] + counts["fuzzy"]
    if settled == len(bank_lines):
        stmt.status = "reconciled"
    elif settled:
        stmt.status = "partial"

    db.commit()

    return {
        "total":     len(bank_lines),
        "exact":     counts["exact"],
        "fuzzy":     counts["fuzzy"],
        "ai":        counts["ai"],
        "unmatched": counts["unmatched"],
        "statement_status": stmt.status,
    }


class BankMatchError(ValueError):
    """The requested bank match is not valid; nothing was changed."""


def confirm_bank_match(
    db: Session,
    *,
    tenant_id: str,
    company_id: str,
    statement_line_id: str,
    journal_line_id: str,
    actor: str | None = None,
) -> dict[str, Any]:
    """Link one statement line to one posted bank ledger line after a person has confirmed it.

    Writes only the statement line: the general ledger is never changed. The company, the posted
    status, the amount and that neither side is already matched are all re-checked here.
    """
    row = (
        db.query(UAEBankStatementLine, UAEBankStatement)
        .join(UAEBankStatement, UAEBankStatementLine.statement_id == UAEBankStatement.id)
        .join(UAEBankAccount, UAEBankStatement.bank_account_id == UAEBankAccount.id)
        .filter(UAEBankStatementLine.id == statement_line_id, UAEBankStatement.tenant_id == tenant_id,
                UAEBankAccount.company_id == company_id)
        .with_for_update(of=UAEBankStatementLine)
        .first()
    )
    if row is None:
        raise BankMatchError("Bank statement line not found for this company")
    line, stmt = row
    if line.match_status == "matched":
        if line.matched_journal_line_id == journal_line_id:
            return {"statement_line_id": line.id, "journal_line_id": journal_line_id, "already_matched": True}
        raise BankMatchError("Bank statement line is already matched")
    gl = (
        db.query(UAEJournalLine)
        .join(UAEJournalEntry, UAEJournalLine.journal_entry_id == UAEJournalEntry.id)
        .filter(UAEJournalLine.id == journal_line_id, UAEJournalEntry.tenant_id == tenant_id,
                UAEJournalEntry.company_id == company_id, UAEJournalEntry.status == "posted",
                UAEJournalLine.account_code.like("10%"))
        .with_for_update(of=UAEJournalLine)
        .first()
    )
    if gl is None:
        raise BankMatchError("Posted bank ledger line not found for this company")
    if abs(_bl_amount(line) - (float(gl.debit or 0) - float(gl.credit or 0))) >= 0.01:
        raise BankMatchError("Amounts differ; post the difference before matching")
    if db.query(UAEBankStatementLine.id).filter(UAEBankStatementLine.matched_journal_line_id == gl.id).first():
        raise BankMatchError("Ledger line is already matched to another statement line")
    line.match_status, line.matched_journal_line_id = "matched", gl.id
    line.ai_narration = f"matched:confirmed by {actor or 'user'}"[:500]
    db.flush()
    still_open = db.query(UAEBankStatementLine.id).filter(
        UAEBankStatementLine.statement_id == stmt.id, UAEBankStatementLine.match_status != "matched").count()
    stmt.status = "partial" if still_open else "reconciled"
    db.commit()
    return {"statement_line_id": line.id, "journal_line_id": gl.id, "already_matched": False,
            "statement_status": stmt.status}


def get_reconciliation_summary(
    tenant_id: str,
    statement_id: str,
    db: Session,
) -> dict[str, Any]:
    """Return full reconciliation status for a statement."""
    stmt = db.query(UAEBankStatement).filter_by(id=statement_id, tenant_id=tenant_id).first()
    if not stmt:
        raise ValueError(f"Statement {statement_id} not found")

    lines = db.query(UAEBankStatementLine).filter_by(statement_id=statement_id).all()
    matched   = [l for l in lines if l.match_status == "matched"]
    unmatched = [l for l in lines if l.match_status != "matched"]   # suggestions are still open

    return {
        "statement_id":    stmt.id,
        "status":          stmt.status,
        "statement_date":  str(stmt.statement_date),
        "opening_balance": stmt.opening_balance,
        "closing_balance": stmt.closing_balance,
        "total_lines":     len(lines),
        "matched":         len(matched),
        "unmatched":       len(unmatched),
        "match_rate":      round(len(matched) / max(len(lines), 1) * 100, 1),
        "unmatched_lines": [
            {
                "id":          l.id,
                "txn_date":    str(l.transaction_date or ""),
                "description": l.description,
                "amount":      float(l.credit or 0) - float(l.debit or 0),
                "reference":   l.reference,
                "status":      l.match_status,
            }
            for l in unmatched
        ],
    }
