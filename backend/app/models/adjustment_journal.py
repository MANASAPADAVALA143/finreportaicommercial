"""
Phase 2 — Generic financial-statement adjustment journals and Adjusted TB.

Reporting-only overlay on top of the existing IFRS Trial Balance / GL mapping
engine (app.models.ifrs_statement). These journals are NEVER posted to an
operational GL — they exist purely to produce an Adjusted Trial Balance that
feeds statement_generator.py. Not a competing ledger: no debit/credit posting
to uae_* or india_* accounting tables happens here.
"""
from __future__ import annotations

import enum
from datetime import datetime

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from app.core.database import Base
from app.models.ifrs_statement import _enum_str


class AdjustmentCategory(str, enum.Enum):
    accrual = "accrual"
    prepayment = "prepayment"
    provision = "provision"
    depreciation = "depreciation"
    amortisation = "amortisation"
    reclassification = "reclassification"
    error_correction = "error_correction"
    tax = "tax"
    fx = "fx"
    other = "other"


class AdjustmentStatus(str, enum.Enum):
    draft = "draft"
    submitted = "submitted"
    approved = "approved"
    rejected = "rejected"
    reversed = "reversed"


class AdjustmentJournal(Base):
    __tablename__ = "adjustment_journals"
    __table_args__ = (
        UniqueConstraint("trial_balance_id", "reference", name="uq_adj_journal_tb_reference"),
        UniqueConstraint("trial_balance_id", "idempotency_key", name="uq_adj_journal_tb_idempotency"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    tenant_id = Column(String(64), nullable=False, index=True)  # workspace
    company_id = Column(String(128), nullable=True, index=True)
    trial_balance_id = Column(Integer, ForeignKey("trial_balances.id"), nullable=False, index=True)

    reference = Column(String(64), nullable=False)
    idempotency_key = Column(String(128), nullable=True)
    category = Column(_enum_str(AdjustmentCategory), nullable=False)
    description = Column(String(512), nullable=False)
    rationale = Column(Text, nullable=True)
    supporting_evidence = Column(Text, nullable=True)
    currency = Column(String(8), nullable=False, default="USD")

    status = Column(_enum_str(AdjustmentStatus), nullable=False, default=AdjustmentStatus.draft)

    prepared_by = Column(String(200), nullable=False)
    submitted_by = Column(String(200), nullable=True)
    submitted_at = Column(DateTime, nullable=True)
    reviewed_by = Column(String(200), nullable=True)
    reviewed_at = Column(DateTime, nullable=True)
    approved_by = Column(String(200), nullable=True)
    approved_at = Column(DateTime, nullable=True)
    rejected_by = Column(String(200), nullable=True)
    rejected_at = Column(DateTime, nullable=True)
    rejection_reason = Column(Text, nullable=True)
    reversed_by = Column(String(200), nullable=True)
    reversed_at = Column(DateTime, nullable=True)
    # Deliberately NOT a status transition: a reversed journal stays
    # status="approved" (its lines still count — real double-entry reversal
    # posts an offsetting entry, it does not retroactively erase the first
    # one). `is_reversed` only records that a reversal exists, for audit
    # display and to block reversing the same journal twice. The reversing
    # journal itself (status="approved", reversal_of_id=<this id>) is what
    # actually nets the effect to zero in the Adjusted TB.
    is_reversed = Column(Boolean, nullable=False, default=False)

    # Self-reference: when this journal is itself the reversing entry for an
    # earlier approved journal.
    reversal_of_id = Column(Integer, ForeignKey("adjustment_journals.id"), nullable=True)

    posted_to_operational_gl = Column(Boolean, nullable=False, default=False)

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    trial_balance = relationship("TrialBalance")
    lines = relationship(
        "AdjustmentJournalLine",
        back_populates="journal",
        cascade="all, delete-orphan",
        order_by="AdjustmentJournalLine.line_order",
    )
    reversal_of = relationship("AdjustmentJournal", remote_side=[id])


class AdjustmentJournalLine(Base):
    __tablename__ = "adjustment_journal_lines"

    id = Column(Integer, primary_key=True, autoincrement=True)
    journal_id = Column(Integer, ForeignKey("adjustment_journals.id"), nullable=False, index=True)
    line_order = Column(Integer, nullable=False, default=0)

    gl_code = Column(String(64), nullable=False)
    gl_description = Column(String(512), nullable=True)

    # Financial statement mapping for this line. Required only when gl_code
    # has no existing confirmed GLMapping for the trial balance (a brand-new
    # reporting account, e.g. "Accruals and other payables"); when gl_code
    # already has a confirmed mapping, these are informational and the
    # existing mapping's values are what actually get used, to prevent an
    # adjustment silently reclassifying an account.
    ifrs_statement = Column(String(32), nullable=True)
    ifrs_line_item = Column(String(512), nullable=True)
    ifrs_section = Column(String(512), nullable=True)

    debit_amount = Column(Numeric(18, 2), nullable=False, default=0)
    credit_amount = Column(Numeric(18, 2), nullable=False, default=0)

    journal = relationship("AdjustmentJournal", back_populates="lines")


class AdjustmentReconciliationStatus(str, enum.Enum):
    """Phase 3 — revised Trial Balance workflow. An explicit human decision
    about whether an adjustment journal approved against the PRIOR trial
    balance has already been incorporated into the REVISED one, or still
    needs to be reapplied. Never inferred automatically from matching
    amounts: a coincidental amount match is not evidence of incorporation,
    so the revised TB's automatic statement generation is gated on every
    one of these being explicitly decided."""

    pending = "pending"
    already_incorporated = "already_incorporated"
    still_required = "still_required"
    needs_review = "needs_review"


class AdjustmentReconciliationDecision(Base):
    """One explicit decision per (revised trial balance, source adjustment
    journal from the prior trial balance it revises). Created as `pending`
    the first time the revision's reconciliation checklist is read; updated
    only by an explicit user action via the reconciliation API -- never by
    the system inferring incorporation from amounts."""

    __tablename__ = "adjustment_reconciliation_decisions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    tenant_id = Column(String(64), nullable=False, index=True)
    revised_trial_balance_id = Column(Integer, nullable=False, index=True)
    source_adjustment_journal_id = Column(
        Integer, ForeignKey("adjustment_journals.id"), nullable=False, index=True
    )
    status = Column(
        _enum_str(AdjustmentReconciliationStatus),
        nullable=False,
        default=AdjustmentReconciliationStatus.pending,
    )
    decided_by = Column(String(200), nullable=True)
    decided_at = Column(DateTime, nullable=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "revised_trial_balance_id", "source_adjustment_journal_id",
            name="uq_adj_reconciliation_tb_journal",
        ),
    )

    source_journal = relationship("AdjustmentJournal")
