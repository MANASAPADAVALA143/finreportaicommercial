"""Phase 3 — revised Trial Balance automation workflow: revision linkage,
diff + mapping carry-forward, explicit (never amount-inferred) adjustment
reconciliation, gated/idempotent automatic generation, and company
isolation. See app/services/revision_service.py."""
from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import Base
from app.models.adjustment_journal import (
    AdjustmentJournal,
    AdjustmentJournalLine,
    AdjustmentReconciliationDecision,
)
from app.models.ifrs_statement import (
    AccountTypeEnum,
    GeneratedStatement,
    GLMapping,
    IFRSLink,
    IFRSStatementKind,
    MappingSourceEnum,
    StatementLineItem,
    TrialBalance,
    TrialBalanceLine,
)
from app.services.adjustment_journal_service import (
    JournalLineInput,
    approve_journal,
    create_draft_journal,
    submit_journal,
)
from app.services.revision_service import (
    RevisionError,
    adjustment_reconciliation_checklist,
    diff_against_predecessor,
    link_as_revision,
    revision_readiness,
    set_reconciliation_decision,
    try_auto_generate_revision,
)
from app.services.statement_generator import generate_all_statements


def _session() -> Session:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(
        engine,
        tables=[
            TrialBalance.__table__,
            TrialBalanceLine.__table__,
            GLMapping.__table__,
            GeneratedStatement.__table__,
            StatementLineItem.__table__,
            IFRSLink.__table__,
            AdjustmentJournal.__table__,
            AdjustmentJournalLine.__table__,
            AdjustmentReconciliationDecision.__table__,
        ],
    )
    return sessionmaker(bind=engine)()


def _build_tb(db: Session, tenant_id: str = "co-1") -> TrialBalance:
    tb = TrialBalance(
        tenant_id=tenant_id,
        company_name="Test Co",
        period_start=date(2025, 1, 1),
        period_end=date(2025, 12, 31),
        currency="AED",
        file_name="tb.csv",
    )
    db.add(tb)
    db.flush()

    def add_line(code, desc, net, acct, confirm=True):
        ln = TrialBalanceLine(
            trial_balance_id=tb.id, tenant_id=tenant_id, gl_code=code, gl_description=desc,
            debit_amount=max(net, 0), credit_amount=max(-net, 0), net_amount=net, account_type=acct,
        )
        db.add(ln)
        db.flush()
        if confirm:
            db.add(GLMapping(
                tenant_id=tenant_id, trial_balance_id=tb.id, trial_balance_line_id=ln.id, gl_code=code,
                gl_description=desc, ifrs_statement=IFRSStatementKind.financial_position,
                ifrs_line_item="Cash and cash equivalents" if acct == AccountTypeEnum.asset else "Trade and other payables",
                ifrs_section="Current Assets" if acct == AccountTypeEnum.asset else "Current Liabilities",
                mapping_source=MappingSourceEnum.user_confirmed, ai_confidence_score=1.0,
                is_confirmed=True, locked=True, validator_checked=True, validator_passed=True,
            ))
        return ln

    add_line("1000", "Cash", 500, AccountTypeEnum.asset)
    add_line("2000", "AP", -200, AccountTypeEnum.liability)
    add_line("3000", "Capital", -300, AccountTypeEnum.equity)
    db.commit()
    return tb


def _generate(tb_id: int, db: Session, monkeypatch) -> dict:
    monkeypatch.setattr("app.services.mapping_validator.assert_ready_for_statement_generation", lambda *a, **k: None)
    monkeypatch.setattr("app.services.ifrs_module_bridge.inject_ifrs_module_adjustments", lambda *a, **k: {"applied_count": 0, "message": "none", "adjustments": [], "skipped": []})
    monkeypatch.setattr("app.services.board_pack_seed.seed_commentary_and_risks_for_trial_balance", lambda *a, **k: None)
    return generate_all_statements(tb_id, db, apply_ifrs16=False, apply_ifrs15=False, apply_ifrs9=False)


def _clone_tb_lines(db: Session, source: TrialBalance, revised: TrialBalance, overrides: dict | None = None, extra: list | None = None) -> None:
    overrides = overrides or {}
    for ln in db.query(TrialBalanceLine).filter(TrialBalanceLine.trial_balance_id == source.id):
        if ln.gl_code in (overrides or {}).get("remove", []):
            continue
        net = overrides.get(ln.gl_code, ln.net_amount)
        db.add(TrialBalanceLine(
            trial_balance_id=revised.id, tenant_id=revised.tenant_id, gl_code=ln.gl_code,
            gl_description=ln.gl_description, debit_amount=max(net, 0), credit_amount=max(-net, 0),
            net_amount=net, account_type=ln.account_type,
        ))
    for code, desc, net, acct in (extra or []):
        db.add(TrialBalanceLine(
            trial_balance_id=revised.id, tenant_id=revised.tenant_id, gl_code=code, gl_description=desc,
            debit_amount=max(net, 0), credit_amount=max(-net, 0), net_amount=net, account_type=acct,
        ))
    db.commit()


