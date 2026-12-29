"""
Phase 3 — Revised Trial Balance automation.

A "revision" of a trial balance is a brand-new TrialBalance row (its own
trial_balance_id, its own lines) that points back at the one it supersedes
via `revises_trial_balance_id` -- deliberately NOT prior_trial_balance_id,
which already means something else in this codebase (a different reporting
period's comparative figures). We never edit a historical trial balance's
lines in place.

This module answers three questions about a revised upload:
  1. What changed vs. its predecessor? (diff_against_predecessor)
  2. Which of the predecessor's approved adjustment journals need an explicit
     human decision before this revision's statements can be trusted?
     (adjustment_reconciliation_checklist / set_reconciliation_decision)
  3. Is it safe to auto-generate statements for it yet, and if so, do it
     exactly once per revision? (revision_readiness / try_auto_generate_revision)

Nothing here infers an adjustment's incorporation from amounts matching --
that is the one thing the human must decide explicitly.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from app.models.adjustment_journal import (
    AdjustmentJournal,
    AdjustmentReconciliationDecision,
    AdjustmentReconciliationStatus,
    AdjustmentStatus,
)
from app.models.ifrs_statement import GLMapping, TrialBalance, TrialBalanceLine


class RevisionError(ValueError):
    pass


def _get_tb(trial_balance_id: int, tenant_id: str, db: Session) -> TrialBalance:
    tb = (
        db.query(TrialBalance)
        .filter(TrialBalance.id == trial_balance_id, TrialBalance.tenant_id == tenant_id)
        .first()
    )
    if tb is None:
        raise RevisionError(f"Trial balance {trial_balance_id} not found")
    return tb


def link_as_revision(
    revised_trial_balance_id: int, predecessor_trial_balance_id: int, tenant_id: str, db: Session
) -> dict[str, Any]:
    """Links a newly-uploaded trial balance as a revision of an earlier one
    for the SAME reporting period. Verifies company (tenant_id), reporting
    period and currency consistency up front -- a revision of a different
    period or currency is almost certainly the wrong file, not a real
    revision, so this refuses rather than silently linking it."""
    from app.services.statement_generator import ensure_revision_columns

    ensure_revision_columns(db)
    revised = _get_tb(revised_trial_balance_id, tenant_id, db)
    predecessor = _get_tb(predecessor_trial_balance_id, tenant_id, db)

    mismatches = []
    if revised.period_start != predecessor.period_start or revised.period_end != predecessor.period_end:
        mismatches.append(
            f"reporting period differs (revision: {revised.period_start}..{revised.period_end}, "
            f"predecessor: {predecessor.period_start}..{predecessor.period_end})"
        )
    if revised.currency != predecessor.currency:
        mismatches.append(f"currency differs (revision: {revised.currency}, predecessor: {predecessor.currency})")
    if mismatches:
        raise RevisionError(
            "Cannot link as a revision of trial balance "
            f"{predecessor_trial_balance_id}: " + "; ".join(mismatches)
        )

    revised.revises_trial_balance_id = predecessor.id
    db.add(revised)
    db.commit()
    return {"revised_trial_balance_id": revised.id, "revises_trial_balance_id": predecessor.id}


def diff_against_predecessor(revised_trial_balance_id: int, tenant_id: str, db: Session) -> dict[str, Any]:
    """Compares a revision's GL accounts against its predecessor's: which
    accounts are new, which were removed, and which kept the same gl_code but
    changed amount. Also carries forward the predecessor's confirmed GL
    mapping onto any matching gl_code in the revision that isn't already
    mapped -- classification (which IFRS line an account belongs to) doesn't
    change just because its balance did, so this is a safe, deterministic
    copy, not an inference. New accounts are left unmapped and reported as
    exceptions needing review."""
    revised = _get_tb(revised_trial_balance_id, tenant_id, db)
    if not revised.revises_trial_balance_id:
        raise RevisionError(f"Trial balance {revised_trial_balance_id} is not linked as a revision of another")
    predecessor_id = revised.revises_trial_balance_id

    predecessor_lines = {
        ln.gl_code: ln
        for ln in db.query(TrialBalanceLine).filter(TrialBalanceLine.trial_balance_id == predecessor_id)
    }
    predecessor_mappings = {
        m.gl_code: m
        for m in db.query(GLMapping).filter(
            GLMapping.trial_balance_id == predecessor_id, GLMapping.is_confirmed.is_(True)
        )
    }
    revised_lines = {
        ln.gl_code: ln
        for ln in db.query(TrialBalanceLine).filter(TrialBalanceLine.trial_balance_id == revised_trial_balance_id)
    }
    revised_mapped_codes = {
        m.gl_code
        for m in db.query(GLMapping).filter(GLMapping.trial_balance_id == revised_trial_balance_id)
    }

    new_accounts = sorted(set(revised_lines) - set(predecessor_lines))
    removed_accounts = sorted(set(predecessor_lines) - set(revised_lines))
    changed_accounts = []
    carried_forward = []
    now = datetime.utcnow()
    for gl_code in sorted(set(revised_lines) & set(predecessor_lines)):
        rev_line = revised_lines[gl_code]
        pred_line = predecessor_lines[gl_code]
        if rev_line.net_amount != pred_line.net_amount:
            changed_accounts.append(
                {
                    "gl_code": gl_code,
                    "gl_description": rev_line.gl_description,
                    "predecessor_net_amount": pred_line.net_amount,
                    "revised_net_amount": rev_line.net_amount,
                }
            )
        pred_mapping = predecessor_mappings.get(gl_code)
        if pred_mapping is not None and gl_code not in revised_mapped_codes:
            db.add(
                GLMapping(
                    tenant_id=tenant_id,
                    company_id=pred_mapping.company_id,
                    trial_balance_id=revised_trial_balance_id,
                    trial_balance_line_id=rev_line.id,
                    gl_code=gl_code,
                    gl_description=rev_line.gl_description,
                    ifrs_statement=pred_mapping.ifrs_statement,
                    ifrs_line_item=pred_mapping.ifrs_line_item,
                    ifrs_section=pred_mapping.ifrs_section,
                    ifrs_sub_section=pred_mapping.ifrs_sub_section,
                    mapping_source="carried_forward",
                    ai_confidence_score=1.0,
                    is_confirmed=True,
                    confirmed_by="carried_forward_from_prior_revision",
                    confirmed_at=now,
                    validator_checked=True,
                    validator_passed=True,
                    locked=True,
                )
            )
            carried_forward.append(gl_code)
    db.commit()

    return {
        "revised_trial_balance_id": revised_trial_balance_id,
        "revises_trial_balance_id": predecessor_id,
        "new_accounts": new_accounts,
        "removed_accounts": removed_accounts,
        "changed_accounts": changed_accounts,
        "mappings_carried_forward": carried_forward,
        "accounts_needing_mapping_review": new_accounts,
    }


def adjustment_reconciliation_checklist(
    revised_trial_balance_id: int, tenant_id: str, db: Session
) -> list[dict[str, Any]]:
    """Every approved (and not reversed) adjustment journal against the
    predecessor trial balance, with its reconciliation decision -- created as
    `pending` the first time this is read. Never auto-resolved."""
    revised = _get_tb(revised_trial_balance_id, tenant_id, db)
    if not revised.revises_trial_balance_id:
        return []
    predecessor_id = revised.revises_trial_balance_id

    journals = (
        db.query(AdjustmentJournal)
        .filter(
            AdjustmentJournal.trial_balance_id == predecessor_id,
            AdjustmentJournal.status == AdjustmentStatus.approved,
            AdjustmentJournal.is_reversed.is_(False),
        )
        .all()
    )
    out = []
    for j in journals:
        decision = (
            db.query(AdjustmentReconciliationDecision)
            .filter(
                AdjustmentReconciliationDecision.revised_trial_balance_id == revised_trial_balance_id,
                AdjustmentReconciliationDecision.source_adjustment_journal_id == j.id,
            )
            .first()
        )
        if decision is None:
            decision = AdjustmentReconciliationDecision(
                tenant_id=tenant_id,
                revised_trial_balance_id=revised_trial_balance_id,
                source_adjustment_journal_id=j.id,
                status=AdjustmentReconciliationStatus.pending,
            )
            db.add(decision)
            db.commit()
            db.refresh(decision)
        out.append(
            {
                "source_adjustment_journal_id": j.id,
                "reference": j.reference,
                "category": j.category.value if hasattr(j.category, "value") else j.category,
                "description": j.description,
                "decision_id": decision.id,
                "status": decision.status.value if hasattr(decision.status, "value") else decision.status,
                "decided_by": decision.decided_by,
                "decided_at": decision.decided_at.isoformat() if decision.decided_at else None,
                "notes": decision.notes,
            }
        )
    return out


def set_reconciliation_decision(
    revised_trial_balance_id: int,
    source_adjustment_journal_id: int,
    status: str,
    decided_by: str,
    notes: str | None,
    tenant_id: str,
    db: Session,
) -> dict[str, Any]:
    try:
        status_enum = AdjustmentReconciliationStatus(status)
    except ValueError:
        raise RevisionError(f"Invalid reconciliation status {status!r}") from None
    if status_enum == AdjustmentReconciliationStatus.pending:
        raise RevisionError("Cannot set a reconciliation decision back to 'pending' -- make an explicit choice")

    decision = (
        db.query(AdjustmentReconciliationDecision)
        .filter(
            AdjustmentReconciliationDecision.revised_trial_balance_id == revised_trial_balance_id,
            AdjustmentReconciliationDecision.source_adjustment_journal_id == source_adjustment_journal_id,
        )
        .first()
    )
    if decision is None:
        decision = AdjustmentReconciliationDecision(
            tenant_id=tenant_id,
            revised_trial_balance_id=revised_trial_balance_id,
            source_adjustment_journal_id=source_adjustment_journal_id,
        )
    decision.status = status_enum
    decision.decided_by = decided_by
    decision.decided_at = datetime.utcnow()
    decision.notes = notes
    db.add(decision)
    db.commit()
    db.refresh(decision)

    _try_auto_generate_after_change(revised_trial_balance_id, db, f"Adjustment reconciliation decision: {status}")
    return {
        "decision_id": decision.id,
        "status": decision.status.value,
        "decided_by": decision.decided_by,
        "decided_at": decision.decided_at.isoformat(),
    }


def revision_readiness(revised_trial_balance_id: int, tenant_id: str, db: Session) -> dict[str, Any]:
    """Whether a revision is safe to auto-generate statements for: every GL
    account has a confirmed mapping, and every one of the predecessor's
    approved adjustments has an explicit (non-pending) reconciliation
    decision. Reports the exact outstanding items rather than a bare
    true/false, so the UI can show precisely what is blocking generation."""
    revised = _get_tb(revised_trial_balance_id, tenant_id, db)
    blocking: list[str] = []

    if not revised.revises_trial_balance_id:
        return {"ready": True, "blocking_reasons": [], "is_revision": False}

    unmapped = (
        db.query(TrialBalanceLine)
        .outerjoin(GLMapping, GLMapping.trial_balance_line_id == TrialBalanceLine.id)
        .filter(TrialBalanceLine.trial_balance_id == revised_trial_balance_id)
        .filter((GLMapping.id.is_(None)) | (GLMapping.is_confirmed.is_(False)))
        .all()
    )
    if unmapped:
        blocking.append(
            f"{len(unmapped)} account(s) need a confirmed GL mapping: "
            + ", ".join(sorted({ln.gl_code for ln in unmapped})[:10])
        )

    checklist = adjustment_reconciliation_checklist(revised_trial_balance_id, tenant_id, db)
    pending = [c for c in checklist if c["status"] == "pending"]
    if pending:
        blocking.append(
            f"{len(pending)} adjustment(s) from the predecessor trial balance need a reconciliation "
            "decision (already incorporated / still required / needs review): "
            + ", ".join(c["reference"] for c in pending[:10])
        )

    return {"ready": not blocking, "blocking_reasons": blocking, "is_revision": True}


def _try_auto_generate_after_change(revised_trial_balance_id: int, db: Session, reason: str) -> None:
    """Internal: called after any event that might have made a revision
    ready (mapping confirmed, reconciliation decision made). Never raises."""
    try:
        tb = db.query(TrialBalance).filter(TrialBalance.id == revised_trial_balance_id).first()
        if tb is None:
            return
        try_auto_generate_revision(revised_trial_balance_id, tb.tenant_id, db, reason)
    except Exception:
        import logging

        logging.getLogger(__name__).exception(
            "Phase 3 revision auto-generate check failed for trial_balance_id=%s", revised_trial_balance_id
        )


def try_auto_generate_revision(
    revised_trial_balance_id: int, tenant_id: str, db: Session, reason: str = "Revised trial balance validated"
) -> dict[str, Any] | None:
    """Idempotent initial auto-generation for a revision: fires at most once
    per revision (tracked via revision_auto_generated_at), only once
    revision_readiness() says there is nothing outstanding, and only if
    statements don't already exist for this trial balance (if they do, any
    further change goes through the ordinary recalculate_if_stale path, same
    as for a non-revision trial balance). Returns None if it did not run."""
    from app.models.ifrs_statement import GeneratedStatement
    from app.services.statement_generator import _with_recalculation_tracking, ensure_revision_columns, generate_all_statements

    ensure_revision_columns(db)
    revised = _get_tb(revised_trial_balance_id, tenant_id, db)
    if not revised.revises_trial_balance_id:
        return None
    if revised.revision_auto_generated_at is not None:
        return None
    if db.query(GeneratedStatement).filter(GeneratedStatement.trial_balance_id == revised_trial_balance_id).count() > 0:
        return None

    readiness = revision_readiness(revised_trial_balance_id, tenant_id, db)
    if not readiness["ready"]:
        return None

    def _do() -> dict[str, Any]:
        result = generate_all_statements(
            revised_trial_balance_id, db, apply_ifrs16=False, apply_ifrs15=False, apply_ifrs9=False
        )
        result["recalculation_reason"] = reason
        return result

    result = _with_recalculation_tracking(revised_trial_balance_id, db, reason, _do)
    if result is not None and not result.get("recalculation_failed"):
        revised = _get_tb(revised_trial_balance_id, tenant_id, db)
        revised.revision_auto_generated_at = datetime.utcnow()
        db.add(revised)
        db.commit()
    return result
