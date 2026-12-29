"""Month-end close checks 1 (trial balance) and 2 (journal entries posted)
used to require an uploaded file even for a tenant whose GL is already
live in UAEJournalEntry/UAEJournalLine. This wires both to the live GL
for the close period when no file was uploaded, falling back to the old
"nothing parsed" flag only when there is truly nothing (no upload, no
posted GL activity) to check."""
from __future__ import annotations

import os
import uuid
from datetime import date

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base
from app.models.month_end_close import CloseRun
from app.models.uae_accounting_full import UAEJournalEntry, UAEJournalLine
from app.services.month_end_close_engine import (
    live_journal_entries_from_gl,
    live_trial_balance_from_gl,
    run_all_checks,
)

TENANT = "aaaaaaaa-0000-4000-8000-000000000001"


@pytest.fixture()
def factory():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    tables = [t for t in Base.metadata.sorted_tables if t.name in {
        "close_runs", "uae_journal_entries", "uae_journal_lines",
    }]
    Base.metadata.create_all(engine, tables=tables)
    return sessionmaker(bind=engine)


def _post_je(factory, *, entry_date, status="posted") -> None:
    db = factory()
    je = UAEJournalEntry(id=str(uuid.uuid4()), tenant_id=TENANT, entry_number="JE-X", entry_date=entry_date,
                          period=entry_date.strftime("%Y-%m"), description="x", source="manual", status=status)
    db.add(je)
    db.flush()
    db.add(UAEJournalLine(id=str(uuid.uuid4()), journal_entry_id=je.id, account_code="1002",
                           account_name="Cash at Bank", debit=100.0, credit=0))
    db.add(UAEJournalLine(id=str(uuid.uuid4()), journal_entry_id=je.id, account_code="4000",
                           account_name="Revenue", debit=0, credit=100.0))
    db.commit()
    db.close()


def _close_run(**kw) -> CloseRun:
    defaults = dict(
        run_id="run-1", workspace_id=TENANT, entity_id="entity-1", period="2026-11", currency="AED",
        status="started", checks_json={}, snapshot_json={}, audit_trail=[],
    )
    defaults.update(kw)
    return CloseRun(**defaults)


def test_live_trial_balance_aggregates_posted_lines_by_account(factory):
    _post_je(factory, entry_date=date(2026, 11, 5))
    db = factory()
    tb = live_trial_balance_from_gl(db, TENANT, "2026-11")
    assert tb is not None
    by_code = {r["glCode"]: r for r in tb}
    assert by_code["1002"]["debit"] == 100.0
    assert by_code["4000"]["credit"] == 100.0
    db.close()


def test_live_trial_balance_excludes_unposted_and_other_periods(factory):
    _post_je(factory, entry_date=date(2026, 11, 5), status="draft")
    _post_je(factory, entry_date=date(2026, 10, 5))
    db = factory()
    assert live_trial_balance_from_gl(db, TENANT, "2026-11") is None
    db.close()


def test_live_journal_entries_returns_status_rows(factory):
    _post_je(factory, entry_date=date(2026, 11, 5), status="draft")
    db = factory()
    je_rows = live_journal_entries_from_gl(db, TENANT, "2026-11")
    assert je_rows == [{"status": "draft", "approved_by": ""}]
    db.close()


def test_no_tenant_or_unparseable_period_returns_none(factory):
    db = factory()
    assert live_trial_balance_from_gl(db, None, "2026-11") is None
    assert live_trial_balance_from_gl(db, TENANT, "whenever") is None
    db.close()


def test_run_all_checks_passes_check_1_and_2_from_live_gl_with_no_upload(factory):
    _post_je(factory, entry_date=date(2026, 11, 5))
    db = factory()
    run = _close_run()
    db.add(run)
    db.commit()
    db.refresh(run)

    run_all_checks(db, run)
    c1 = next(c for c in run.checks_json["items"] if c["id"] == "check_1")
    c2 = next(c for c in run.checks_json["items"] if c["id"] == "check_2")
    assert c1["status"] == "passed"
    assert c1["details"]["source"] == "live_gl"
    assert c2["status"] == "passed"
    assert c2["details"]["source"] == "live_gl"
    db.close()


def test_an_uploaded_trial_balance_takes_precedence_over_live_gl(factory):
    _post_je(factory, entry_date=date(2026, 11, 5))
    db = factory()
    run = _close_run(
        run_id="run-2",
        snapshot_json={"trial_balance": [{"glCode": "9999", "accountName": "Upload", "debit": 50.0, "credit": 50.0}]},
    )
    db.add(run)
    db.commit()
    db.refresh(run)

    run_all_checks(db, run)
    c1 = next(c for c in run.checks_json["items"] if c["id"] == "check_1")
    assert c1["details"]["source"] == "upload"
    assert c1["details"]["debit_total"] == 50.0
    db.close()


def test_no_upload_and_no_live_gl_still_flags_check_1_and_2(factory):
    db = factory()
    run = _close_run(run_id="run-3")
    db.add(run)
    db.commit()
    db.refresh(run)

    run_all_checks(db, run)
    c1 = next(c for c in run.checks_json["items"] if c["id"] == "check_1")
    c2 = next(c for c in run.checks_json["items"] if c["id"] == "check_2")
    assert c1["status"] == "flagged"
    assert c2["status"] == "flagged"
    db.close()