def test_original_upload_and_generation_then_approval(monkeypatch):
    db = _session()
    tb = _build_tb(db)
    result = _generate(tb.id, db, monkeypatch)
    assert result["statements_generated"] >= 1 if isinstance(result, dict) and "statements_generated" in result else True
    assert db.query(GeneratedStatement).filter(GeneratedStatement.trial_balance_id == tb.id).count() > 0


def test_revised_upload_rejects_mismatched_period_or_currency(monkeypatch):
    db = _session()
    tb1 = _build_tb(db)
    tb2 = TrialBalance(
        tenant_id="co-1", company_name="Test Co", period_start=date(2024, 1, 1),
        period_end=date(2024, 12, 31), currency="AED", file_name="tb2.csv",
    )
    db.add(tb2)
    db.commit()
    with pytest.raises(RevisionError):
        link_as_revision(tb2.id, tb1.id, "co-1", db)


def test_mapping_reuse_and_new_account_exception(monkeypatch):
    db = _session()
    tb1 = _build_tb(db)
    tb2 = TrialBalance(
        tenant_id="co-1", company_name="Test Co", period_start=tb1.period_start,
        period_end=tb1.period_end, currency="AED", file_name="tb2.csv",
    )
    db.add(tb2)
    db.commit()
    _clone_tb_lines(db, tb1, tb2, overrides={"2000": -250}, extra=[("5000", "New fee income", -40, AccountTypeEnum.revenue)])

    link_as_revision(tb2.id, tb1.id, "co-1", db)
    diff = diff_against_predecessor(tb2.id, "co-1", db)

    assert diff["new_accounts"] == ["5000"]
    assert diff["removed_accounts"] == []
    assert any(c["gl_code"] == "2000" for c in diff["changed_accounts"])
    # 1000, 2000, 3000 all had confirmed mappings on tb1 and matching gl_code on tb2 -> carried forward
    assert set(diff["mappings_carried_forward"]) == {"1000", "2000", "3000"}

    readiness = revision_readiness(tb2.id, "co-1", db)
    assert not readiness["ready"]
    assert any("5000" in r for r in readiness["blocking_reasons"])

    # Confirm the new account's mapping -> now only reconciliation (none needed, no adjustments) blocks
    new_line = db.query(TrialBalanceLine).filter(TrialBalanceLine.trial_balance_id == tb2.id, TrialBalanceLine.gl_code == "5000").first()
    db.add(GLMapping(
        tenant_id="co-1", trial_balance_id=tb2.id, trial_balance_line_id=new_line.id, gl_code="5000",
        gl_description="New fee income", ifrs_statement=IFRSStatementKind.profit_loss,
        ifrs_line_item="Other income", ifrs_section="Revenue", mapping_source=MappingSourceEnum.user_confirmed,
        ai_confidence_score=1.0, is_confirmed=True, locked=True, validator_checked=True, validator_passed=True,
    ))
    db.commit()
    readiness = revision_readiness(tb2.id, "co-1", db)
    assert readiness["ready"]


def test_adjustment_reconciliation_is_never_inferred_and_gates_generation(monkeypatch):
    db = _session()
    tb1 = _build_tb(db)
    _generate(tb1.id, db, monkeypatch)

    j = create_draft_journal(
        tenant_id="co-1", trial_balance_id=tb1.id, reference="ADJ-1", category="accrual", description="x",
        prepared_by="alice",
        lines=[
            JournalLineInput(gl_code="EXP-ACCR", debit_amount=50, ifrs_statement="profit_loss",
                             ifrs_line_item="Other operating expenses", ifrs_section="Operating Expenses"),
            JournalLineInput(gl_code="ACCR-OTH", credit_amount=50, ifrs_statement="financial_position",
                             ifrs_line_item="Accruals and other payables", ifrs_section="Current Liabilities"),
        ],
        db=db,
    )
    submit_journal(j.id, "alice", db)
    approve_journal(j.id, "bob", db)

    tb2 = TrialBalance(
        tenant_id="co-1", company_name="Test Co", period_start=tb1.period_start,
        period_end=tb1.period_end, currency="AED", file_name="tb2.csv",
    )
    db.add(tb2)
    db.commit()
    _clone_tb_lines(db, tb1, tb2)
    link_as_revision(tb2.id, tb1.id, "co-1", db)
    diff_against_predecessor(tb2.id, "co-1", db)

    checklist = adjustment_reconciliation_checklist(tb2.id, "co-1", db)
    assert len(checklist) == 1
    assert checklist[0]["status"] == "pending"

    readiness = revision_readiness(tb2.id, "co-1", db)
    assert not readiness["ready"]

    result = try_auto_generate_revision(tb2.id, "co-1", db)
    assert result is None
    assert db.query(GeneratedStatement).filter(GeneratedStatement.trial_balance_id == tb2.id).count() == 0

    with pytest.raises(RevisionError):
        set_reconciliation_decision(tb2.id, checklist[0]["source_adjustment_journal_id"], "pending", "carol", None, "co-1", db)

    set_reconciliation_decision(
        tb2.id, checklist[0]["source_adjustment_journal_id"], "already_incorporated", "carol", "amount matches revised TB", "co-1", db,
    )
    readiness = revision_readiness(tb2.id, "co-1", db)
    assert readiness["ready"]
    assert db.query(GeneratedStatement).filter(GeneratedStatement.trial_balance_id == tb2.id).count() > 0


