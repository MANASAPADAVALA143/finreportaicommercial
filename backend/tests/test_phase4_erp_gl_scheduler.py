"""Phase 4 Step 2 — background scheduler for recurring Tally/Zoho GL sync.
Covers: fiscal-period computation, claim idempotency (duplicate-job
prevention), concurrent-execution protection, retry/backoff, and the
per-connection kill switch (auto_sync)."""
from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import Base
from app.models.ifrs_statement import ERPConnection, ErpConnectionStatus, ErpType
from app.services.erp_gl_scheduler_service import (
    claim_due_connections,
    current_fiscal_period,
    sync_one_connection,
)


def _session() -> Session:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine, tables=[ERPConnection.__table__])
    return sessionmaker(bind=engine)()


def _connection(db: Session, **overrides) -> ERPConnection:
    defaults = dict(
        tenant_id="co-1",
        erp_type=ErpType.tally,
        connection_name="Acme Tally",
        tally_host="localhost",
        tally_port=9000,
        tally_company_name="Acme Ltd",
        status=ErpConnectionStatus.connected,
        default_currency="INR",
        fiscal_year_start="April",
        auto_sync=False,
        sync_interval_minutes=60,
        sync_in_progress=False,
        sync_retry_count=0,
    )
    defaults.update(overrides)
    conn = ERPConnection(**defaults)
    db.add(conn)
    db.commit()
    db.refresh(conn)
    return conn


# ── fiscal period ──────────────────────────────────────────────────────────────


def test_fiscal_period_april_start_mid_year():
    start, end = current_fiscal_period("April", date(2025, 9, 15))
    assert start == date(2025, 4, 1)
    assert end == date(2026, 3, 31)


def test_fiscal_period_april_start_before_fiscal_year_begins():
    start, end = current_fiscal_period("April", date(2025, 2, 10))
    assert start == date(2024, 4, 1)
    assert end == date(2025, 3, 31)


def test_fiscal_period_calendar_year_default_for_unrecognised_name():
    start, end = current_fiscal_period("not a month", date(2025, 6, 1))
    assert start == date(2025, 1, 1)
    assert end == date(2025, 12, 31)


def test_fiscal_period_october_start():
    start, end = current_fiscal_period("October", date(2025, 11, 1))
    assert start == date(2025, 10, 1)
    assert end == date(2026, 9, 30)


# ── kill switches ──────────────────────────────────────────────────────────────


def test_connection_with_auto_sync_off_is_never_claimed():
    db = _session()
    _connection(db, auto_sync=False)
    assert claim_due_connections(db) == []


def test_connection_not_yet_due_is_not_claimed():
    db = _session()
    _connection(db, auto_sync=True, next_sync_at=datetime.utcnow() + timedelta(hours=1))
    assert claim_due_connections(db) == []


def test_connection_with_no_next_sync_at_is_claimed_immediately():
    db = _session()
    _connection(db, auto_sync=True, next_sync_at=None)
    claimed = claim_due_connections(db)
    assert len(claimed) == 1
    assert claimed[0].sync_in_progress is True


# ── duplicate-job / concurrent-execution protection ─────────────────────────────


def test_claiming_twice_only_returns_the_connection_once():
    """Simulates two scheduler ticks (or a tick racing a manual sync-now):
    the second claim call must see the connection as already in progress
    and skip it, not run it a second time."""
    db = _session()
    _connection(db, auto_sync=True)
    first = claim_due_connections(db)
    assert len(first) == 1
    second = claim_due_connections(db)
    assert second == []


def test_connection_already_in_progress_is_never_claimed():
    db = _session()
    _connection(db, auto_sync=True, sync_in_progress=True)
    assert claim_due_connections(db) == []


# ── success / failure rescheduling (retry + backoff) ────────────────────────────


@pytest.mark.anyio
async def test_sync_one_connection_success_reschedules_and_resets_retry_count(monkeypatch):
    db = _session()
    conn = _connection(db, auto_sync=True, sync_in_progress=True, sync_retry_count=2, sync_interval_minutes=30)

    def _fake_tally_import(body, tenant_id, db):
        return {"trial_balance_id": 42, "status": "success"}

    monkeypatch.setattr(
        "app.api.routes.erp_integration.tally_import_trial_balance", _fake_tally_import
    )
    result = await sync_one_connection(conn, db)
    assert result["status"] == "success"

    db.refresh(conn)
    assert conn.sync_in_progress is False
    assert conn.sync_retry_count == 0
    assert conn.last_sync_status == "success"
    assert conn.next_sync_at is not None
    assert conn.next_sync_at > datetime.utcnow()
    # Roughly 30 minutes out, not an exponential backoff value.
    assert conn.next_sync_at < datetime.utcnow() + timedelta(minutes=35)


@pytest.mark.anyio
async def test_sync_one_connection_failure_backs_off_and_releases_in_progress(monkeypatch):
    db = _session()
    conn = _connection(db, auto_sync=True, sync_in_progress=True, sync_retry_count=0, sync_interval_minutes=10)

    def _boom(body, tenant_id, db):
        raise RuntimeError("Tally not reachable")

    monkeypatch.setattr("app.api.routes.erp_integration.tally_import_trial_balance", _boom)
    result = await sync_one_connection(conn, db)
    assert result["status"] == "failed"

    db.refresh(conn)
    assert conn.sync_in_progress is False  # never left stuck "in progress" after a failure
    assert conn.sync_retry_count == 1
    assert conn.last_sync_status == "failed"
    assert "Tally not reachable" in conn.last_error
    # interval(10) * 2^1 = 20 minutes
    assert conn.next_sync_at > datetime.utcnow() + timedelta(minutes=15)
    assert conn.next_sync_at < datetime.utcnow() + timedelta(minutes=25)


@pytest.mark.anyio
async def test_repeated_failures_cap_backoff_at_maximum(monkeypatch):
    db = _session()
    conn = _connection(db, auto_sync=True, sync_in_progress=True, sync_retry_count=10, sync_interval_minutes=60)

    def _boom(body, tenant_id, db):
        raise RuntimeError("still down")

    monkeypatch.setattr("app.api.routes.erp_integration.tally_import_trial_balance", _boom)
    await sync_one_connection(conn, db)

    db.refresh(conn)
    # 60 * 2^11 would be enormous; must be capped.
    assert conn.next_sync_at <= datetime.utcnow() + timedelta(minutes=245)
