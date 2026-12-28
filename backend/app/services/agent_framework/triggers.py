"""Schedules and business events that start agents.

Each due time or event is claimed or keyed in the database, so several app instances start one run.
"""
from __future__ import annotations

import calendar
import logging
from datetime import datetime, timedelta, timezone
from typing import Callable
from zoneinfo import ZoneInfo

from sqlalchemy import inspect, update
from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.models.agent_framework import AgentTrigger
from app.services.agent_framework import engine

logger = logging.getLogger(__name__)

EVENTS = {
    "bank_statement_imported": "A bank statement is imported",
    "customer_receipt_posted": "A customer receipt is posted without an invoice",
}


def next_run(cadence: str, run_hour: int, run_day: int | None, tz: str, after: datetime) -> datetime:
    zone = ZoneInfo(tz)
    local = after.astimezone(zone)
    day = local.replace(hour=run_hour, minute=0, second=0, microsecond=0)
    if cadence == "daily":
        while day <= local:
            day += timedelta(days=1)
    elif cadence == "weekly":
        day += timedelta(days=(run_day - day.weekday()) % 7)
        if day <= local:
            day += timedelta(days=7)
    else:
        day = day.replace(day=run_day)
        if day <= local:
            y, m = (day.year + 1, 1) if day.month == 12 else (day.year, day.month + 1)
            day = day.replace(year=y, month=m, day=min(run_day, calendar.monthrange(y, m)[1]))
    return day.astimezone(timezone.utc)


def _start(db: Session, t: AgentTrigger, key: str, session_factory) -> int | None:
    tid = t.id
    try:
        ex, created = engine.create_execution(
            db, workspace_id=t.workspace_id, company_id=t.company_id, agent_key=t.agent_key, request=t.request_text,
            trigger=t.kind, trigger_id=tid, idempotency_key=key, user_email=t.created_by, user_id=t.created_by_user_id)
        eid, error = ex.id if created else None, None
    except engine.RunRefused as exc:
        eid, error = None, str(exc)
    db.execute(update(AgentTrigger).where(AgentTrigger.id == tid).values(last_run_at=datetime.now(timezone.utc), last_error=error)
               .execution_options(synchronize_session=False))
    db.commit()
    if eid:
        engine.dispatch(eid, session_factory)
    return eid


def ready(db: Session) -> bool:
    """False until migration 039 has been applied."""
    return inspect(db.get_bind()).has_table(AgentTrigger.__tablename__)


def run_due(session_factory: Callable[[], Session] = SessionLocal, now: datetime | None = None) -> list[int]:
    now = now or datetime.now(timezone.utc)
    db = session_factory()
    started = []
    try:
        if not ready(db):
            return []
        engine.recover_stale(db)
        due = db.query(AgentTrigger).filter(AgentTrigger.enabled.is_(True), AgentTrigger.kind == "schedule",
                                            AgentTrigger.next_run_at <= now).all()
        for t in due:
            was = t.next_run_at
            tid = t.id
            # A missed time runs once, not once per missed slot.
            claimed = db.execute(update(AgentTrigger).where(AgentTrigger.id == tid, AgentTrigger.enabled.is_(True), AgentTrigger.next_run_at == was)
                                 .values(next_run_at=next_run(t.cadence, t.run_hour, t.run_day, t.timezone, now))
                                 .execution_options(synchronize_session=False))
            db.commit()
            if claimed.rowcount == 1:
                eid = _start(db, t, f"schedule:{tid}:{was.isoformat()}", session_factory)
                started += [eid] if eid else []
        return started
    finally:
        db.close()


def emit(event_type: str, *, workspace_id: str, company_id: str | None, event_key: str,
         session_factory: Callable[[], Session] = SessionLocal) -> list[int]:
    """Start agents subscribed to a business event. Never raises: the business action has already succeeded."""
    if not company_id:
        return []
    try:
        db = session_factory()
        try:
            if not ready(db):
                return []
            rows = db.query(AgentTrigger).filter(
                AgentTrigger.workspace_id == workspace_id, AgentTrigger.company_id == company_id, AgentTrigger.kind == "event",
                AgentTrigger.event_type == event_type, AgentTrigger.enabled.is_(True)).all()
            return [e for t in rows if (e := _start(db, t, f"event:{t.id}:{event_key}"[:200], session_factory))]
        finally:
            db.close()
    except Exception:  # noqa: BLE001
        logger.exception("agent event %s could not be handled", event_type)
        return []
