"""
Phase 4 Step 2 — background scheduler for recurring live GL sync.

Shared between Tally and Zoho: both go through the same claim/run/
reschedule cycle and the same per-connection concurrency guard, calling
straight into the existing /erp/tally/import-tb and /erp/zoho/import-tb
route functions (which already do all the real work: pull, normalise,
link as a revision via _persist_trial_balance_from_df, carry mappings
forward, and gate auto-generation through try_auto_generate_revision).
This module adds no new financial-statement logic -- only scheduling.

Disabled by default at two levels:
  - Globally: app.scheduler.setup_erp_gl_scheduler only adds the
    recurring job if settings.ENABLE_ERP_GL_SCHEDULER is true.
  - Per connection: a connection is only ever picked up if its own
    auto_sync flag is true (set explicitly via PATCH .../schedule).
"""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.models.ifrs_statement import ERPConnection, ErpType

logger = logging.getLogger(__name__)

_MONTH_NAMES = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
    "july": 7, "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
}

MAX_BACKOFF_MINUTES = 240


def current_fiscal_period(fiscal_year_start: str, today: date) -> tuple[date, date]:
    """The reporting period a recurring sync should pull: the fiscal year
    (as configured on the connection) that `today` falls in. Defaults to a
    calendar year if fiscal_year_start isn't a recognised month name."""
    start_month = _MONTH_NAMES.get((fiscal_year_start or "").strip().lower(), 1)
    if today.month >= start_month:
        start_year = today.year
    else:
        start_year = today.year - 1
    period_start = date(start_year, start_month, 1)
    end_year = start_year + 1
    end_month = start_month - 1 or 12
    if end_month == 12 and start_month == 1:
        end_year = start_year
    # Last day of end_month in end_year
    if end_month == 12:
        period_end = date(end_year, 12, 31)
    else:
        period_end = date(end_year, end_month + 1, 1) - timedelta(days=1)
    return period_start, period_end


def claim_due_connections(db: Session, tenant_id: str | None = None) -> list[ERPConnection]:
    """Atomically claims every connection due for a recurring sync right
    now: auto_sync is on, nothing else is already running for it, and
    next_sync_at is unset or in the past. Claiming means setting
    sync_in_progress=True and committing immediately, before any network
    call -- so a second scheduler tick (or a concurrent manual sync-now
    request) sees it as already in progress and skips it rather than
    running the same connection twice."""
    from app.services.statement_generator import ensure_erp_schedule_columns, ensure_zoho_columns

    ensure_erp_schedule_columns(db)
    ensure_zoho_columns(db)
    now = datetime.utcnow()
    q = db.query(ERPConnection).filter(
        ERPConnection.auto_sync.is_(True),
        ERPConnection.sync_in_progress.is_(False),
    )
    if tenant_id is not None:
        q = q.filter(ERPConnection.tenant_id == tenant_id)
    candidates = q.all()
    claimed: list[ERPConnection] = []
    for conn in candidates:
        if conn.next_sync_at is not None and conn.next_sync_at > now:
            continue
        # Re-check and claim in one update, filtered on the same
        # not-in-progress condition, so two schedulers racing on this
        # connection can't both win: this is the duplicate-job and
        # concurrent-execution guard.
        updated = (
            db.query(ERPConnection)
            .filter(ERPConnection.id == conn.id, ERPConnection.sync_in_progress.is_(False))
            .update({ERPConnection.sync_in_progress: True}, synchronize_session=False)
        )
        db.commit()
        if updated:
            db.refresh(conn)
            claimed.append(conn)
    return claimed


async def sync_one_connection(conn: ERPConnection, db: Session) -> dict[str, Any]:
    """Runs one connection's recurring sync for its current fiscal period,
    then releases the in-progress claim and reschedules: on success,
    next_sync_at = now + sync_interval_minutes and the retry count resets;
    on failure, next_sync_at backs off exponentially (interval * 2^retries,
    capped) so a persistently broken connection doesn't hammer the source
    system or this backend every tick."""
    from app.api.routes.erp_integration import TallyImportRequest, ZohoImportRequest, tally_import_trial_balance, zoho_import_trial_balance

    period_start, period_end = current_fiscal_period(conn.fiscal_year_start, date.today())
    result: dict[str, Any]
    try:
        if conn.erp_type == ErpType.tally:
            result = tally_import_trial_balance(
                TallyImportRequest(
                    connection_id=conn.id, period_from=period_start.isoformat(), period_to=period_end.isoformat(),
                ),
                tenant_id=conn.tenant_id,
                db=db,
            )
        elif conn.erp_type == ErpType.zoho:
            result = await zoho_import_trial_balance(
                ZohoImportRequest(
                    connection_id=conn.id, period_from=period_start.isoformat(), period_to=period_end.isoformat(),
                ),
                tenant_id=conn.tenant_id,
                db=db,
            )
        else:
            raise ValueError(f"Scheduled sync not supported for erp_type={conn.erp_type}")

        conn = db.query(ERPConnection).filter(ERPConnection.id == conn.id).first()
        conn.last_sync_status = "success"
        conn.sync_retry_count = 0
        conn.next_sync_at = datetime.utcnow() + timedelta(minutes=max(1, conn.sync_interval_minutes or 60))
        conn.sync_in_progress = False
        db.add(conn)
        db.commit()
        return {"connection_id": conn.id, "status": "success", **result}
    except Exception as exc:
        logger.exception("Scheduled GL sync failed for connection_id=%s", conn.id)
        conn = db.query(ERPConnection).filter(ERPConnection.id == conn.id).first()
        if conn is not None:
            conn.last_sync_status = "failed"
            conn.last_error = str(exc)[:2000]
            conn.sync_retry_count = (conn.sync_retry_count or 0) + 1
            backoff_minutes = min(
                max(1, conn.sync_interval_minutes or 60) * (2 ** conn.sync_retry_count), MAX_BACKOFF_MINUTES
            )
            conn.next_sync_at = datetime.utcnow() + timedelta(minutes=backoff_minutes)
            conn.sync_in_progress = False
            db.add(conn)
            db.commit()
        return {"connection_id": conn.id if conn else None, "status": "failed", "error": str(exc)[:500]}


async def run_due_erp_gl_syncs(db: Session, tenant_id: str | None = None) -> dict[str, Any]:
    """The scheduler tick entry point: claims every due connection and
    syncs each one in turn (sequentially, not concurrently -- a second
    layer of concurrent-execution protection on top of the per-connection
    claim, and simpler to reason about than parallel DB writes)."""
    claimed = claim_due_connections(db, tenant_id=tenant_id)
    results = []
    for conn in claimed:
        results.append(await sync_one_connection(conn, db))
    return {"synced": len(results), "results": results}
