"""Phase 3 — dynamic financial recalculation: staleness detection and
automatic draft regeneration triggered by adjustment approval/reversal,
with approved/locked statements always protected."""
from __future__ import annotations

from datetime import date

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import Base
from app.models.adjustment_journal import AdjustmentJournal, AdjustmentJournalLine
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
    reverse_journal,
    submit_journal,
)
from app.services.statement_generator import (
    approve_statement,
    generate_all_statements,
    mark_statement_reviewed,
    recalculate_if_stale,
    recalculation_status,
)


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
        ],
    )
    return sessionmaker(bind=engine)()


def _build_tb(db: Session) -> TrialBalance:
    tb = TrialBalance(
        tenant_id="co-1",
        company_name="Test Co",
        period_start=date(2025, 1, 1),
        period_end=date(2025, 12, 31),
        currency="AED",
        file_name="tb.csv",
    )
    db.add(tb)
    db.flush()

    def add_line(code, desc, net, acct, stmt, line, section):
        ln = TrialBalanceLine(
            trial_balance_id=tb.id, tenant_id="co-1", gl_code=code, gl_description=desc,
            debit_amount=max(net, 0), credit_amount=max(-net, 0), net_amount=net, account_type=acct,
        )
        db.add(ln)
        db.flush()
        db.add(GLMapping(
            tenant_id="co-1", trial_balance_id=tb.id, trial_balance_line_id=ln.id, gl_code=code,
            gl_description=desc, ifrs_statement=stmt, ifrs_line_item=line, ifrs_section=section,
            mapping_source=MappingSourceEnum.user_confirmed, ai_confidence_score=1.0,
            is_confirmed=True, locked=True, validator_checked=True, validator_passed=True,
        ))

    add_line("1000", "Cash", 500, AccountTypeEnum.asset, IFRSStatementKind.financial_position, "Cash and cash equivalents", "Current Assets")
    add_line("2000", "AP", -200, AccountTypeEnum.liability, IFRSStatementKind.financial_position, "Trade and other payables", "Current Liabilities")
    add_line("3000", "Capital", -300, AccountTypeEnum.equity, IFRSStatementKind.financial_position, "Share capital", "Equity")
    add_line("4000", "Sales", -100, AccountTypeEnum.revenue, IFRSStatementKind.profit_loss, "Revenue from contracts with customers", "Revenue")
    db.commit()
    return tb


def _generate(tb_id: int, db: Session, monkeypatch) -> dict:
    monkeypatch.setattr("app.services.mapping_validator.assert_ready_for_statement_generation", lambda *a, **k: None)
    monkeypatch.setattr("app.services.ifrs_module_bridge.inject_ifrs_module_adjustments", lambda *a, **k: {"applied_count": 0, "message": "none", "adjustments": [], "skipped": []})
    monkeypatch.setattr("app.services.board_pack_seed.seed_commentary_and_risks_for_trial_balance", lambda *a, **k: None)
    return generate_all_statements(tb_id, db, apply_ifrs16=False, apply_ifrs15=False, apply_ifrs9=False)


def _accrual_lines() -> list[JournalLineInput]:
    return [
        JournalLineInput(gl_code="EXP-ACCR", debit_amount=50, ifrs_statement="profit_loss",
                         ifrs_line_item="Other operating expenses", ifrs_section="Operating Expenses"),
        JournalLineInput(gl_code="ACCR-OTH", credit_amount=50, ifrs_statement="financial_position",
                         ifrs_line_item="Accruals and other payables", ifrs_section="Current Liabilities"),
    ]


def test_no_statements_generated_yet_means_nothing_to_recalculate(monkeypatch):
    db = _session()
    tb = _build_tb(db)
    j = create_draft_journal(tenant_id="co-1", trial_balance_id=tb.id, reference="ADJ-1", category="accrual",
                              description="x", prepared_by="alice", lines=_accrual_lines(), db=db)
    submit_journal(j.id, "alice", db)
    # Approving before any statement exists must not fabricate a first version as a side effect.
    approve_journal(j.id, "bob", db)
    assert db.query(GeneratedStatement).count() == 0


