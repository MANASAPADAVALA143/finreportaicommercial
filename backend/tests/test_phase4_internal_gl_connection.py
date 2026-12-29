"""Verifies -- and connects -- the flow the user asked us to check:

    AP / AR / Bank settlement / Journal Entries -> posted GL
    (uae_journal_entries / uae_journal_lines)
    -> internal GL trial balance (app.services.ai_cfo.trial_balance,
       already used by the AI CFO command centre)
    -> IFRS trial balance pipeline (_persist_trial_balance_from_df,
       the same function Tally/Zoho already go through)
    -> adjustment journals / statement generation (untouched, Phase 1-3)

Posts synthetic journal entries through the real app.services.uae_journal_service
posting functions (create_journal_entry + post_journal_entry) -- the same
functions AP/AR invoice posting (app/services/ap_invoice_post_service.py,
ar_invoice_post_service.py) call under the hood -- rather than hand-building
ledger rows, so this demonstrates the actual posting path, not a stand-in.
"""
from __future__ import annotations

from datetime import date

import pandas as pd
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import Base
from app.models.adjustment_journal import (
    AdjustmentJournal,
    AdjustmentJournalLine,
    AdjustmentReconciliationDecision,
)
from app.models.company_setup import AccountingPeriod
import app.models.workspace  # noqa: F401 - registers "workspaces" in Base.metadata for AccountingPeriod's FK
import app.models.company_setup  # noqa: F401 - registers "uae_company_profiles" for the same reason
from app.models.ifrs_statement import (
    GeneratedStatement,
    GLMapping,
    IFRSLineItemMaster,
    IFRSLink,
    StatementLineItem,
    TrialBalance,
    TrialBalanceLine,
)
from app.models.uae_accounting_full import UAEAccount, UAEJournalEntry, UAEJournalLine
from app.services.ai_cfo.ledger import LedgerScope
from app.services.internal_gl_tb_service import (
    InternalGLNotReconciledError,
    build_internal_gl_trial_balance,
    format_internal_gl_for_ifrs,
    period_from_dates,
)
from app.services.uae_journal_service import create_journal_entry, post_journal_entry

TENANT = "tenant-internal-gl"
COMPANY = "company-A"


_TABLES = (
    UAEAccount, UAEJournalEntry, UAEJournalLine, AccountingPeriod,
    TrialBalance, TrialBalanceLine, GLMapping, GeneratedStatement, StatementLineItem,
    IFRSLink, IFRSLineItemMaster, AdjustmentJournal, AdjustmentJournalLine, AdjustmentReconciliationDecision,
)


def _session() -> Session:
    engine = create_engine("sqlite:///:memory:")
    for model in _TABLES:
        model.__table__.create(engine)
    return sessionmaker(bind=engine)()


def _seed_accounts(db: Session) -> None:
    for code, name, acct_type in [
        ("1001", "Cash at bank", "Asset"),
        ("1100", "Accounts receivable", "Asset"),
        ("3001", "Accounts payable", "Liability"),
        ("4000", "Share capital", "Equity"),
        ("6000", "Sales revenue", "Income"),
        ("7000", "Office rent expense", "Expense"),
    ]:
        db.add(UAEAccount(tenant_id=TENANT, company_id=COMPANY, code=code, name=name, account_type=acct_type))
    db.commit()


def _post(db: Session, entry_date: date, lines: list[dict]) -> UAEJournalEntry:
    je = create_journal_entry(
        TENANT, entry_date, "Synthetic test entry", lines,
        source="manual", company_id=COMPANY, db=db, auto_post=False,
    )
    return post_journal_entry(je, db)


def _post_ap_ar_and_je_activity(db: Session, entry_date: date) -> None:
    """Stands in for AP invoice posting, AR invoice posting and a manual
    JE -- all three ultimately call create_journal_entry/post_journal_entry,
    which is exactly what's exercised here."""
    # AP: rent bill posted (Dr expense, Cr payable)
    _post(db, entry_date, [
        {"account_code": "7000", "account_name": "Office rent expense", "debit": 5000, "credit": 0},
        {"account_code": "3001", "account_name": "Accounts payable", "debit": 0, "credit": 5000},
    ])
    # AR: sales invoice posted (Dr receivable, Cr revenue)
    _post(db, entry_date, [
        {"account_code": "1100", "account_name": "Accounts receivable", "debit": 12000, "credit": 0},
        {"account_code": "6000", "account_name": "Sales revenue", "debit": 0, "credit": 12000},
    ])
    # Bank settlement of the AP bill (Dr payable, Cr cash)
    _post(db, entry_date, [
        {"account_code": "3001", "account_name": "Accounts payable", "debit": 5000, "credit": 0},
        {"account_code": "1001", "account_name": "Cash at bank", "debit": 0, "credit": 5000},
    ])
    # Opening equity (manual JE)
    _post(db, entry_date, [
        {"account_code": "1001", "account_name": "Cash at bank", "debit": 20000, "credit": 0},
        {"account_code": "4000", "account_name": "Share capital", "debit": 0, "credit": 20000},
    ])


