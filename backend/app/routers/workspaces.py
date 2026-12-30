"""Workspace management API — CRUD, dashboard, members, seed."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.supabase import get_supabase
from app.middleware.auth import get_current_user, require_role
from app.middleware.workspace import WorkspaceContext, validate_workspace, require_workspace_role
from app.models.users import User, UserRole
from app.models.workspace import Workspace, WorkspaceMember, WorkspaceRole, WorkspaceVATSettings
from app.services.ap_company_sync import sync_ap_company_for_workspace, upsert_ap_company_rds
from app.services.workspace_service import (
    add_workspace_member,
    create_workspace,
    get_workspace_dashboard,
    list_user_workspaces,
    seed_abc_trading_workspace,
)

router = APIRouter(prefix="/api/workspaces", tags=["Workspaces"])
logger = logging.getLogger(__name__)


class WorkspaceCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=256)
    legal_entity_name: str = Field(..., min_length=1, max_length=256)
    trn_number: str | None = None
    country: str = "UAE"
    currency: str = "AED"
    fiscal_year_start_month: int = Field(default=1, ge=1, le=12)
    fiscal_year_end_month: int = Field(default=12, ge=1, le=12)
    industry: str | None = None


class WorkspaceUpdate(BaseModel):
    name: str | None = None
    legal_entity_name: str | None = None
    trn_number: str | None = None
    country: str | None = None
    currency: str | None = None
    fiscal_year_start_month: int | None = Field(default=None, ge=1, le=12)
    fiscal_year_end_month: int | None = Field(default=None, ge=1, le=12)
    industry: str | None = None


class MemberAdd(BaseModel):
    user_id: str
    role: str = "accountant"


class ApInvoiceLineItem(BaseModel):
    description: str | None = None
    quantity: float | None = None
    unit_price: float | None = None
    total: float | None = None


class ApInvoiceSaveBody(BaseModel):
    """A single AP invoice row (as the Upload Invoice scan-review screen builds it) plus
    its line items. Inserted here, via the service role, so the browser never needs its
    own Supabase Auth session / RLS membership for this write.
    """
    company_id: str
    row: dict[str, Any]
    line_items: list[ApInvoiceLineItem] = Field(default_factory=list)


class SyncApCompanyBody(BaseModel):
    """Optional Supabase auth user — ensures company_members so invoice inserts pass RLS.

    When finreport_company_id is set, upserts that exact AP company (1:1 with the
    banner company). Workspace-only sync is wrong when a workspace has multiple companies.
    """
    supabase_user_id: str | None = None
    email: str | None = None
    name: str | None = None
    finreport_company_id: str | None = None
    company_name: str | None = None


@router.get("")
def list_workspaces(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    is_super = str(user.role) in (UserRole.super_admin.value, UserRole.super_admin)
    workspaces = list_user_workspaces(db, user.id, is_super_admin=is_super)
    return {"workspaces": workspaces, "count": len(workspaces)}


@router.post("")
def create_new_workspace(
    body: WorkspaceCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    ws = create_workspace(
        db,
        name=body.name,
        legal_entity_name=body.legal_entity_name,
        trn_number=body.trn_number,
        country=body.country,
        currency=body.currency,
        fiscal_year_start_month=body.fiscal_year_start_month,
        fiscal_year_end_month=body.fiscal_year_end_month,
        industry=body.industry,
        owner_user_id=user.id,
    )
    ap_company = sync_ap_company_for_workspace(ws)
    payload: dict[str, Any] = {"workspace": _detail(ws, db), "message": "Workspace created with UAE Chart of Accounts"}
    if ap_company:
        payload["ap_company_id"] = ap_company.get("id")
    return payload


@router.post("/demo/gnanova-finance")
def create_demo_company(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Create (once) the caller's own labelled demo workspace, "Gnanova Finance Demo LLC (DEMO)".

    Always a NEW workspace owned by the caller — never writes into an existing one, so it does not
    relax the production demo-seed guard (which protects pre-existing/real workspaces).
    Idempotent: calling again returns the existing demo without writing.
    """
    from app.services.demo_company_seed_service import DemoSeedError, seed_demo_company

    try:
        result = seed_demo_company(db, owner_user_id=str(user.id))
    except DemoSeedError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return result


