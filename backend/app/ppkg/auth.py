"""PPKG access: FinReportAI sign-in, explicit workspace membership, explicit PPKG role.

Deliberately not `validate_workspace`: that one can fall back to another workspace, create one,
and lets super admins through. NAV data gets none of that.
"""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import Depends, Header, HTTPException
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.middleware.auth import get_current_user
from app.models.users import User
from app.models.workspace import Workspace, WorkspaceMember
from app.ppkg.models import MemberRole, PpkgRole


@dataclass
class Ctx:
    db: Session
    workspace_id: str
    user_id: str
    role: PpkgRole | None
    workspace_role: str

    def require(self, *roles: PpkgRole) -> None:
        if self.role not in roles:
            raise HTTPException(403, f"Requires PPKG role: {', '.join(r.value for r in roles)}")


def membership(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    x_workspace_id: str | None = Header(default=None, alias="X-Workspace-ID"),
) -> Ctx:
    """A member of the named workspace, with or without a PPKG role."""
    workspace_id = (x_workspace_id or "").strip()
    if not workspace_id:
        raise HTTPException(400, "X-Workspace-ID header is required")
    workspace = db.get(Workspace, workspace_id)
    member = db.query(WorkspaceMember).filter_by(workspace_id=workspace_id, user_id=user.id).first()
    if workspace is None or not workspace.is_active or member is None:
        raise HTTPException(403, "No access to this workspace")
    row = db.query(MemberRole).filter_by(workspace_id=workspace_id, user_id=str(user.id)).first()
    return Ctx(db=db, workspace_id=workspace_id, user_id=str(user.id), role=row.role if row else None,
               workspace_role=str(getattr(member.role, "value", member.role)))


def nav_member(ctx: Ctx = Depends(membership)) -> Ctx:
    if ctx.role is None:
        raise HTTPException(403, "You do not have access to PPKG in this workspace")
    return ctx