def test_approval_automatically_recalculates_unlocked_draft_in_place(monkeypatch):
    """An unlocked draft is overwritten in place on regeneration (Phase 1
    behaviour, unchanged here) -- so approving an adjustment should refresh
    its figures and fingerprint immediately, without waiting for a manual
    "Generate" click, but without creating a spurious extra version either."""
    db = _session()
    tb = _build_tb(db)
    _generate(tb.id, db, monkeypatch)
    before = (
        db.query(GeneratedStatement)
        .filter(GeneratedStatement.statement_type == IFRSStatementKind.profit_loss)
        .first()
    )
    assert before.version == 1
    fp_before = before.source_fingerprint

    j = create_draft_journal(tenant_id="co-1", trial_balance_id=tb.id, reference="ADJ-1", category="accrual",
                              description="x", prepared_by="alice", lines=_accrual_lines(), db=db)
    submit_journal(j.id, "alice", db)
    approve_journal(j.id, "bob", db)  # should auto-trigger recalculation

    pl_versions = (
        db.query(GeneratedStatement)
        .filter(GeneratedStatement.statement_type == IFRSStatementKind.profit_loss)
        .order_by(GeneratedStatement.version)
        .all()
    )
    assert len(pl_versions) == 1, "unlocked draft should be refreshed in place, not duplicated"
    assert pl_versions[0].version == 1
    assert not pl_versions[0].is_locked
    assert pl_versions[0].source_fingerprint != fp_before, "fingerprint must reflect the newly-approved adjustment"


def test_repeated_check_without_new_source_change_does_not_duplicate_versions(monkeypatch):
    db = _session()
    tb = _build_tb(db)
    _generate(tb.id, db, monkeypatch)
    j = create_draft_journal(tenant_id="co-1", trial_balance_id=tb.id, reference="ADJ-1", category="accrual",
                              description="x", prepared_by="alice", lines=_accrual_lines(), db=db)
    submit_journal(j.id, "alice", db)
    approve_journal(j.id, "bob", db)

    count_after_approval = db.query(GeneratedStatement).count()
    # Calling the trigger again with nothing new having changed must be a no-op.
    result = recalculate_if_stale(tb.id, db, "manual re-check, no new change")
    assert result is None
    assert db.query(GeneratedStatement).count() == count_after_approval


def test_approved_statement_is_preserved_after_recalculation(monkeypatch):
    db = _session()
    tb = _build_tb(db)
    _generate(tb.id, db, monkeypatch)
    locked = (
        db.query(GeneratedStatement)
        .filter(GeneratedStatement.statement_type == IFRSStatementKind.profit_loss)
        .first()
    )
    mark_statement_reviewed(locked.id, "reviewer-1", db)
    approve_statement(locked.id, "approver-1", db)
    db.refresh(locked)
    assert locked.is_locked
    original_text = locked.status

    j = create_draft_journal(tenant_id="co-1", trial_balance_id=tb.id, reference="ADJ-1", category="accrual",
                              description="x", prepared_by="alice", lines=_accrual_lines(), db=db)
    submit_journal(j.id, "alice", db)
    approve_journal(j.id, "bob", db)

    db.refresh(locked)
    assert locked.is_locked
    assert locked.status == original_text, "locked version must never be mutated by auto-recalculation"
    newest = (
        db.query(GeneratedStatement)
        .filter(GeneratedStatement.statement_type == IFRSStatementKind.profit_loss)
        .order_by(GeneratedStatement.version.desc())
        .first()
    )
    assert newest.version > locked.version
    assert not newest.is_locked