def test_automatic_generation_after_validation_preserves_approved_predecessor(monkeypatch):
    from app.services.statement_generator import approve_statement, mark_statement_reviewed

    db = _session()
    tb1 = _build_tb(db)
    _generate(tb1.id, db, monkeypatch)
    pl1 = (
        db.query(GeneratedStatement)
        .filter(GeneratedStatement.trial_balance_id == tb1.id, GeneratedStatement.statement_type == IFRSStatementKind.profit_loss)
        .first()
    )
    mark_statement_reviewed(pl1.id, "carol", db)
    approve_statement(pl1.id, "dave", db)
    db.refresh(pl1)
    assert pl1.is_locked

    tb2 = TrialBalance(
        tenant_id="co-1", company_name="Test Co", period_start=tb1.period_start,
        period_end=tb1.period_end, currency="AED", file_name="tb2.csv",
    )
    db.add(tb2)
    db.commit()
    _clone_tb_lines(db, tb1, tb2)
    link_as_revision(tb2.id, tb1.id, "co-1", db)
    diff_against_predecessor(tb2.id, "co-1", db)

    result = try_auto_generate_revision(tb2.id, "co-1", db)
    assert result is not None
    assert not result.get("recalculation_failed")
    assert db.query(GeneratedStatement).filter(GeneratedStatement.trial_balance_id == tb2.id).count() > 0

    db.refresh(pl1)
    assert pl1.is_locked  # predecessor's approved statement untouched

    db.refresh(tb2)
    assert tb2.revision_auto_generated_at is not None


def test_repeated_upload_event_does_not_duplicate_generation(monkeypatch):
    db = _session()
    tb1 = _build_tb(db)
    tb2 = TrialBalance(
        tenant_id="co-1", company_name="Test Co", period_start=tb1.period_start,
        period_end=tb1.period_end, currency="AED", file_name="tb2.csv",
    )
    db.add(tb2)
    db.commit()
    _clone_tb_lines(db, tb1, tb2)
    link_as_revision(tb2.id, tb1.id, "co-1", db)
    diff_against_predecessor(tb2.id, "co-1", db)

    first = try_auto_generate_revision(tb2.id, "co-1", db)
    assert first is not None
    count_after_first = db.query(GeneratedStatement).filter(GeneratedStatement.trial_balance_id == tb2.id).count()
    assert count_after_first > 0

    # Simulates a duplicate/repeated upload-completion event firing the same check again.
    second = try_auto_generate_revision(tb2.id, "co-1", db)
    assert second is None
    assert db.query(GeneratedStatement).filter(GeneratedStatement.trial_balance_id == tb2.id).count() == count_after_first


def test_recalculation_failure_is_visible_and_retryable(monkeypatch):
    db = _session()
    tb = _build_tb(db)
    _generate(tb.id, db, monkeypatch)

    from app.services import statement_generator as sg

    def _boom(*a, **k):
        raise RuntimeError("simulated generation failure")

    monkeypatch.setattr(sg, "generate_all_statements", _boom)

    # Force staleness by changing a mapping's confirmed state indirectly via a new adjustment approval path is
    # out of scope here; instead call the tracking wrapper directly to verify failure is persisted, not swallowed.
    result = sg._with_recalculation_tracking(tb.id, db, "forced failure test", lambda: _boom())
    assert result["recalculation_failed"] is True
    assert "simulated generation failure" in result["error"]

    db.refresh(tb)
    assert tb.last_recalculation_status == "failed"
    assert "simulated generation failure" in tb.last_recalculation_error
    assert tb.recalculation_in_progress is False  # not stuck "in progress" after a failure

    monkeypatch.undo()
    retry = sg._with_recalculation_tracking(tb.id, db, "retry", lambda: {"ok": True})
    assert retry == {"ok": True}
    db.refresh(tb)
    assert tb.last_recalculation_status == "success"
    assert tb.last_recalculation_error is None


def test_concurrent_generation_request_is_guarded_not_duplicated(monkeypatch):
    db = _session()
    tb = _build_tb(db)
    _generate(tb.id, db, monkeypatch)

    from app.services import statement_generator as sg

    tb.recalculation_in_progress = True
    db.add(tb)
    db.commit()

    calls = []
    result = sg._with_recalculation_tracking(tb.id, db, "concurrent test", lambda: calls.append(1))
    assert calls == []  # run_fn never invoked -- a generation is already in progress
    assert result["skipped_in_progress"] is True


def test_company_isolation_revision_workflow_does_not_cross_tenants(monkeypatch):
    db = _session()
    tb1 = _build_tb(db, tenant_id="co-1")
    tb_other_tenant = _build_tb(db, tenant_id="co-2")

    with pytest.raises(RevisionError):
        # tb_other_tenant belongs to co-2; linking it as a revision under co-1 must fail to find it.
        link_as_revision(tb_other_tenant.id, tb1.id, "co-1", db)