@router.delete("/demo/gnanova-finance")
def delete_demo_company(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Delete the caller's own demo workspace (only a workspace carrying the DEMO label)."""
    from app.services.demo_company_seed_service import DemoSeedError, delete_demo_workspace

    try:
        return delete_demo_workspace(db, owner_user_id=str(user.id))
    except DemoSeedError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/{workspace_id}")
def get_workspace(
    workspace_id: str,
    ctx: WorkspaceContext = Depends(validate_workspace),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if ctx.workspace_id != workspace_id:
        raise HTTPException(status_code=403, detail="Workspace mismatch")
    return {"workspace": _detail(ctx.workspace, db)}


@router.patch("/{workspace_id}")
def update_workspace(
    workspace_id: str,
    body: WorkspaceUpdate,
    ctx: WorkspaceContext = Depends(require_workspace_role(WorkspaceRole.owner, WorkspaceRole.finance_manager)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if ctx.workspace_id != workspace_id:
        raise HTTPException(status_code=403, detail="Workspace mismatch")
    ws = ctx.workspace
    for field, attr in [
        ("name", "name"), ("legal_entity_name", "legal_entity_name"), ("trn_number", "trn_number"),
        ("country", "country"), ("currency", "currency"), ("industry", "industry"),
        ("fiscal_year_start_month", "fiscal_year_start_month"), ("fiscal_year_end_month", "fiscal_year_end_month"),
    ]:
        val = getattr(body, field)
        if val is not None:
            setattr(ws, attr, val)
    db.commit()
    db.refresh(ws)
    return {"workspace": _detail(ws, db)}


@router.delete("/{workspace_id}")
def delete_workspace(
    workspace_id: str,
    ctx: WorkspaceContext = Depends(require_workspace_role(WorkspaceRole.owner)),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    if ctx.workspace_id != workspace_id:
        raise HTTPException(status_code=403, detail="Workspace mismatch")
    ctx.workspace.is_active = False
    db.commit()
    return {"message": "Workspace deactivated"}


@router.post("/{workspace_id}/sync-ap-company")
def sync_ap_company(
    workspace_id: str,
    body: SyncApCompanyBody | None = None,
    ctx: WorkspaceContext = Depends(validate_workspace),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Link this workspace to a Supabase AP companies row (service role).

    Pass supabase_user_id so the browser user is added to company_members
    (required for invoices RLS on Excel / PDF uploads).
    """
    if ctx.workspace_id != workspace_id:
        raise HTTPException(status_code=403, detail="Workspace mismatch")
    payload = body or SyncApCompanyBody()
    sb_uid = (payload.supabase_user_id or "").strip() or None
    fin_cid = (payload.finreport_company_id or "").strip() or None
    if fin_cid:
        from app.services.ap_company_sync import sync_ap_company_for_profile

        company = sync_ap_company_for_profile(
            ctx.workspace,
            company_id=fin_cid,
            company_name=(payload.company_name or "").strip() or None,
            supabase_user_id=sb_uid,
            user_email=(payload.email or user.email or None),
            user_name=(payload.name or user.name or None),
        )
    else:
        company = sync_ap_company_for_workspace(
            ctx.workspace,
            supabase_user_id=sb_uid,
            user_email=(payload.email or user.email or None),
            user_name=(payload.name or user.name or None),
        )
    if not company:
        raise HTTPException(
            status_code=503,
            detail="Could not sync AP company. Check SUPABASE_URL/SUPABASE_KEY and run migrations/003_companies_workspace_id.sql",
        )
    upsert_ap_company_rds(db, ctx.workspace, company)
    return {
        "company": company,
        "company_id": company.get("id"),
        "membership_ensured": bool(sb_uid),
    }

@router.post("/{workspace_id}/ap-invoices")
def save_ap_invoice(
    workspace_id: str,
    body: ApInvoiceSaveBody,
    ctx: WorkspaceContext = Depends(validate_workspace),
) -> dict[str, Any]:
    """Insert one AP invoice (+ line items) via the service role.

    Bypasses the invoices RLS policy, which requires a live Supabase Auth
    session in the browser (auth.uid() -> company_members). RBAC auth here
    (validate_workspace) already proves the caller belongs to this workspace;
    the service role has no RLS of its own, so this endpoint additionally
    checks company_id actually belongs to that workspace below, rather than
    trusting whatever the client sends.
    """
    if ctx.workspace_id != workspace_id:
        raise HTTPException(status_code=403, detail="Workspace mismatch")
    company_id = (body.company_id or "").strip()
    if not company_id:
        raise HTTPException(status_code=400, detail="company_id is required")

    row = dict(body.row)
    row["company_id"] = company_id
    invoice_number = str(row.get("invoice_number") or "").strip()

    try:
        sb = get_supabase()
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    company_check = (
        sb.table("companies").select("id, workspace_id").eq("id", company_id).limit(1).execute()
    )
    if not company_check.data:
        raise HTTPException(status_code=404, detail="Company not found")
    if company_check.data[0].get("workspace_id") not in (None, workspace_id):
        raise HTTPException(status_code=403, detail="Company does not belong to this workspace")

    if invoice_number:
        existing = (
            sb.table("invoices")
            .select("id, invoice_number")
            .eq("invoice_number", invoice_number)
            .eq("company_id", company_id)
            .limit(1)
            .execute()
        )
        if existing.data:
            raise HTTPException(
                status_code=409,
                detail=f"Invoice {invoice_number} already exists. Check your Invoice List.",
            )

    try:
        inserted = sb.table("invoices").insert(row).execute()
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Invoice insert failed: {exc}") from exc
    if not inserted.data:
        raise HTTPException(status_code=502, detail="Invoice insert returned no row")
    invoice_id = inserted.data[0]["id"]

    line_rows = [
        {
            "invoice_id": invoice_id,
            "description": li.description,
            "quantity": li.quantity,
            "unit_price": li.unit_price,
            "total": li.total,
        }
        for li in body.line_items
    ]
    if line_rows:
        try:
            sb.table("invoice_line_items").insert(line_rows).execute()
        except Exception as exc:
            logger.warning("Line items insert warning for invoice %s: %s", invoice_id, exc)

    return {"id": invoice_id}


@router.get("/{workspace_id}/dashboard")
def workspace_dashboard(
    workspace_id: str,
    ctx: WorkspaceContext = Depends(validate_workspace),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if ctx.workspace_id != workspace_id:
        raise HTTPException(status_code=403, detail="Workspace mismatch")
    return get_workspace_dashboard(db, workspace_id)


@router.get("/{workspace_id}/users")
def list_workspace_users(
    workspace_id: str,
    ctx: WorkspaceContext = Depends(validate_workspace),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if ctx.workspace_id != workspace_id:
        raise HTTPException(status_code=403, detail="Workspace mismatch")
    rows = (
        db.query(WorkspaceMember, User)
        .join(User, User.id == WorkspaceMember.user_id)
        .filter(WorkspaceMember.workspace_id == workspace_id)
        .all()
    )
    return {
        "members": [
            {
                "id": m.id,
                "user_id": u.id,
                "name": u.name,
                "email": u.email,
                "role": m.role.value if m.role else None,
            }
            for m, u in rows
        ]
    }


@router.post("/{workspace_id}/users")
def add_user_to_workspace(
    workspace_id: str,
    body: MemberAdd,
    ctx: WorkspaceContext = Depends(require_workspace_role(WorkspaceRole.owner, WorkspaceRole.finance_manager)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if ctx.workspace_id != workspace_id:
        raise HTTPException(status_code=403, detail="Workspace mismatch")
    try:
        role = WorkspaceRole(body.role)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"Invalid role: {body.role}") from exc
    member = add_workspace_member(db, workspace_id, body.user_id, role)
    return {"member_id": member.id, "role": member.role.value}


@router.post("/seed/abc-trading")
def seed_abc_trading(
    db: Session = Depends(get_db),
    user: User = Depends(require_role(UserRole.super_admin, UserRole.cfo)),
) -> dict[str, Any]:
    try:
        ws = seed_abc_trading_workspace(db, user)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    return {
        "workspace_id": ws.id,
        "name": ws.name,
        "message": "ABC Trading LLC seeded with 20 vendors, 10 customers, 50 AP, 25 AR, 200 JEs, 20 FA, 100 bank txs",
    }


def _detail(ws: Workspace, db: Session) -> dict[str, Any]:
    vat = db.query(WorkspaceVATSettings).filter_by(workspace_id=ws.id).first()
    return {
        "id": ws.id,
        "name": ws.name,
        "legal_entity_name": ws.legal_entity_name,
        "trn_number": ws.trn_number,
        "country": ws.country,
        "currency": ws.currency,
        "fiscal_year_start_month": ws.fiscal_year_start_month,
        "fiscal_year_end_month": ws.fiscal_year_end_month,
        "industry": ws.industry,
        "is_active": ws.is_active,
        "vat_settings": {
            "entity_type": vat.entity_type if vat else "mainland",
            "vat_registered": vat.vat_registered if vat else True,
            "standard_rate": vat.standard_rate if vat else "5",
            "filing_frequency": vat.filing_frequency if vat else "quarterly",
        } if vat else None,
        "created_at": ws.created_at.isoformat() if ws.created_at else None,
    }