def test_reversal_also_triggers_recalculation_and_restores_prior_balances(monkeypatch):
    db = _session()
    tb = _build_tb(db)
    _generate(tb.id, db, monkeypatch)
    pl_before = db.query(GeneratedStatement).filter(GeneratedStatement.statement_type == IFRSStatementKind.profit_loss).first()
    totals_before = {
        li.ifrs_line_item: li.amount
        for li in db.query(StatementLineItem).filter(StatementLineItem.statement_id == pl_before.id)
    }
    gen_at_before = pl_before.generated_at

    j = create_draft_journal(tenant_id="co-1", trial_balance_id=tb.id, reference="ADJ-1", category="accrual",
                              description="x", prepared_by="alice", lines=_accrual_lines(), db=db)
    submit_journal(j.id, "alice", db)
    approve_journal(j.id, "bob", db)

    status_while_approved = recalculation_status(tb.id, db)
    assert status_while_approved["profit_loss"]["status"] == "up_to_date"
    pl_during = db.query(GeneratedStatement).filter(GeneratedStatement.statement_type == IFRSStatementKind.profit_loss).first()
    totals_during = {
        li.ifrs_line_item: li.amount
        for li in db.query(StatementLineItem).filter(StatementLineItem.statement_id == pl_during.id)
    }
    assert totals_during != totals_before, "the accrual's expense line should be reflected while approved"

    reverse_journal(j.id, "carol", "ADJ-1-REV", db)  # should also auto-trigger

    versions = (
        db.query(GeneratedStatement)
        .filter(GeneratedStatement.statement_type == IFRSStatementKind.profit_loss)
        .order_by(GeneratedStatement.version)
        .all()
    )
    assert len(versions) == 1, "unlocked draft stays a single row, refreshed in place each time"
    assert versions[-1].generated_at > gen_at_before, "reversal must have triggered an actual recalculation"
    totals_after = {
        li.ifrs_line_item: li.amount
        for li in db.query(StatementLineItem).filter(StatementLineItem.statement_id == versions[-1].id)
    }
    assert totals_after == totals_before, (
        "reversing the adjustment should bring the P&L figures back to their "
        "pre-adjustment values (net financial effect is zero again)"
    )


def test_recalculation_status_reports_stale_before_and_up_to_date_after(monkeypatch):
    db = _session()
    tb = _build_tb(db)
    _generate(tb.id, db, monkeypatch)
    status = recalculation_status(tb.id, db)
    assert status["profit_loss"]["status"] == "up_to_date"

    j = create_draft_journal(tenant_id="co-1", trial_balance_id=tb.id, reference="ADJ-1", category="accrual",
                              description="x", prepared_by="alice", lines=_accrual_lines(), db=db)
    submit_journal(j.id, "alice", db)

    # Submitted but not yet approved: adjustment not yet reflected, nothing should go stale.
    status = recalculation_status(tb.id, db)
    assert status["profit_loss"]["status"] == "up_to_date"

    approve_journal(j.id, "bob", db)  # auto-recalculates, so this should land back on up_to_date
    status = recalculation_status(tb.id, db)
    assert status["profit_loss"]["status"] == "up_to_date"
    assert status["profit_loss"]["version"] == 1


def test_company_isolation_recalculation_does_not_touch_other_tenants_statements(monkeypatch):
    db = _session()
    tb1 = _build_tb(db)
    # A second, unrelated trial balance/tenant.
    tb2 = TrialBalance(tenant_id="co-2", company_name="Other Co", period_start=date(2025, 1, 1),
                        period_end=date(2025, 12, 31), currency="AED", file_name="tb2.csv")
    db.add(tb2)
    db.flush()
    ln = TrialBalanceLine(trial_balance_id=tb2.id, tenant_id="co-2", gl_code="9000", gl_description="Cash",
                          debit_amount=100, credit_amount=0, net_amount=100, account_type=AccountTypeEnum.asset)
    db.add(ln)
    db.flush()
    db.add(GLMapping(tenant_id="co-2", trial_balance_id=tb2.id, trial_balance_line_id=ln.id, gl_code="9000",
                      gl_description="Cash", ifrs_statement=IFRSStatementKind.financial_position,
                      ifrs_line_item="Cash and cash equivalents", ifrs_section="Current Assets",
                      mapping_source=MappingSourceEnum.user_confirmed, ai_confidence_score=1.0,
                      is_confirmed=True, locked=True, validator_checked=True, validator_passed=True))
    db.commit()

    _generate(tb1.id, db, monkeypatch)
    _generate(tb2.id, db, monkeypatch)
    tb2_version_before = (
        db.query(GeneratedStatement)
        .filter(GeneratedStatement.trial_balance_id == tb2.id, GeneratedStatement.statement_type == IFRSStatementKind.profit_loss)
        .first().version
    )

    j = create_draft_journal(tenant_id="co-1", trial_balance_id=tb1.id, reference="ADJ-1", category="accrual",
                              description="x", prepared_by="alice", lines=_accrual_lines(), db=db)
    submit_journal(j.id, "alice", db)
    approve_journal(j.id, "bob", db)

    tb2_version_after = (
        db.query(GeneratedStatement)
        .filter(GeneratedStatement.trial_balance_id == tb2.id, GeneratedStatement.statement_type == IFRSStatementKind.profit_loss)
        .first().version
    )
    assert tb2_version_after == tb2_version_before, "approving an adjustment on tb1 must not recalculate tb2"


