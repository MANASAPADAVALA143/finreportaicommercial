"""Phase 4 — live GL pull (Tally) wired into the Phase 3 revision workflow.
A re-pull of the same tenant/company/period must link as a revision of the
earlier trial balance rather than leaving two disconnected ones, carry
forward unchanged mappings, and never bypass the reconciliation gate for
an unattended/auto-generate sync."""
from __future__ import annotations

from datetime import date

import pandas as pd
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.api.routes.erp_integration import _apply_tally_prefill, _persist_trial_balance_from_df
from app.core.database import Base
from app.models.adjustment_journal import (
    AdjustmentJournal,
    AdjustmentJournalLine,
    AdjustmentReconciliationDecision,
)
from app.models.ifrs_statement import (
    GeneratedStatement,
    GLMapping,
    IFRSLineItemMaster,
    IFRSLink,
    StatementLineItem,
    TrialBalance,
    TrialBalanceLine,
)
from app.services.revision_service import revision_readiness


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
            IFRSLineItemMaster.__table__,
            AdjustmentJournal.__table__,
            AdjustmentJournalLine.__table__,
            AdjustmentReconciliationDecision.__table__,
        ],
    )
    return sessionmaker(bind=engine)()


def _tally_df(rows: list[tuple[str, str, float, float]]) -> pd.DataFrame:
    """rows: (gl_code, gl_description, debit, credit)"""
    data = []
    for code, desc, dr, cr in rows:
        data.append(
            {
                "gl_code": code,
                "gl_description": desc,
                "tally_group": "Bank Accounts",
                "debit": dr,
                "credit": cr,
                "net_amount": dr - cr,
                "mapping_source": "tally_group",
                "ifrs_line_item": "Cash and cash equivalents",
                "mapping_confidence": 0.95,
            }
        )
    return pd.DataFrame(data)


def test_first_live_pull_creates_plain_trial_balance_no_revision():
    db = _session()
    df = _tally_df([("1000", "Cash", 500, 0), ("2000", "AP", 0, 200)])
    tb, revision_diff = _persist_trial_balance_from_df(
        db, "co-1", "Acme Ltd", date(2025, 1, 1), date(2025, 12, 31), "AED", df, "tally.xml",
    )
    assert revision_diff is None
    assert tb.revises_trial_balance_id is None
    assert db.query(TrialBalanceLine).filter(TrialBalanceLine.trial_balance_id == tb.id).count() == 2


def test_repeated_live_pull_same_period_links_as_revision_and_carries_mappings():
    db = _session()
    df1 = _tally_df([("1000", "Cash", 500, 0), ("2000", "AP", 0, 200)])
    tb1, _ = _persist_trial_balance_from_df(
        db, "co-1", "Acme Ltd", date(2025, 1, 1), date(2025, 12, 31), "AED", df1, "tally_v1.xml",
    )
    lines1 = db.query(TrialBalanceLine).filter(TrialBalanceLine.trial_balance_id == tb1.id).order_by(TrialBalanceLine.id).all()
    _apply_tally_prefill(db, "co-1", tb1, lines1, df1)
    # Confirm the mappings (as a user would via the review UI)
    for m in db.query(GLMapping).filter(GLMapping.trial_balance_id == tb1.id):
        m.is_confirmed = True
        m.locked = True
    db.commit()

    # GL changed since: cash balance updated, one new ledger added.
    df2 = _tally_df([("1000", "Cash", 650, 0), ("2000", "AP", 0, 200), ("3000", "New fee account", 0, 40)])
    tb2, revision_diff = _persist_trial_balance_from_df(
        db, "co-1", "Acme Ltd", date(2025, 1, 1), date(2025, 12, 31), "AED", df2, "tally_v2.xml",
    )

    assert revision_diff is not None
    assert revision_diff["revises_trial_balance_id"] == tb1.id
    assert revision_diff["new_accounts"] == ["3000"]
    assert any(c["gl_code"] == "1000" for c in revision_diff["changed_accounts"])
    assert set(revision_diff["mappings_carried_forward"]) == {"1000", "2000"}

    db.refresh(tb2)
    assert tb2.revises_trial_balance_id == tb1.id

    readiness = revision_readiness(tb2.id, "co-1", db)
    assert not readiness["ready"]  # 3000 still needs a mapping review
    assert any("3000" in r for r in readiness["blocking_reasons"])


def test_tally_prefill_never_duplicates_a_carried_forward_mapping():
    db = _session()
    df1 = _tally_df([("1000", "Cash", 500, 0)])
    tb1, _ = _persist_trial_balance_from_df(
        db, "co-1", "Acme Ltd", date(2025, 1, 1), date(2025, 12, 31), "AED", df1, "tally_v1.xml",
    )
    lines1 = db.query(TrialBalanceLine).filter(TrialBalanceLine.trial_balance_id == tb1.id).all()
    _apply_tally_prefill(db, "co-1", tb1, lines1, df1)
    for m in db.query(GLMapping).filter(GLMapping.trial_balance_id == tb1.id):
        m.is_confirmed = True
        m.locked = True
    db.commit()

    df2 = _tally_df([("1000", "Cash", 600, 0)])
    tb2, revision_diff = _persist_trial_balance_from_df(
        db, "co-1", "Acme Ltd", date(2025, 1, 1), date(2025, 12, 31), "AED", df2, "tally_v2.xml",
    )
    assert revision_diff["mappings_carried_forward"] == ["1000"]

    lines2 = db.query(TrialBalanceLine).filter(TrialBalanceLine.trial_balance_id == tb2.id).all()
    # Re-running prefill (as the real import-tb route does unconditionally) must not add a second mapping.
    _apply_tally_prefill(db, "co-1", tb2, lines2, df2)
    assert db.query(GLMapping).filter(GLMapping.trial_balance_id == tb2.id, GLMapping.gl_code == "1000").count() == 1


def test_different_period_live_pull_does_not_link_as_revision():
    db = _session()
    df1 = _tally_df([("1000", "Cash", 500, 0)])
    tb1, _ = _persist_trial_balance_from_df(
        db, "co-1", "Acme Ltd", date(2024, 1, 1), date(2024, 12, 31), "AED", df1, "tally_fy24.xml",
    )
    df2 = _tally_df([("1000", "Cash", 700, 0)])
    tb2, revision_diff = _persist_trial_balance_from_df(
        db, "co-1", "Acme Ltd", date(2025, 1, 1), date(2025, 12, 31), "AED", df2, "tally_fy25.xml",
    )
    assert revision_diff is None
    assert tb2.revises_trial_balance_id is None
    assert tb1.id != tb2.id


def test_different_tenant_same_company_period_does_not_cross_link():
    db = _session()
    df1 = _tally_df([("1000", "Cash", 500, 0)])
    tb1, _ = _persist_trial_balance_from_df(
        db, "co-1", "Acme Ltd", date(2025, 1, 1), date(2025, 12, 31), "AED", df1, "tally.xml",
    )
    df2 = _tally_df([("1000", "Cash", 500, 0)])
    tb2, revision_diff = _persist_trial_balance_from_df(
        db, "co-2", "Acme Ltd", date(2025, 1, 1), date(2025, 12, 31), "AED", df2, "tally.xml",
    )
    assert revision_diff is None
    assert tb2.revises_trial_balance_id is None