# ── the flow itself: posted GL -> internal TB -> IFRS pipeline ─────────────────


def test_posted_ap_ar_je_activity_reconciles_into_internal_gl_trial_balance():
    db = _session()
    _seed_accounts(db)
    entry_date = date(2025, 6, 15)
    _post_ap_ar_and_je_activity(db, entry_date)

    result = build_internal_gl_trial_balance(db, TENANT, COMPANY, entry_date, "AED")
    assert result["reconciliation_passed"] is True
    assert result["is_balanced"] is True
    assert result["total_debit"] == result["total_credit"]

    by_code = {a["account_code"]: a for a in result["accounts"]}
    # Cash: +20000 (equity) - 5000 (AP settlement) = 15000
    assert by_code["1001"]["natural_balance"] == "15000.00"
    assert by_code["1100"]["natural_balance"] == "12000.00"
    assert by_code["6000"]["natural_balance"] == "12000.00"
    assert by_code["7000"]["natural_balance"] == "5000.00"
    assert by_code["4000"]["natural_balance"] == "20000.00"
    # AP bill (5000) fully settled -> net zero on 3001, but the account
    # still appears (two offsetting postings, not absence of activity).
    assert by_code["3001"]["natural_balance"] == "0.00"


def test_internal_gl_trial_balance_feeds_the_ifrs_pipeline_end_to_end():
    """The actual gap this closes: the reconciled internal-GL balances
    become a real ifrs_statement.TrialBalance row, through the same
    _persist_trial_balance_from_df Tally/Zoho use -- no separate engine."""
    from app.api.routes.erp_integration import _apply_tally_prefill, _persist_trial_balance_from_df

    db = _session()
    _seed_accounts(db)
    entry_date = date(2025, 6, 15)
    _post_ap_ar_and_je_activity(db, entry_date)

    tb_result = build_internal_gl_trial_balance(db, TENANT, COMPANY, entry_date, "AED")
    df = format_internal_gl_for_ifrs(tb_result)
    assert set(df.columns) >= {"gl_code", "gl_description", "debit", "credit", "net_amount", "mapping_source"}
    assert (df["mapping_source"] == "needs_ai").all()  # never invents a mapping

    tb, revision_diff = _persist_trial_balance_from_df(
        db, TENANT, "Acme LLC (Internal GL)", date(2025, 6, 1), date(2025, 6, 30), "AED", df, "internal_gl_tb_1.json",
    )
    assert revision_diff is None  # first pull for this period
    lines = db.query(TrialBalanceLine).filter(TrialBalanceLine.trial_balance_id == tb.id).all()
    assert len(lines) == len(df)
    assert {l.gl_code for l in lines} == set(df["gl_code"])

    total_dr = sum(l.debit_amount for l in lines)
    total_cr = sum(l.credit_amount for l in lines)
    assert round(total_dr, 2) == round(total_cr, 2)  # no double counting introduced in persistence

    auto_mapped = _apply_tally_prefill(db, TENANT, tb, lines, df)
    assert auto_mapped == 0  # every row needs_ai -- nothing silently auto-mapped


