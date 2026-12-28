"""One switch that stops every finance agent in every workspace.

Two independent ways to stop, either is enough:
- AGENTS_HALTED=true on the server (needs a restart; works even if the database flag cannot be changed);
- a flag in the database, set by a platform admin in the Agent Centre or by SQL (takes effect at once).

It is checked when a run is requested (by a person, schedule, event or another agent), before every model
call and tool call of a run in progress, and before an approved action runs. Rejecting requests still works.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models.agent_framework import AgentConfig

GLOBAL = "*"  # no workspace, company or agent has this id, so the flag cannot clash with a real configuration
MESSAGE = "All agents are stopped by a platform admin"


def _env_halted() -> bool:
    # Anything other than a clear "no" stops the agents, so a typing mistake cannot leave them running.
    return os.getenv("AGENTS_HALTED", "").strip().lower() not in ("", "0", "false", "no", "off")


def _flag(db: Session):
    return db.query(AgentConfig).filter(AgentConfig.workspace_id == GLOBAL, AgentConfig.company_id == GLOBAL,
                                        AgentConfig.agent_key == GLOBAL)


def halted(db: Session) -> bool:
    if _env_halted():
        return True
    row = _flag(db).with_entities(AgentConfig.enabled).first()
    return row is not None and not row[0]


def status(db: Session) -> dict:
    row = _flag(db).first()
    return {"halted": halted(db), "by_server_setting": _env_halted(),
            "changed_by": row.updated_by if row else None, "changed_at": row.updated_at.isoformat() if row and row.updated_at else None}


def set_halted(db: Session, stop: bool, user: str | None) -> None:
    """The caller commits, together with its audit entry."""
    row = _flag(db).with_for_update().first()
    if row is None:
        row = AgentConfig(workspace_id=GLOBAL, company_id=GLOBAL, agent_key=GLOBAL)
        db.add(row)
    row.enabled, row.updated_by, row.updated_at = not stop, user, datetime.now(timezone.utc)
    db.flush()
