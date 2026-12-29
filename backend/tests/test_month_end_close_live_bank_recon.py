"""Month-end close check_3 (bank reconciliation) used to be a keyword scan
over whatever bank-statement file happened to be uploaded with the close
run -- it never looked at the real reconciliation data. This wires it to
the live ReconWorkspace for the close period when one exists, falling
back to the old heuristic only when a tenant has no bank_recon workspace
for that period at all."""
from __future__ import annotations

import os

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

from datetime import date

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base
from app.models.bank_recon import ReconWorkspace, ReconWorkspaceStatus
from app.models.month_end_close import CloseRun
from app.services.month_end_close_engine import live_bank_reconciliation_status, run_all_checks

TENANT = "aaaaaaaa-0000-4000-8000-000000000001"


@pytest.fixture()
def factory():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    tables = [t for t in Base.metadata.sorted_tables if t.name in {
        "recon_workspaces", "close_runs", "uae_journal_entries", "uae_journal_lines",
    }]
    Base.metadata.create_all(engine, tables=tables)
    return sessionmaker(bind=engine)


def _ws(**kw) -> ReconWorkspace:
    defaults = dict(
        tenant_id=TENANT, workspace_name="Nov bank", period_start=date(2026, 11, 1), period_end=date(2026, 11, 30),
        currency="AED", variance=0, is_reconciled=True, status=ReconWorkspaceStatus.locked,
    )
    defaults.update(kw)
    return ReconWorkspace(**defaults)


def _close_run(**kw) -> CloseRun:
    defaults = dict(
        run_id="run-1", workspace_id=TENANT, entity_id="entity-1", period="2026-11", currency="AED",
        status="started", checks_json={}, snapshot_json={}, audit_trail=[],
    )
    defaults.update(kw)
    return CloseRun(**defaults)


def test_no_matching_workspace_returns_none(factory):
    db = factory()
    assert live_bank_reconciliation_status(db, TENANT, "2026-11") is None
    db.close()


def test_a_locked_zero_variance_workspace_is_reported(factory):
    db = factory()
    db.add(_ws())
    db.commit()
    out = live_bank_reconciliation_status(db, TENANT, "2026-11")
    assert out is not None
    assert out["workspace_count"] == 1
    assert out["unreconciled_count"] == 0
    assert out["not_locked_count"] == 0
    db.close()


def test_an_open_workspace_counts_as_not_locked(factory):
    db = factory()
    db.add(_ws(status=ReconWorkspaceStatus.open, is_reconciled=False))
    db.commit()
    out = live_bank_reconciliation_status(db, TENANT, "2026-11")
    assert out["not_locked_count"] == 1
    assert out["unreconciled_count"] == 1
    db.close()


def test_a_different_tenants_workspace_is_not_matched(factory):
    db = factory()
    db.add(_ws(tenant_id="other-tenant"))
    db.commit()
    assert live_bank_reconciliation_status(db, TENANT, "2026-11") is None
    db.close()


def test_an_unparseable_period_falls_back_to_none(factory):
    db = factory()
    db.add(_ws())
    db.commit()
    assert live_bank_reconciliation_status(db, TENANT, "Q4 FY26") is None
    db.close()


def test_run_all_checks_passes_check_3_from_live_data_with_no_bank_file(factory):
    db = factory()
    db.add(_ws())
    run = _close_run()
    db.add(run)
    db.commit()
    db.refresh(run)

    run_all_checks(db, run)
    check_3 = next(c for c in run.checks_json["items"] if c["id"] == "check_3")
    assert check_3["status"] == "passed"
    assert "live data from Bank Reconciliation" in check_3["result_summary"]
    db.close()


def test_run_all_checks_flags_check_3_when_live_workspace_is_unreconciled(factory):
    db = factory()
    db.add(_ws(status=ReconWorkspaceStatus.open, is_reconciled=False, variance=50))
    run = _close_run(run_id="run-2")
    db.add(run)
    db.commit()
    db.refresh(run)

    run_all_checks(db, run)
    check_3 = next(c for c in run.checks_json["items"] if c["id"] == "check_3")
    assert check_3["status"] == "flagged"
    db.close()


def test_run_all_checks_falls_back_to_heuristic_with_no_live_workspace(factory):
    db = factory()
    run = _close_run(run_id="run-3", snapshot_json={"bank_rows": [{"desc": "all clear"}]})
    db.add(run)
    db.commit()
    db.refresh(run)

    run_all_checks(db, run)
    check_3 = next(c for c in run.checks_json["items"] if c["id"] == "check_3")
    assert check_3["status"] == "passed"
    assert "heuristic" in check_3["result_summary"]
    db.close()
