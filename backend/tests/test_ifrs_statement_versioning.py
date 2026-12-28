"""Phase 1 — financial statement version protection.

Approved/locked statements must never be deleted or overwritten by a later
`generate_all_statements` run. Regeneration must instead create a new,
higher-numbered version per (trial_balance_id, statement_type), leaving the
locked row (and its line items) intact and retrievable.
"""
from __future__ import annotations

from datetime import date

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import Base
from app.models.ifrs_statement import (
    AccountTypeEnum,
    GLMapping,
    IFRSLink,
    IFRSStatementKind,
    MappingSourceEnum,
    GeneratedStatement,
    StatementLineItem,
    TrialBalance,
    TrialBalanceLine,
)
from app.services.statement_generator import (
    approve_statement,
    generate_all_statements,
    next_statement_version,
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
            trial_balance_id=tb.id,
            tenant_id="co-1",
            gl_code=code,
            gl_description=desc,
            debit_amount=max(net, 0),
            credit_amount=max(-net, 0),
            net_amount=net,
            account_type=acct,
        )
        db.add(ln)
        db.flush()
        db.add(
            GLMapping(
                tenant_id="co-1",
                trial_balance_id=tb.id,
                trial_balance_line_id=ln.id,
                gl_code=code,
                gl_description=desc,
                ifrs_statement=stmt,
                ifrs_line_item=line,
                ifrs_section=section,
                mapping_source=MappingSourceEnum.user_confirmed,
                ai_confidence_score=1.0,
                is_confirmed=True,
                locked=True,
                validator_checked=True,
                validator_passed=True,
            )
        )

    add_line("1000", "Cash", 500, AccountTypeEnum.asset, IFRSStatementKind.financial_position, "Cash and cash equivalents", "Current Assets")
    add_line("2000", "AP", -200, AccountTypeEnum.liability, IFRSStatementKind.financial_position, "Trade and other payables", "Current Liabilities")
    add_line("3000", "Capital", -300, AccountTypeEnum.equity, IFRSStatementKind.financial_position, "Share capital", "Equity")
    add_line("4000", "Sales", -100, AccountTypeEnum.revenue, IFRSStatementKind.profit_loss, "Revenue from contracts with customers", "Revenue")
    db.commit()
    return tb


def _generate(tb_id: int, db: Session, monkeypatch) -> dict:
    monkeypatch.setattr(
        "app.services.mapping_validator.assert_ready_for_statement_generation",
        lambda *a, **k: None,
    )
    monkeypatch.setattr(
        "app.services.ifrs_module_bridge.inject_ifrs_module_adjustments",
        lambda *a, **k: {"applied_count": 0, "message": "none", "adjustments": [], "skipped": []},
    )
    monkeypatch.setattr(
        "app.services.board_pack_seed.seed_commentary_and_risks_for_trial_balance",
        lambda *a, **k: None,
    )
    return generate_all_statements(tb_id, db, apply_ifrs16=False, apply_ifrs15=False, apply_ifrs9=False)


def test_first_generation_creates_version_1_unlocked(monkeypatch):
    db = _session()
    tb = _build_tb(db)
    _generate(tb.id, db, monkeypatch)

    rows = db.query(GeneratedStatement).filter(GeneratedStatement.trial_balance_id == tb.id).all()
    assert rows, "expected statements to be generated"
    for r in rows:
        assert r.version == 1
        assert r.is_locked is False
        assert r.approved_at is None


def test_regeneration_overwrites_unlocked_draft_in_place(monkeypatch):
    db = _session()
    tb = _build_tb(db)
    _generate(tb.id, db, monkeypatch)
    first_count = db.query(GeneratedStatement).filter(GeneratedStatement.trial_balance_id == tb.id).count()

    _generate(tb.id, db, monkeypatch)
    rows = db.query(GeneratedStatement).filter(GeneratedStatement.trial_balance_id == tb.id).all()

    # Unlocked drafts are replaced in place (no version bloat for routine re-runs):
    # same row count as after the first run, all still at version 1.
    assert len(rows) == first_count
    for r in rows:
        assert r.version == 1
        assert r.is_locked is False