def test_repeated_internal_gl_pull_links_as_a_revision_not_a_duplicate_ledger():
    """A second pull after more GL activity must link as a Phase 3 revision
    of the first, not create an unrelated second ledger for the same
    period."""
    from app.api.routes.erp_integration import _persist_trial_balance_from_df

    db = _session()
    _seed_accounts(db)
    entry_date = date(2025, 6, 15)
    _post_ap_ar_and_je_activity(db, entry_date)

    tb_result_1 = build_internal_gl_trial_balance(db, TENANT, COMPANY, entry_date, "AED")
    df1 = format_internal_gl_for_ifrs(tb_result_1)
    tb1, diff1 = _persist_trial_balance_from_df(
        db, TENANT, "Acme LLC (Internal GL)", date(2025, 6, 1), date(2025, 6, 30), "AED", df1, "pull_1.json",
    )
    assert diff1 is None

    # More activity posted later in the same period.
    _post(db, date(2025, 6, 20), [
        {"account_code": "7000", "account_name": "Office rent expense", "debit": 1000, "credit": 0},
        {"account_code": "1001", "account_name": "Cash at bank", "debit": 0, "credit": 1000},
    ])

    tb_result_2 = build_internal_gl_trial_balance(db, TENANT, COMPANY, date(2025, 6, 20), "AED")
    df2 = format_internal_gl_for_ifrs(tb_result_2)
    tb2, diff2 = _persist_trial_balance_from_df(
        db, TENANT, "Acme LLC (Internal GL)", date(2025, 6, 1), date(2025, 6, 30), "AED", df2, "pull_2.json",
    )
    assert diff2 is not None
    assert diff2["revises_trial_balance_id"] == tb1.id
    changed_codes = {c["gl_code"] if isinstance(c, dict) else c for c in diff2["changed_accounts"]}
    assert "1001" in changed_codes
    assert "7000" in changed_codes


def test_internal_gl_source_never_mixes_with_a_same_named_manual_upload():
    """Guards the exact requirement: 'no duplicate ledger, double counting
    or mixing of uploaded TB and live GL sources.' A manually uploaded TB
    for 'Acme LLC' and an internal-GL pull for the same company and period
    must not be linked as revisions of each other -- the route always
    suffixes the internal-GL company_name, so they never collide."""
    from app.api.routes.erp_integration import _persist_trial_balance_from_df

    db = _session()
    _seed_accounts(db)

    manual_df = pd.DataFrame([
        {"gl_code": "1001", "gl_description": "Cash at bank", "debit": 999999, "credit": 0},
    ])
    manual_tb, manual_diff = _persist_trial_balance_from_df(
        db, TENANT, "Acme LLC", date(2025, 6, 1), date(2025, 6, 30), "AED", manual_df, "manual_upload.xlsx",
    )
    assert manual_diff is None

    entry_date = date(2025, 6, 15)
    _post_ap_ar_and_je_activity(db, entry_date)
    tb_result = build_internal_gl_trial_balance(db, TENANT, COMPANY, entry_date, "AED")
    df = format_internal_gl_for_ifrs(tb_result)
    internal_tb, internal_diff = _persist_trial_balance_from_df(
        db, TENANT, "Acme LLC (Internal GL)", date(2025, 6, 1), date(2025, 6, 30), "AED", df, "internal_gl.json",
    )

    assert internal_diff is None  # not linked as a revision of the manual upload
    assert internal_tb.id != manual_tb.id
    manual_lines = db.query(TrialBalanceLine).filter(TrialBalanceLine.trial_balance_id == manual_tb.id).all()
    internal_lines = db.query(TrialBalanceLine).filter(TrialBalanceLine.trial_balance_id == internal_tb.id).all()
    assert len(manual_lines) == 1
    assert manual_lines[0].debit_amount == 999999  # untouched by the internal-GL pull
    assert len(internal_lines) == len(df)


def test_unreconciled_internal_gl_is_never_persisted_into_ifrs_pipeline():
    """An unbalanced/unreconciled internal GL state must be rejected before
    it ever reaches _persist_trial_balance_from_df -- never generate a
    trial balance (and downstream statements) from data that doesn't even
    arithmetically balance."""
    db = _session()
    _seed_accounts(db)
    entry_date = date(2025, 6, 15)
    # A posted line referencing an account code with no chart-of-accounts
    # entry -- triggers "missing_account_mapping", a company-blocking code.
    je = create_journal_entry(
        TENANT, entry_date, "Bad entry", [
            {"account_code": "1001", "account_name": "Cash at bank", "debit": 100, "credit": 0},
            {"account_code": "9999", "account_name": "Unmapped account", "debit": 0, "credit": 100},
        ],
        source="manual", company_id=COMPANY, db=db, auto_post=False,
    )
    post_journal_entry(je, db)

    with pytest.raises(InternalGLNotReconciledError):
        build_internal_gl_trial_balance(db, TENANT, COMPANY, entry_date, "AED")

    assert db.query(TrialBalance).count() == 0


def test_period_from_dates_uses_the_period_containing_period_end():
    assert period_from_dates(date(2025, 4, 1), date(2025, 6, 30)) == "2025-06"
