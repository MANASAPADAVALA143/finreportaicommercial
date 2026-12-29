"""
Phase 2 — Adjustment journal workflow, accounting controls and Adjusted TB.

Design notes
------------
Adjustments are never written back into `trial_balance_lines`. The Adjusted
Trial Balance (and, by extension, every downstream financial statement) is
computed fresh each time from: original TB lines + confirmed GL mappings +
the lines of journals currently in status "approved" (not "reversed"). This
means there is no persisted, mutable "adjusted" copy of the TB that could
silently double-apply an adjustment — recomputation is idempotent by
construction. It also means the IFRS 16/15/9 module-adjustment mechanism
(which *does* write synthetic TrialBalanceLine rows, deleting and re-adding
them each run — see ifrs_module_bridge.inject_ifrs_module_adjustments) is
completely independent of this overlay: the two are summed, not merged.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from app.models.adjustment_journal import (
    AdjustmentJournal,
    AdjustmentJournalLine,
    AdjustmentStatus,
)
from app.models.ifrs_statement import GLMapping, TrialBalance, TrialBalanceLine
from app.services.ifrs_module_bridge import ADJ_PREFIXES as _RESERVED_MODULE_PREFIXES
from app.services.statement_generator import STATEMENT_STRUCTURE, _to_decimal

logger = logging.getLogger(__name__)

_BALANCE_TOLERANCE = Decimal("0.01")


class AdjustmentValidationError(ValueError):
    """A journal fails an accounting control (unbalanced, bad mapping, etc.)."""


class AdjustmentSeparationOfDutiesError(ValueError):
    """The same person both prepared/submitted and approved a journal."""


class AdjustmentStateError(ValueError):
    """An action was attempted from a status that does not allow it."""


def _valid_line_item_names() -> set[str]:
    names: set[str] = set()
    for stmt_type, sections in STATEMENT_STRUCTURE.items():
        for section, lines in sections.items():
            if not isinstance(lines, list):
                continue
            for line_def in lines:
                is_total = len(line_def) > 2 and bool(line_def[2])
                if not is_total:
                    names.add(line_def[0])
    return names


_VALID_LINE_ITEMS = _valid_line_item_names()


@dataclass
class JournalLineInput:
    gl_code: str
    debit_amount: Decimal | float | int = 0
    credit_amount: Decimal | float | int = 0
    gl_description: str | None = None
    ifrs_statement: str | None = None
    ifrs_line_item: str | None = None
    ifrs_section: str | None = None


def _existing_mapping_by_code(trial_balance_id: int, db: Session) -> dict[str, GLMapping]:
    rows = (
        db.query(GLMapping)
        .filter(GLMapping.trial_balance_id == trial_balance_id, GLMapping.is_confirmed.is_(True))
        .all()
    )
    out: dict[str, GLMapping] = {}
    for m in rows:
        out[(m.gl_code or "").strip()] = m
    return out


def validate_lines(
    trial_balance_id: int, line_inputs: list[JournalLineInput], db: Session
) -> None:
    if not line_inputs:
        raise AdjustmentValidationError("Journal must have at least one line")

    total_debit = Decimal("0.00")
    total_credit = Decimal("0.00")
    mapped = _existing_mapping_by_code(trial_balance_id, db)

    for li in line_inputs:
        code = (li.gl_code or "").strip()
        if not code:
            raise AdjustmentValidationError("Every line requires a non-empty account code")
        if code.startswith(_RESERVED_MODULE_PREFIXES):
            raise AdjustmentValidationError(
                f"Line {code}: this account code is reserved for the automatic IFRS 16/15/9 "
                "module adjustments (see ifrs_module_bridge.ADJ_PREFIXES) and cannot be used "
                "in a generic adjustment journal — the module already manages it, and doing so "
                "would risk double-counting the same accounting effect"
            )
        debit = _to_decimal(li.debit_amount or 0)
        credit = _to_decimal(li.credit_amount or 0)
        if debit < 0 or credit < 0:
            raise AdjustmentValidationError(f"Line {li.gl_code}: amounts must be non-negative")
        if debit > 0 and credit > 0:
            raise AdjustmentValidationError(
                f"Line {li.gl_code}: a single line cannot carry both a debit and a credit"
            )
        if debit == 0 and credit == 0:
            raise AdjustmentValidationError(f"Line {li.gl_code}: must have a non-zero debit or credit")
        total_debit += debit
        total_credit += credit

        existing = mapped.get((li.gl_code or "").strip())
        if existing is None:
            # Brand-new reporting account: must carry an explicit, recognised mapping.
            if not li.ifrs_statement or not li.ifrs_line_item or not li.ifrs_section:
                raise AdjustmentValidationError(
                    f"Line {li.gl_code}: account has no existing GL mapping for this trial "
                    "balance, so ifrs_statement/ifrs_line_item/ifrs_section are required"
                )
            if li.ifrs_line_item not in _VALID_LINE_ITEMS:
                raise AdjustmentValidationError(
                    f"Line {li.gl_code}: {li.ifrs_line_item!r} is not a recognised financial "
                    "statement line item"
                )
        # else: existing mapping wins at generation time regardless of what the
        # line supplied — see module docstring (no silent reclassification).

    if abs(total_debit - total_credit) > _BALANCE_TOLERANCE:
        raise AdjustmentValidationError(
            f"Journal is not balanced: total debit {total_debit} != total credit {total_credit}"
        )


def create_draft_journal(
    *,
    tenant_id: str,
    trial_balance_id: int,
    reference: str,
    category: str,
    description: str,
    prepared_by: str,
    lines: list[JournalLineInput],
    company_id: str | None = None,
    rationale: str | None = None,
    supporting_evidence: str | None = None,
    currency: str = "USD",
    idempotency_key: str | None = None,
    db: Session,
) -> AdjustmentJournal:
    validate_lines(trial_balance_id, lines, db)

    journal = AdjustmentJournal(
        tenant_id=tenant_id,
        company_id=company_id,
        trial_balance_id=trial_balance_id,
        reference=reference,
        idempotency_key=idempotency_key,
        category=category,
        description=description,
        rationale=rationale,
        supporting_evidence=supporting_evidence,
        currency=currency,
        status=AdjustmentStatus.draft,
        prepared_by=prepared_by,
    )
    db.add(journal)
    db.flush()

    for i, li in enumerate(lines):
        db.add(
            AdjustmentJournalLine(
                journal_id=journal.id,
                line_order=i,
                gl_code=li.gl_code.strip(),
                gl_description=li.gl_description,
                ifrs_statement=li.ifrs_statement,
                ifrs_line_item=li.ifrs_line_item,
                ifrs_section=li.ifrs_section,
                debit_amount=_to_decimal(li.debit_amount or 0),
                credit_amount=_to_decimal(li.credit_amount or 0),
            )
        )
    db.commit()
    db.refresh(journal)
    return journal


def _require_status(journal: AdjustmentJournal, *allowed: AdjustmentStatus) -> None:
    if journal.status not in allowed:
        raise AdjustmentStateError(
            f"Journal {journal.id} is {journal.status.value if hasattr(journal.status, 'value') else journal.status}; "
            f"expected one of {[a.value for a in allowed]}"
        )


def submit_journal(journal_id: int, submitted_by: str, db: Session) -> AdjustmentJournal:
    journal = db.query(AdjustmentJournal).filter(AdjustmentJournal.id == journal_id).first()
    if not journal:
        raise ValueError(f"Journal {journal_id} not found")
    _require_status(journal, AdjustmentStatus.draft)
    journal.status = AdjustmentStatus.submitted
    journal.submitted_by = submitted_by
    journal.submitted_at = datetime.utcnow()
    db.add(journal)
    db.commit()
    db.refresh(journal)
    return journal


def approve_journal(journal_id: int, approved_by: str, db: Session) -> AdjustmentJournal:
    """Approve a submitted journal. Enforces separation of duties: the
    approver cannot be the same person who prepared or submitted it."""
    journal = db.query(AdjustmentJournal).filter(AdjustmentJournal.id == journal_id).first()
    if not journal:
        raise ValueError(f"Journal {journal_id} not found")
    _require_status(journal, AdjustmentStatus.submitted)

    approver = (approved_by or "").strip().lower()
    preparer = (journal.prepared_by or "").strip().lower()
    submitter = (journal.submitted_by or "").strip().lower()
    if approver and (approver == preparer or (submitter and approver == submitter)):
        raise AdjustmentSeparationOfDutiesError(
            f"{approved_by!r} prepared/submitted journal {journal_id} and cannot also approve it"
        )

    journal.status = AdjustmentStatus.approved
    journal.approved_by = approved_by
    journal.approved_at = datetime.utcnow()
    db.add(journal)
    db.commit()
    db.refresh(journal)
    _trigger_recalculation(journal.trial_balance_id, db, f"Adjustment journal {journal.reference} approved")
    return journal


def reject_journal(journal_id: int, rejected_by: str, reason: str, db: Session) -> AdjustmentJournal:
    journal = db.query(AdjustmentJournal).filter(AdjustmentJournal.id == journal_id).first()
    if not journal:
        raise ValueError(f"Journal {journal_id} not found")
    _require_status(journal, AdjustmentStatus.submitted)
    journal.status = AdjustmentStatus.rejected
    journal.rejected_by = rejected_by
    journal.rejected_at = datetime.utcnow()
    journal.rejection_reason = reason
    db.add(journal)
    db.commit()
    db.refresh(journal)
    return journal


def reverse_journal(
    journal_id: int, reversed_by: str, reference: str, db: Session
) -> AdjustmentJournal:
    """Create a new, immediately-approved reversal journal with every line's
    debit/credit flipped. The original keeps status="approved" (its lines
    still count) and only gets is_reversed=True for audit display and to
    block a double reversal — the offsetting reversal journal is what nets
    the combined effect to zero. Nothing is deleted; both rows are retained."""
    original = db.query(AdjustmentJournal).filter(AdjustmentJournal.id == journal_id).first()
    if not original:
        raise ValueError(f"Journal {journal_id} not found")
    _require_status(original, AdjustmentStatus.approved)
    if original.is_reversed:
        raise AdjustmentStateError(f"Journal {journal_id} has already been reversed")

    reversal = AdjustmentJournal(
        tenant_id=original.tenant_id,
        company_id=original.company_id,
        trial_balance_id=original.trial_balance_id,
        reference=reference,
        category=original.category,
        description=f"Reversal of {original.reference}: {original.description}",
        rationale=f"Automatic reversal of journal {original.id} ({original.reference})",
        currency=original.currency,
        status=AdjustmentStatus.approved,
        prepared_by=reversed_by,
        submitted_by=reversed_by,
        submitted_at=datetime.utcnow(),
        approved_by=reversed_by,
        approved_at=datetime.utcnow(),
        reversal_of_id=original.id,
    )
    db.add(reversal)
    db.flush()

    for line in original.lines:
        db.add(
            AdjustmentJournalLine(
                journal_id=reversal.id,
                line_order=line.line_order,
                gl_code=line.gl_code,
                gl_description=line.gl_description,
                ifrs_statement=line.ifrs_statement,
                ifrs_line_item=line.ifrs_line_item,
                ifrs_section=line.ifrs_section,
                debit_amount=line.credit_amount,  # flipped
                credit_amount=line.debit_amount,  # flipped
            )
        )

    original.is_reversed = True
    original.reversed_by = reversed_by
    original.reversed_at = datetime.utcnow()
    db.add(original)
    db.commit()
    db.refresh(reversal)
    _trigger_recalculation(original.trial_balance_id, db, f"Adjustment journal {original.reference} reversed")
    return reversal


def _trigger_recalculation(trial_balance_id: int, db: Session, reason: str) -> None:
    """Phase 3 — fire-and-forget automatic draft recalculation after an
    approval/reversal event. Never raises: a recalculation failure must not
    fail the approve/reverse action itself (that action already committed
    successfully); it is surfaced instead via recalculation_status()'s
    "stale" flag, which stays true until a later successful recalculation."""
    try:
        from app.services.statement_generator import recalculate_if_stale

        recalculate_if_stale(trial_balance_id, db, reason)
    except Exception:
        logger.exception(
            "Phase 3 auto-recalculation trigger failed for trial_balance_id=%s (%s)",
            trial_balance_id, reason,
        )


def get_approved_adjustment_lines(
    trial_balance_id: int, db: Session
) -> list[AdjustmentJournalLine]:
    """Lines of every currently-approved (and not reversed) journal for this
    trial balance. A reversal journal is itself "approved" and is included —
    that is how it nets the reversed original back to zero."""
    journals = (
        db.query(AdjustmentJournal)
        .filter(
            AdjustmentJournal.trial_balance_id == trial_balance_id,
            AdjustmentJournal.status == AdjustmentStatus.approved,
        )
        .all()
    )
    lines: list[AdjustmentJournalLine] = []
    for j in journals:
        lines.extend(j.lines)
    return lines


@dataclass
class _SyntheticMapping:
    """Minimal stand-in for a GLMapping row, for an adjustment-only account
    that has no TrialBalanceLine/GLMapping of its own."""

    gl_code: str
    ifrs_line_item: str
    ifrs_statement: Any
    trial_balance_line_id: int | None = None


def build_adjustment_overlay(
    trial_balance_id: int, db: Session
) -> tuple[dict[str, float], list[_SyntheticMapping]]:
    """Returns (amount_deltas_by_gl_code, synthetic_mappings_for_new_accounts).

    amount_deltas_by_gl_code uses the same sign convention as
    TrialBalanceLine.net_amount (debit positive, credit negative), so callers
    can simply add the delta onto the existing amounts_by_code dict.
    """
    mapped = _existing_mapping_by_code(trial_balance_id, db)
    lines = get_approved_adjustment_lines(trial_balance_id, db)

    deltas: dict[str, Decimal] = {}
    synthetic: dict[str, _SyntheticMapping] = {}
    for line in lines:
        code = (line.gl_code or "").strip()
        net = _to_decimal(line.debit_amount or 0) - _to_decimal(line.credit_amount or 0)
        deltas[code] = deltas.get(code, Decimal("0.00")) + net
        if code not in mapped and code not in synthetic:
            from app.models.ifrs_statement import IFRSStatementKind

            stmt_kind = line.ifrs_statement
            try:
                stmt_kind = IFRSStatementKind(line.ifrs_statement)
            except Exception:
                pass
            synthetic[code] = _SyntheticMapping(
                gl_code=code,
                ifrs_line_item=line.ifrs_line_item or "",
                ifrs_statement=stmt_kind,
            )

    return {k: float(v) for k, v in deltas.items()}, list(synthetic.values())


# Financial-position line items the existing Cash Flow Statement generator
# (generate_cash_flow_statement in statement_generator.py) actually reads via
# its `_amt(cur, "...")` lookups — i.e. the only balance-sheet movements its
# indirect-method working-capital section currently knows how to turn into a
# cash effect. Deliberately a literal list, not derived by introspection:
# keep it in sync by hand if that function's lookups change.
_CF_RECOGNIZED_FINANCIAL_POSITION_LINE_ITEMS = {
    "Trade and other receivables (gross)",
    "Trade receivables",
    "Inventories",
    "Trade and other payables",
    "Trade payables",
    "Contract assets",
    "Contract liabilities",
    "Income tax payable",
    "Cash and cash equivalents",
    "Property plant and equipment (gross)",
    "Property plant and equipment",
    "Other intangible assets",
    "Intangible assets",
    "Borrowings — current",
    "Borrowings — non-current",
    # Not tracked via working-capital movement, but their cash effect IS
    # already handled correctly — the CF generator adds back the matching
    # P&L depreciation/amortisation expense line directly (_adj_amount /
    # _amt(cur, "Depreciation — PPE"/"Amortisation of intangibles") — see
    # statement_generator.generate_cash_flow_statement), so the contra-asset
    # movement itself is irrelevant to flag.
    "Accumulated depreciation — PPE",
    "Accumulated depreciation — ROU",
    "Accumulated amortisation — intangibles",
}


def cash_flow_limitations(trial_balance_id: int, db: Session) -> list[str]:
    """Honest gap-flagging, per the explicit instruction not to fabricate
    cash movements: for every approved adjustment that touches a balance-
    sheet line item the Cash Flow Statement generator does NOT track as a
    working-capital movement, say so — don't silently let it affect the
    Balance Sheet while being invisible to Cash Flow (which would make
    reported cash flow not reconcile)."""
    lines = get_approved_adjustment_lines(trial_balance_id, db)
    warnings: list[str] = []
    seen: set[str] = set()
    for line in lines:
        if line.ifrs_statement != "financial_position":
            continue
        item = (line.ifrs_line_item or "").strip()
        if not item or item in seen:
            continue
        if item not in _CF_RECOGNIZED_FINANCIAL_POSITION_LINE_ITEMS:
            seen.add(item)
            warnings.append(
                f"Adjustment affects '{item}', which the Cash Flow Statement does not "
                "track as a working-capital movement — its cash effect is not reflected "
                "there; treat the Cash Flow Statement as potentially incomplete for this "
                "period rather than assuming it reconciles."
            )
    return warnings


def compute_adjusted_trial_balance(trial_balance_id: int, db: Session) -> dict[str, Any]:
    """Account-code-level Adjusted TB: original vs. approved-adjustment vs.
    adjusted, split back into debit/credit presentation."""
    tb = db.query(TrialBalance).filter(TrialBalance.id == trial_balance_id).first()
    if not tb:
        raise ValueError("Trial balance not found")

    tb_lines = (
        db.query(TrialBalanceLine).filter(TrialBalanceLine.trial_balance_id == trial_balance_id).all()
    )
    mapped = _existing_mapping_by_code(trial_balance_id, db)
    deltas, synthetic = build_adjustment_overlay(trial_balance_id, db)

    rows: dict[str, dict[str, Any]] = {}
    for ln in tb_lines:
        code = (ln.gl_code or "").strip()
        net = _to_decimal(ln.net_amount or 0)
        m = mapped.get(code)
        rows[code] = {
            "account_code": code,
            "account_description": ln.gl_description,
            "ifrs_line_item": m.ifrs_line_item if m else None,
            "original_debit": float(net) if net > 0 else 0.0,
            "original_credit": float(-net) if net < 0 else 0.0,
            "adjustment_debit": 0.0,
            "adjustment_credit": 0.0,
        }

    synthetic_by_code = {s.gl_code: s for s in synthetic}
    for code, delta in deltas.items():
        row = rows.get(code)
        if row is None:
            syn = synthetic_by_code.get(code)
            row = {
                "account_code": code,
                "account_description": None,
                "ifrs_line_item": syn.ifrs_line_item if syn else None,
                "original_debit": 0.0,
                "original_credit": 0.0,
                "adjustment_debit": 0.0,
                "adjustment_credit": 0.0,
            }
            rows[code] = row
        if delta > 0:
            row["adjustment_debit"] = float(delta)
        elif delta < 0:
            row["adjustment_credit"] = float(-delta)

    for row in rows.values():
        orig_net = row["original_debit"] - row["original_credit"]
        adj_net = row["adjustment_debit"] - row["adjustment_credit"]
        adjusted_net = orig_net + adj_net
        row["adjusted_debit"] = round(adjusted_net, 2) if adjusted_net > 0 else 0.0
        row["adjusted_credit"] = round(-adjusted_net, 2) if adjusted_net < 0 else 0.0

    ordered = sorted(rows.values(), key=lambda r: r["account_code"])
    totals = {
        "original_debit": round(sum(r["original_debit"] for r in ordered), 2),
        "original_credit": round(sum(r["original_credit"] for r in ordered), 2),
        "adjustment_debit": round(sum(r["adjustment_debit"] for r in ordered), 2),
        "adjustment_credit": round(sum(r["adjustment_credit"] for r in ordered), 2),
        "adjusted_debit": round(sum(r["adjusted_debit"] for r in ordered), 2),
        "adjusted_credit": round(sum(r["adjusted_credit"] for r in ordered), 2),
    }
    return {"rows": ordered, "totals": totals}


def get_journal_lines_for_account(
    trial_balance_id: int, gl_code: str, db: Session
) -> list[dict[str, Any]]:
    """Drill-down: every approved journal line (across all approved journals,
    including reversals) touching a given account code, for display under an
    Adjusted TB row. Includes the parent journal's reference/category/status
    so the reader can see where each contributing figure came from."""
    lines = get_approved_adjustment_lines(trial_balance_id, db)
    code = (gl_code or "").strip()
    out: list[dict[str, Any]] = []
    for line in lines:
        if (line.gl_code or "").strip() != code:
            continue
        j = line.journal
        out.append(
            {
                "journal_id": j.id,
                "reference": j.reference,
                "category": j.category.value if hasattr(j.category, "value") else j.category,
                "description": j.description,
                "status": j.status.value if hasattr(j.status, "value") else j.status,
                "is_reversed": j.is_reversed,
                "reversal_of_id": j.reversal_of_id,
                "approved_by": j.approved_by,
                "approved_at": j.approved_at.isoformat() if j.approved_at else None,
                "debit_amount": float(line.debit_amount or 0),
                "credit_amount": float(line.credit_amount or 0),
            }
        )
    return out


def export_adjusted_trial_balance_to_excel(trial_balance_id: int, db: Session) -> bytes:
    """Single-sheet .xlsx export of the Adjusted Trial Balance."""
    import io

    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    tb = db.query(TrialBalance).filter(TrialBalance.id == trial_balance_id).first()
    if not tb:
        raise ValueError(f"Trial balance {trial_balance_id} not found")

    atb = compute_adjusted_trial_balance(trial_balance_id, db)

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Adjusted Trial Balance"

    title_font = Font(name="Calibri", bold=True, size=13, color="1F3864")
    header_font = Font(name="Calibri", bold=True, size=10, color="FFFFFF")
    header_fill = PatternFill("solid", fgColor="1F3864")
    total_font = Font(name="Calibri", bold=True, size=10)
    total_fill = PatternFill("solid", fgColor="D9D9D9")

    ws["A1"] = f"{tb.company_name} — Adjusted Trial Balance"
    ws["A1"].font = title_font
    ws["A2"] = f"Period end: {tb.period_end} · Currency: {tb.currency} · Source TB: #{tb.id}"
    ws.merge_cells("A1:I1")
    ws.merge_cells("A2:I2")

    headers = [
        "Account Code", "Account Description", "Financial Statement Mapping",
        "Original Debit", "Original Credit", "Adjustment Debit", "Adjustment Credit",
        "Adjusted Debit", "Adjusted Credit",
    ]
    header_row = 4
    for col, h in enumerate(headers, start=1):
        c = ws.cell(row=header_row, column=col, value=h)
        c.font = header_font
        c.fill = header_fill
        c.alignment = Alignment(horizontal="center")

    row = header_row + 1
    for r in atb["rows"]:
        ws.cell(row=row, column=1, value=r["account_code"])
        ws.cell(row=row, column=2, value=r["account_description"])
        ws.cell(row=row, column=3, value=r["ifrs_line_item"])
        ws.cell(row=row, column=4, value=r["original_debit"])
        ws.cell(row=row, column=5, value=r["original_credit"])
        ws.cell(row=row, column=6, value=r["adjustment_debit"])
        ws.cell(row=row, column=7, value=r["adjustment_credit"])
        ws.cell(row=row, column=8, value=r["adjusted_debit"])
        ws.cell(row=row, column=9, value=r["adjusted_credit"])
        row += 1

    totals = atb["totals"]
    ws.cell(row=row, column=1, value="TOTAL").font = total_font
    for col, key in zip(
        range(4, 10),
        ("original_debit", "original_credit", "adjustment_debit", "adjustment_credit", "adjusted_debit", "adjusted_credit"),
    ):
        c = ws.cell(row=row, column=col, value=totals[key])
        c.font = total_font
        c.fill = total_fill

    for col in range(1, 10):
        ws.column_dimensions[get_column_letter(col)].width = 22

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