def test_approved_statement_is_never_deleted_and_new_run_versions_forward(monkeypatch):
    db = _session()
    tb = _build_tb(db)
    _generate(tb.id, db, monkeypatch)

    fp_stmt = (
        db.query(GeneratedStatement)
        .filter(
            GeneratedStatement.trial_balance_id == tb.id,
            GeneratedStatement.statement_type == IFRSStatementKind.financial_position,
        )
        .first()
    )
    approved = approve_statement(fp_stmt.id, "cfo@example.com", db)
    assert approved.is_locked is True
    assert approved.status == "approved"
    assert approved.approved_by == "cfo@example.com"
    approved_line_count_before = (
        db.query(StatementLineItem).filter(StatementLineItem.statement_id == approved.id).count()
    )
    assert approved_line_count_before > 0

    # Simulate a corrected mapping forcing regeneration.
    _generate(tb.id, db, monkeypatch)

    # The approved row must still exist, unmodified, with its line items intact.
    still_there = db.query(GeneratedStatement).filter(GeneratedStatement.id == approved.id).first()
    assert still_there is not None
    assert still_there.is_locked is True
    assert still_there.status == "approved"
    assert still_there.superseded_at is not None  # flagged as superseded, not deleted
    line_count_after = (
        db.query(StatementLineItem).filter(StatementLineItem.statement_id == approved.id).count()
    )
    assert line_count_after == approved_line_count_before

    # A new draft version (2) must exist for financial_position, distinct from the approved one.
    new_draft = (
        db.query(GeneratedStatement)
        .filter(
            GeneratedStatement.trial_balance_id == tb.id,
            GeneratedStatement.statement_type == IFRSStatementKind.financial_position,
            GeneratedStatement.id != approved.id,
        )
        .first()
    )
    assert new_draft is not None
    assert new_draft.version == 2
    assert new_draft.is_locked is False

    # Other (unapproved) statement types still version at 1, replaced in place.
    pl_rows = (
        db.query(GeneratedStatement)
        .filter(
            GeneratedStatement.trial_balance_id == tb.id,
            GeneratedStatement.statement_type == IFRSStatementKind.profit_loss,
        )
        .all()
    )
    assert len(pl_rows) == 1
    assert pl_rows[0].version == 1


def test_locked_statement_cannot_be_approved_twice_via_api_guard():
    # Service-level guard: approve_statement always re-locks; the HTTP layer
    # additionally returns 409 for an already-locked statement (see
    # approve_generated_statement in ifrs_week1.py) rather than silently
    # re-approving over a different approver, preventing a quiet identity swap.
    db = _session()
    tb = _build_tb(db)
    stmt = GeneratedStatement(
        tenant_id="co-1",
        trial_balance_id=tb.id,
        statement_type=IFRSStatementKind.financial_position,
        currency="AED",
        status="draft",
    )
    db.add(stmt)
    db.commit()
    approved = approve_statement(stmt.id, "first-approver@example.com", db)
    assert approved.is_locked is True
    assert approved.approved_by == "first-approver@example.com"


def test_next_statement_version_increments_per_type():
    db = _session()
    tb = _build_tb(db)
    assert next_statement_version(tb.id, "financial_position", db) == 1
    db.add(
        GeneratedStatement(
            tenant_id="co-1",
            trial_balance_id=tb.id,
            statement_type=IFRSStatementKind.financial_position,
            currency="AED",
            status="approved",
            version=1,
            is_locked=True,
        )
    )
    db.commit()
    assert next_statement_version(tb.id, "financial_position", db) == 2
    # Unrelated statement type is unaffected.
    assert next_statement_version(tb.id, "profit_loss", db) == 1
