"""A person's decision on a prepared action, and the one place where an approved action runs."""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.models.agent_framework import AgentApproval
from app.services.agent_framework import kill_switch
from app.services.agent_framework.actions import ACTIONS, payload_sha
from app.services.ai_close import controls as close_controls

logger = logging.getLogger(__name__)


class DecisionError(ValueError):
    """The decision could not be taken; nothing was executed."""


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(d: datetime) -> datetime:
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def expire_old(db: Session, workspace_id: str, company_id: str) -> None:
    db.execute(update(AgentApproval).where(
        AgentApproval.workspace_id == workspace_id, AgentApproval.company_id == company_id,
        AgentApproval.status == "pending", AgentApproval.expires_at <= _now()).values(status="expired"))
    db.commit()


def is_own_request(row: AgentApproval, *, user_email: str | None, user_id: str | None) -> bool:
    return bool(user_id and user_id == row.requested_by_user_id) or close_controls._same_person(user_email, row.requested_by)


def check_controls(db: Session, row: AgentApproval, *, user_email: str | None, user_id: str | None, role: str | None) -> None:
    """Segregation of duties always applies to agent actions and cannot be switched off. The company's
    existing manager limit applies too."""
    if not (user_email or user_id):
        raise DecisionError("Sign in to approve requests")
    if is_own_request(row, user_email=user_email, user_id=user_id):
        raise DecisionError("Segregation of duties: you requested this, so another approver must decide")
    c = close_controls.get(db, row.workspace_id, row.company_id)
    if c and c.manager_limit is not None and role not in close_controls.OWNER_ROLES and float(row.amount or 0) > c.manager_limit:
        raise DecisionError(f"Above your approval limit of {c.manager_limit:,.2f}: an owner must approve this")


def decide(db: Session, row: AgentApproval, *, approve: bool, note: str | None, user_email: str | None,
           user_id: str | None, role: str | None) -> dict[str, Any]:
    """Reject, or approve and run the business service. The claim is atomic, so an action runs at most once."""
    if approve:
        if kill_switch.halted(db):
            raise DecisionError(f"{kill_switch.MESSAGE}. Approved actions cannot run until they are restarted")
        check_controls(db, row, user_email=user_email, user_id=user_id, role=role)
    claimed = db.execute(
        update(AgentApproval)
        .where(AgentApproval.id == row.id, AgentApproval.status == "pending", AgentApproval.expires_at > _now())
        .values(status="executing" if approve else "rejected", decided_by=user_email or user_id or "unknown",
                decision_note=note, decided_at=_now())
        .execution_options(synchronize_session=False))
    db.commit()
    db.refresh(row)
    if claimed.rowcount != 1:
        raise DecisionError("This request has expired" if row.status == "pending" else f"This request is already {row.status}")
    if not approve:
        return {"status": "rejected"}

    action = ACTIONS.get(row.action_type)
    rid, ws, company, payload = row.id, row.workspace_id, row.company_id, dict(row.payload_json)
    actor = user_email or user_id or "approver"
    try:
        if action is None or payload_sha(row.action_type, payload) != row.payload_sha:
            raise ValueError("The stored request does not match what was prepared")
        result, status = action.execute(db, ws, company, payload, actor), "executed"
    except Exception as exc:  # noqa: BLE001 - the business service refused; keep the reason for the approver
        db.rollback()
        logger.warning("agent approval %s failed: %s", rid, type(exc).__name__)
        known = isinstance(exc, ValueError) or hasattr(exc, "message")
        result, status = {"error": str(getattr(exc, "message", exc))[:500] if known else "The action failed. Nothing was completed."}, "failed"
    db.execute(update(AgentApproval).where(AgentApproval.id == rid).values(status=status, result_json=result)
               .execution_options(synchronize_session=False))
    db.commit()
    db.refresh(row)
    return {"status": status, "result": result}