def test_gl_mapping_change_via_patch_mapping_route_triggers_recalculation(monkeypatch):
    """Phase 3 trigger event: "Approved GL mapping changes". patch_mapping is
    the route a user hits to reclassify an account after statements already
    exist; this should refresh the stale draft automatically, same as an
    adjustment approval does."""
    from app.api.routes.ifrs_week1 import MappingPatchBody, patch_mapping

    db = _session()
    tb = _build_tb(db)
    _generate(tb.id, db, monkeypatch)
    pl_before = db.query(GeneratedStatement).filter(GeneratedStatement.statement_type == IFRSStatementKind.profit_loss).first()
    gen_at_before = pl_before.generated_at

    sales_mapping = db.query(GLMapping).filter(GLMapping.gl_code == "4000").first()
    patch_mapping(
        sales_mapping.id,
        MappingPatchBody(ifrs_line_item="Other income"),
        "co-1",
        db,
    )

    status = recalculation_status(tb.id, db)
    assert status["profit_loss"]["status"] == "up_to_date", "recalculation should have fired automatically"
    pl_after = db.query(GeneratedStatement).filter(GeneratedStatement.statement_type == IFRSStatementKind.profit_loss).first()
    assert pl_after.generated_at > gen_at_before
    line_items = {
        li.ifrs_line_item
        for li in db.query(StatementLineItem).filter(StatementLineItem.statement_id == pl_after.id)
        if li.amount
    }
    assert "Other income" in line_items, "the reclassified account should now show under its new line item"


def test_gl_mapping_patch_before_any_statement_exists_is_a_no_op(monkeypatch):
    db = _session()
    tb = _build_tb(db)
    from app.api.routes.ifrs_week1 import MappingPatchBody, patch_mapping

    sales_mapping = db.query(GLMapping).filter(GLMapping.gl_code == "4000").first()
    patch_mapping(sales_mapping.id, MappingPatchBody(ifrs_line_item="Other income"), "co-1", db)
    assert db.query(GeneratedStatement).count() == 0


def test_confirm_high_confidence_route_triggers_recalculation(monkeypatch):
    from app.api.routes.ifrs_week1 import ConfirmHighConfidenceBody, confirm_high_confidence

    db = _session()
    tb = _build_tb(db)
    _generate(tb.id, db, monkeypatch)

    # A brand-new, previously-unconfirmed AI-suggested mapping for an account
    # not yet on the trial balance's mapped set.
    ln = TrialBalanceLine(
        trial_balance_id=tb.id, tenant_id="co-1", gl_code="5000", gl_description="Other income",
        debit_amount=0, credit_amount=50, net_amount=-50, account_type=AccountTypeEnum.revenue,
    )
    db.add(ln)
    db.flush()
    db.add(GLMapping(
        tenant_id="co-1", trial_balance_id=tb.id, trial_balance_line_id=ln.id, gl_code="5000",
        gl_description="Other income", ifrs_statement=IFRSStatementKind.profit_loss,
        ifrs_line_item="Other income", ifrs_section="Revenue",
        mapping_source=MappingSourceEnum.ai_suggested, ai_confidence_score=0.95,
        is_confirmed=False, locked=False, validator_checked=True, validator_passed=True,
    ))
    db.commit()

    pl_before = db.query(GeneratedStatement).filter(GeneratedStatement.statement_type == IFRSStatementKind.profit_loss).first()
    gen_at_before = pl_before.generated_at

    result = confirm_high_confidence(tb.id, ConfirmHighConfidenceBody(threshold=0.85), "co-1", db)
    assert result["confirmed"] == 1

    pl_after = db.query(GeneratedStatement).filter(GeneratedStatement.statement_type == IFRSStatementKind.profit_loss).first()
    assert pl_after.generated_at > gen_at_before, "confirming a new mapping should have triggered a recalculation"
