"""
UAE Accounting Routes
======================
All endpoints under /api/uae/ — completely isolated from existing modules.

OAuth flows:
  GET  /api/uae/zoho/auth-url          → redirect URL for frontend button
  GET  /api/uae/zoho/callback           → handles Zoho redirect, saves tokens
  GET  /api/uae/qbo/auth-url            → redirect URL for frontend button
  GET  /api/uae/qbo/callback            → handles QBO redirect, saves tokens

Accounts:
  GET    /api/uae/connected-accounts    → list all connections for tenant
  DELETE /api/uae/connected-accounts/{id}

Sync:
  POST   /api/uae/sync-trial-balance    → sync TB from Zoho/QBO
  GET    /api/uae/trial-balances        → list synced TBs
  GET    /api/uae/trial-balances/{id}   → full TB with line items

IFRS pipeline:
  POST   /api/uae/trial-balances/{id}/generate-ifrs
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import os
import time
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.company_access import (
    require_company_access,
    require_invoice_access,
    resolve_workspace,
)
from app.core.config import settings
from app.core.database import get_db
from app.middleware.workspace import WorkspaceContext, require_workspace_role, validate_workspace
from app.models.workspace import WorkspaceRole
from app.models.uae_accounting import (
    AccountingSource,
    ConnectedAccount,
    UAETrialBalance,
    UAETrialBalanceLine,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/uae", tags=["UAE Accounting"])

# Frontend URL — where the browser is redirected after OAuth callback
FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:3006")


# ── Access helpers ────────────────────────────────────────────────────────────

_manage_connections = require_workspace_role(WorkspaceRole.owner, WorkspaceRole.finance_manager)
_write_accounting = require_workspace_role(
    WorkspaceRole.owner, WorkspaceRole.finance_manager, WorkspaceRole.accountant
)

OAUTH_STATE_TTL_SECONDS = 15 * 60


def _oauth_state_sig(payload: str) -> str:
    return hmac.new(settings.SECRET_KEY.encode(), payload.encode(), hashlib.sha256).hexdigest()


def _sign_oauth_state(workspace_id: str) -> str:
    """OAuth `state` that binds the callback to the workspace that started the flow."""
    payload = f"{workspace_id}.{int(time.time()) + OAUTH_STATE_TTL_SECONDS}"
    return f"{payload}.{_oauth_state_sig(payload)}"


def _verify_oauth_state(state: str) -> str | None:
    try:
        workspace_id, expires, sig = state.rsplit(".", 2)
        if int(expires) < time.time():
            return None
    except ValueError:
        return None
    if not hmac.compare_digest(sig, _oauth_state_sig(f"{workspace_id}.{expires}")):
        return None
    return workspace_id or None


# ══════════════════════════════════════════════════════════════════════════════
# ZOHO OAUTH
# ══════════════════════════════════════════════════════════════════════════════

@router.get("/zoho/auth-url", summary="Get Zoho Books OAuth URL")
async def zoho_auth_url(
    ctx: WorkspaceContext = Depends(_manage_connections),
) -> dict[str, str]:
    """Return the Zoho OAuth authorisation URL. Frontend opens this in the same window."""
    from app.services.zoho_connector import get_zoho_auth_url, ZOHO_CLIENT_ID

    if not ZOHO_CLIENT_ID:
        raise HTTPException(
            status_code=503,
            detail="Zoho is not configured. Add ZOHO_CLIENT_ID and ZOHO_CLIENT_SECRET to .env",
        )
    url = get_zoho_auth_url(state=_sign_oauth_state(ctx.workspace_id))
    return {"auth_url": url}


@router.get("/zoho/callback", summary="Zoho OAuth callback — saves tokens, redirects to frontend")
async def zoho_callback(
    code: str = Query(...),
    state: str = Query(default="default"),
    location: str | None = Query(default=None),
    db: Session = Depends(get_db),
):
    """
    Called by Zoho after user authorises. Exchanges code for tokens, fetches
    organisation list, saves ConnectedAccount, then redirects back to frontend.
    """
    from app.services.zoho_connector import (
        exchange_zoho_code,
        get_zoho_organisations,
        token_expires_at,
    )

    tenant_id = _verify_oauth_state(state)
    if not tenant_id:
        return RedirectResponse(url=f"{FRONTEND_URL}/uae-accounting?error=zoho_invalid_state")

    try:
        tokens = exchange_zoho_code(code)
    except Exception as exc:
        logger.exception("Zoho token exchange failed")
        return RedirectResponse(
            url=f"{FRONTEND_URL}/uae-accounting?error=zoho_token_failed&detail={exc}"
        )

    access_token = tokens.get("access_token", "")
    api_domain   = tokens.get("api_domain", "https://www.zohoapis.com")

    # Fetch organisations to get company name + ID
    orgs: list[dict[str, Any]] = []
    try:
        orgs = get_zoho_organisations(access_token, api_domain)
    except Exception as exc:
        logger.warning("Could not fetch Zoho orgs: %s", exc)

    first_org = orgs[0] if orgs else {}
    org_id    = first_org.get("organization_id", "")
    org_name  = first_org.get("name", "Zoho Books Organisation")
    currency  = first_org.get("currency_code", "AED")
    country   = first_org.get("country", "AE")

    # Check if this connection already exists (re-auth)
    existing = (
        db.query(ConnectedAccount)
        .filter(
            ConnectedAccount.tenant_id == tenant_id,
            ConnectedAccount.source == AccountingSource.zoho,
            ConnectedAccount.company_id_external == org_id,
        )
        .first()
    )

    if existing:
        existing.access_token   = access_token
        existing.refresh_token  = tokens.get("refresh_token", existing.refresh_token)
        existing.token_expires_at = token_expires_at(tokens.get("expires_in", 3600))
        existing.api_domain     = api_domain
        existing.is_active      = True
        existing.last_error     = None
        db.add(existing)
    else:
        account = ConnectedAccount(
            tenant_id=tenant_id,
            source=AccountingSource.zoho,
            company_name=org_name,
            company_id_external=org_id,
            currency_code=currency,
            country=country,
            access_token=access_token,
            refresh_token=tokens.get("refresh_token", ""),
            token_expires_at=token_expires_at(tokens.get("expires_in", 3600)),
            api_domain=api_domain,
            is_active=True,
            created_at=datetime.utcnow(),
        )
        db.add(account)

    db.commit()
    return RedirectResponse(url=f"{FRONTEND_URL}/uae-accounting?connected=zoho")


# ══════════════════════════════════════════════════════════════════════════════
# QBO OAUTH
# ══════════════════════════════════════════════════════════════════════════════

@router.get("/qbo/auth-url", summary="Get QuickBooks Online OAuth URL")
async def qbo_auth_url(
    ctx: WorkspaceContext = Depends(_manage_connections),
) -> dict[str, str]:
    """Return the QBO OAuth authorisation URL."""
    from app.services.qbo_connector import get_qbo_auth_url, QBO_CLIENT_ID

    if not QBO_CLIENT_ID:
        raise HTTPException(
            status_code=503,
            detail="QuickBooks is not configured. Add QBO_CLIENT_ID and QBO_CLIENT_SECRET to .env",
        )
    url = get_qbo_auth_url(state=_sign_oauth_state(ctx.workspace_id))
    return {"auth_url": url}


@router.get("/qbo/callback", summary="QBO OAuth callback — saves tokens, redirects to frontend")
async def qbo_callback(
    code: str = Query(...),
    state: str = Query(default="default"),
    realmId: str = Query(default=""),
    db: Session = Depends(get_db),
):
    """
    Called by QuickBooks after user authorises. Exchanges code for tokens,
    fetches company info, saves ConnectedAccount, redirects to frontend.
    """
    from app.services.qbo_connector import (
        exchange_qbo_code,
        get_qbo_company_info,
        token_expires_at,
    )

    tenant_id = _verify_oauth_state(state)
    if not tenant_id:
        return RedirectResponse(url=f"{FRONTEND_URL}/uae-accounting?error=qbo_invalid_state")

    try:
        tokens = exchange_qbo_code(code=code, realm_id=realmId)
    except Exception as exc:
        logger.exception("QBO token exchange failed")
        return RedirectResponse(
            url=f"{FRONTEND_URL}/uae-accounting?error=qbo_token_failed&detail={exc}"
        )

    access_token = tokens.get("access_token", "")

    # Fetch company name
    company_name = "QuickBooks Company"
    currency     = "USD"
    try:
        info = get_qbo_company_info(access_token, realmId)
        company_name = info.get("CompanyName", company_name)
        currency     = info.get("Country", {}).get("code", "USD") if isinstance(info.get("Country"), dict) else "USD"
    except Exception as exc:
        logger.warning("Could not fetch QBO company info: %s", exc)

    existing = (
        db.query(ConnectedAccount)
        .filter(
            ConnectedAccount.tenant_id == tenant_id,
            ConnectedAccount.source == AccountingSource.quickbooks,
            ConnectedAccount.company_id_external == realmId,
        )
        .first()
    )

    if existing:
        existing.access_token    = access_token
        existing.refresh_token   = tokens.get("refresh_token", existing.refresh_token)
        existing.token_expires_at = token_expires_at(tokens.get("expires_in", 3600))
        existing.is_active       = True
        existing.last_error      = None
        db.add(existing)
    else:
        account = ConnectedAccount(
            tenant_id=tenant_id,
            source=AccountingSource.quickbooks,
            company_name=company_name,
            company_id_external=realmId,
            currency_code=currency,
            access_token=access_token,
            refresh_token=tokens.get("refresh_token", ""),
            token_expires_at=token_expires_at(tokens.get("expires_in", 3600)),
            is_active=True,
            created_at=datetime.utcnow(),
        )
        db.add(account)

    db.commit()
    return RedirectResponse(url=f"{FRONTEND_URL}/uae-accounting?connected=qbo")


# ══════════════════════════════════════════════════════════════════════════════
# CONNECTED ACCOUNTS
# ══════════════════════════════════════════════════════════════════════════════

@router.get("/connected-accounts", summary="List all connected accounting sources")
async def list_connected_accounts(
    ctx: WorkspaceContext = Depends(validate_workspace),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    tenant_id = ctx.workspace_id
    accounts = (
        db.query(ConnectedAccount)
        .filter(ConnectedAccount.tenant_id == tenant_id, ConnectedAccount.is_active == True)
        .order_by(ConnectedAccount.created_at.desc())
        .all()
    )
    return {
        "accounts": [
            {
                "id": a.id,
                "source": a.source.value,
                "company_name": a.company_name,
                "company_id_external": a.company_id_external,
                "currency_code": a.currency_code,
                "is_active": a.is_active,
                "last_synced_at": a.last_synced_at.isoformat() if a.last_synced_at else None,
                "last_error": a.last_error,
                "created_at": a.created_at.isoformat() if a.created_at else None,
            }
            for a in accounts
        ],
        "count": len(accounts),
    }


@router.delete("/connected-accounts/{account_id}", summary="Disconnect an accounting source")
async def disconnect_account(
    account_id: int,
    ctx: WorkspaceContext = Depends(_manage_connections),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    tenant_id = ctx.workspace_id
    account = (
        db.query(ConnectedAccount)
        .filter(ConnectedAccount.id == account_id, ConnectedAccount.tenant_id == tenant_id)
        .first()
    )
    if not account:
        raise HTTPException(status_code=404, detail="Connected account not found")

    account.is_active     = False
    account.access_token  = None
    account.refresh_token = None
    db.commit()
    return {"ok": True, "disconnected": account_id}


# ══════════════════════════════════════════════════════════════════════════════
# SYNC
# ══════════════════════════════════════════════════════════════════════════════

class SyncRequest(BaseModel):
    connected_account_id: int = Field(..., description="ID from connected-accounts list")
    from_date: str = Field(..., description="YYYY-MM-DD", examples=["2024-01-01"])
    to_date:   str = Field(..., description="YYYY-MM-DD", examples=["2024-12-31"])


@router.post("/sync-trial-balance", summary="Sync trial balance from Zoho or QuickBooks")
async def sync_trial_balance(
    body: SyncRequest,
    ctx: WorkspaceContext = Depends(_write_accounting),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """
    Fetch trial balance from the connected accounting source and save to DB.
    Returns the new trial_balance_id plus summary stats.
    """
    tenant_id = ctx.workspace_id
    account = (
        db.query(ConnectedAccount)
        .filter(
            ConnectedAccount.id == body.connected_account_id,
            ConnectedAccount.tenant_id == tenant_id,
            ConnectedAccount.is_active == True,
        )
        .first()
    )
    if not account:
        raise HTTPException(status_code=404, detail="Connected account not found or inactive")

    try:
        from app.services.uae_tb_processor import sync_trial_balance as _sync
        tb = _sync(
            account=account,
            from_date=body.from_date,
            to_date=body.to_date,
            db=db,
        )
    except Exception as exc:
        account.last_error = str(exc)
        db.commit()
        logger.exception("TB sync failed for account %s", body.connected_account_id)
        raise HTTPException(status_code=502, detail=f"Sync failed: {exc}")

    return {
        "trial_balance_id": tb.id,
        "source": account.source.value,
        "company_name": account.company_name,
        "period_start": tb.period_start,
        "period_end": tb.period_end,
        "account_count": tb.account_count,
        "is_balanced": tb.is_balanced,
        "total_debits": float(tb.total_debits or 0),
        "total_credits": float(tb.total_credits or 0),
        "synced_at": tb.synced_at.isoformat(),
    }


# ══════════════════════════════════════════════════════════════════════════════
# TRIAL BALANCE QUERIES
# ══════════════════════════════════════════════════════════════════════════════

@router.get("/trial-balances", summary="List all synced trial balances")
async def list_trial_balances(
    ctx: WorkspaceContext = Depends(validate_workspace),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    tenant_id = ctx.workspace_id
    tbs = (
        db.query(UAETrialBalance)
        .filter(UAETrialBalance.tenant_id == tenant_id)
        .order_by(UAETrialBalance.synced_at.desc())
        .all()
    )
    return {
        "trial_balances": [
            {
                "id": tb.id,
                "source": tb.source.value,
                "company_name": tb.company_name,
                "period_start": tb.period_start,
                "period_end": tb.period_end,
                "currency": tb.currency,
                "account_count": tb.account_count,
                "is_balanced": tb.is_balanced,
                "ifrs_trial_balance_id": tb.ifrs_trial_balance_id,
                "synced_at": tb.synced_at.isoformat() if tb.synced_at else None,
            }
            for tb in tbs
        ],
        "count": len(tbs),
    }


@router.get("/trial-balances/{tb_id}", summary="Get full trial balance with line items")
async def get_trial_balance(
    tb_id: int,
    ctx: WorkspaceContext = Depends(validate_workspace),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    tenant_id = ctx.workspace_id
    tb = (
        db.query(UAETrialBalance)
        .filter(UAETrialBalance.id == tb_id, UAETrialBalance.tenant_id == tenant_id)
        .first()
    )
    if not tb:
        raise HTTPException(status_code=404, detail="Trial balance not found")

    # Group lines by account_type
    groups: dict[str, list[dict[str, Any]]] = {}
    for line in tb.lines:
        grp = line.account_type or "Other"
        groups.setdefault(grp, [])
        groups[grp].append({
            "id": line.id,
            "account_code": line.account_code,
            "account_name": line.account_name,
            "account_type": line.account_type,
            "debit": float(line.debit or 0),
            "credit": float(line.credit or 0),
            "net_balance": float(line.net_balance or 0),
        })

    return {
        "id": tb.id,
        "source": tb.source.value,
        "company_name": tb.company_name,
        "period_start": tb.period_start,
        "period_end": tb.period_end,
        "currency": tb.currency,
        "account_count": tb.account_count,
        "is_balanced": tb.is_balanced,
        "total_debits": float(tb.total_debits or 0),
        "total_credits": float(tb.total_credits or 0),
        "ifrs_trial_balance_id": tb.ifrs_trial_balance_id,
        "synced_at": tb.synced_at.isoformat() if tb.synced_at else None,
        "groups": groups,
        "lines": [
            {
                "id": l.id,
                "account_code": l.account_code,
                "account_name": l.account_name,
                "account_type": l.account_type,
                "debit": float(l.debit or 0),
                "credit": float(l.credit or 0),
                "net_balance": float(l.net_balance or 0),
            }
            for l in tb.lines
        ],
    }


# ══════════════════════════════════════════════════════════════════════════════
# GENERATE IFRS
# ══════════════════════════════════════════════════════════════════════════════

@router.post(
    "/trial-balances/{tb_id}/generate-ifrs",
    summary="Send UAE trial balance into IFRS Statement Generator",
)
async def generate_ifrs_from_uae_tb(
    tb_id: int,
    ctx: WorkspaceContext = Depends(_write_accounting),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """
    Convert a synced UAE trial balance into an IFRS TrialBalance record
    and trigger AI GL mapping. Returns the IFRS trial_balance_id so the
    frontend can redirect to /ifrs-statement with it pre-loaded.
    """
    tenant_id = ctx.workspace_id
    uae_tb = (
        db.query(UAETrialBalance)
        .filter(UAETrialBalance.id == tb_id, UAETrialBalance.tenant_id == tenant_id)
        .first()
    )
    if not uae_tb:
        raise HTTPException(status_code=404, detail="UAE trial balance not found")

    if not uae_tb.lines:
        raise HTTPException(status_code=422, detail="Trial balance has no lines — sync first")

    try:
        from app.services.uae_tb_processor import generate_ifrs_from_uae_tb as _gen
        ifrs_tb_id = _gen(uae_tb=uae_tb, db=db, tenant_id=tenant_id)
    except Exception as exc:
        logger.exception("generate_ifrs_from_uae_tb failed for tb_id=%s", tb_id)
        raise HTTPException(status_code=500, detail=f"IFRS generation failed: {exc}")

    return {
        "ok": True,
        "uae_trial_balance_id": tb_id,
        "ifrs_trial_balance_id": ifrs_tb_id,
        "redirect_to": f"/ifrs-statement?tb_id={ifrs_tb_id}",
        "message": "Trial balance sent to IFRS Generator. AI GL mapping started.",
    }


# ══════════════════════════════════════════════════════════════════════════════
# GULFTAX AP — VAT Classification + GL Posting
# ══════════════════════════════════════════════════════════════════════════════
#
# Supabase migration (commercial AP project — xuaaqonmaarldzklocax SQL editor):
#   ALTER TABLE invoices
#     ADD COLUMN IF NOT EXISTS je_posted BOOLEAN DEFAULT false,
#     ADD COLUMN IF NOT EXISTS je_reference VARCHAR(100);
#

class APClassifyRequest(BaseModel):
    """
    Sent by frontend when an AP invoice is ready for GulfTax classification.
    Mirrors the fields the frontend knows after AI extraction or manual entry.
    """
    invoice_number: str = Field(..., description="Invoice number from AP system")
    vendor_name:    str = Field(..., description="Supplier / vendor name")
    total_amount:   float = Field(..., gt=0, description="Invoice total in AED")
    invoice_date:   str   = Field(..., description="YYYY-MM-DD")
    description:    str   = Field(default="", description="Line item description or notes")
    entity_type:    str   = Field(default="mainland", description="mainland | free_zone | designated_zone")
    trn_number:     str   = Field(default="", description="Vendor TRN — empty = invalid")
    company_id:     str   = Field(default="default", description="Internal company identifier")


class APApproveRequest(BaseModel):
    invoice_number: str
    vendor_name:    str
    total_amount:   float
    vat_amount_aed: float = 0.0
    vat_treatment:  str = "standard_rated"
    decision:       str = "AUTO_APPROVE"  # AUTO_APPROVE | REVIEW_QUEUE | HARD_BLOCK
    risk_score:     float = 0.0
    invoice_date:   str    = ""
    notes:          str    = ""
    workspace_id:   str    = ""
    company_id:     str    = ""
    invoice_id:     str    = ""
    gl_code:        str    = "7140"
    blocked_input_vat: bool = False
    uploaded_by_email: str = ""
    due_date:       str    = ""


@router.post("/ap/classify-invoice", summary="Classify AP invoice with GulfTax AI")
async def ap_classify_invoice(
    body: APClassifyRequest,
    ctx: WorkspaceContext = Depends(validate_workspace),
) -> dict[str, Any]:
    """
    Pass an AP invoice through GulfTax AI to get:
    - UAE VAT treatment (standard_rated / zero_rated / exempt / out_of_scope)
    - VAT rate and amount
    - Art. 54 entertainment block check
    - Confidence score
    - Risk score (0–100) and decision (AUTO_APPROVE / REVIEW_QUEUE / HARD_BLOCK)

    HARD_BLOCK is triggered by: invalid TRN, Art.54 block, risk ≥ 70.
    """
    from app.services.gulftax_bridge import classify_invoice, ClassifyRequest

    # TRN validity: must be 15-digit numeric string
    trn_number  = body.trn_number.strip().replace(" ", "").replace("-", "")
    trn_valid   = bool(trn_number) and trn_number.isdigit() and len(trn_number) == 15

    description = body.description or f"AP Invoice from {body.vendor_name}"

    req = ClassifyRequest(
        company_id         = body.company_id,
        description        = description,
        amount_aed         = body.total_amount,
        vendor_or_customer = body.vendor_name,
        transaction_type   = "purchase",
        entity_type        = body.entity_type,
        invoice_number     = body.invoice_number,
        transaction_date   = body.invoice_date,
    )

    try:
        result = await classify_invoice(req, trn_valid=trn_valid)
    except Exception as exc:
        logger.error("GulfTax classify failed for invoice %s: %s", body.invoice_number, exc)
        raise HTTPException(
            status_code=502,
            detail=f"GulfTax AI is unreachable. Start GulfTax on port 8000. ({exc})",
        )

    return {
        "invoice_number": body.invoice_number,
        "vendor_name":    body.vendor_name,
        "total_amount":   body.total_amount,
        "trn_valid":      trn_valid,
        **result.to_dict(),
    }


def _authorize_invoice_write(
    db: Session,
    ctx: WorkspaceContext,
    invoice_ids: list[str],
    company_id: str,
    workspace_id: str,
) -> str:
    """Check write access to the invoices and any company the request names; return the workspace to post into."""
    owners = require_invoice_access(db, ctx, invoice_ids, "write") if invoice_ids else {}
    cid = (company_id or "").strip()
    if cid and cid not in set(owners.values()):
        require_company_access(db, ctx, cid, "write")
    return resolve_workspace(db, ctx, workspace_id)


@router.post("/ap-bridge/invoice-approved", summary="Alias: approve AP invoice and post JE to UAE GL")
async def ap_bridge_invoice_approved(
    body: APApproveRequest,
    ctx: WorkspaceContext = Depends(validate_workspace),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Compatibility alias for embedded AP approvals → UAE GL."""
    return await ap_approve_and_post(body, ctx=ctx, db=db)


@router.post("/ap/approve-and-post", summary="Approve classified invoice and post JE to UAE GL")
async def ap_approve_and_post(
    body: APApproveRequest,
    ctx: WorkspaceContext = Depends(validate_workspace),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Records approval and posts journal entries + GulfTax (idempotent)."""
    if not body.invoice_id.strip() and not body.company_id.strip():
        raise HTTPException(status_code=422, detail="invoice_id or company_id required")
    body.workspace_id = _authorize_invoice_write(
        db, ctx, [body.invoice_id] if body.invoice_id.strip() else [], body.company_id, body.workspace_id
    )
    tenant_id = ctx.workspace_id
    if body.decision == "HARD_BLOCK":
        raise HTTPException(
            status_code=422,
            detail="Invoice is HARD_BLOCKED by GulfTax — cannot post. Resolve TRN or VAT issue first.",
        )
    from app.services.ap_invoice_post_service import ApInvoicePostRequest, post_invoice_to_gl_and_tax

    payload = ApInvoicePostRequest(**body.model_dump())
    return post_invoice_to_gl_and_tax(payload, tenant_id=tenant_id, db=db)


class PostApprovedInvoiceIn(BaseModel):
    invoice_id: str = Field(..., description="Supabase AP invoice UUID")
    workspace_id: str = ""
    company_id: str = ""


@router.post("/ap/post-approved-invoice", summary="Post approved AP invoice to GL + GulfTax by invoice_id")
async def post_approved_invoice(
    body: PostApprovedInvoiceIn,
    ctx: WorkspaceContext = Depends(validate_workspace),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """
    Load invoice from Supabase, verify Approved status, post to uae_journal_entries + GulfTax.
    Idempotent — safe from every approval UI path (My Approvals, WhatsApp, auto-match, bulk).
    """
    from app.services.ap_invoice_post_service import (
        post_invoice_to_gl_and_tax,
        request_from_supabase_invoice,
        _fetch_supabase_invoice,
    )
    from app.services.gulftax_sync_service import POSTABLE_AP_STATUSES

    tenant_id = ctx.workspace_id
    body.workspace_id = _authorize_invoice_write(db, ctx, [body.invoice_id], body.company_id, body.workspace_id)
    inv = _fetch_supabase_invoice(body.invoice_id)
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found")

    status = (inv.get("status") or "").strip()
    if status not in POSTABLE_AP_STATUSES:
        raise HTTPException(
            status_code=422,
            detail=f"Invoice must be Approved before GL post (current: {status or 'unknown'})",
        )

    ws_id = body.workspace_id or tenant_id
    payload = request_from_supabase_invoice(inv, workspace_id=ws_id)
    if body.company_id:
        payload.company_id = body.company_id
    return post_invoice_to_gl_and_tax(payload, tenant_id=tenant_id, db=db)


class BulkApproveApIn(BaseModel):
    invoice_ids: list[str] = Field(..., min_length=1)
    company_id: str = ""
    workspace_id: str = ""


@router.post("/ap/bulk-approve", summary="Bulk approve AP invoices + sync GulfTax")
async def bulk_approve_ap_invoices_uae(
    body: BulkApproveApIn,
    ctx: WorkspaceContext = Depends(validate_workspace),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Approve many invoices then sync gulftax_transactions via shared helper."""
    from app.services.ap_invoice_post_service import bulk_approve_ap_invoices

    tenant_id = ctx.workspace_id
    ws = _authorize_invoice_write(db, ctx, body.invoice_ids, body.company_id, body.workspace_id)
    return bulk_approve_ap_invoices(
        invoice_ids=body.invoice_ids,
        tenant_id=ws or tenant_id,
        db=db,
        company_id=(body.company_id or "").strip(),
        workspace_id=ws or tenant_id,
    )


class SyncAfterExtractIn(BaseModel):
    invoice_id: str = Field(..., min_length=1)
    company_id: str = ""
    workspace_id: str = ""
    confidence: float | None = None


@router.post(
    "/ap/sync-after-extract",
    summary="After PDF/OCR save: auto-sync GulfTax when confidence >= 85%",
)
async def sync_ap_after_pdf_extract(
    body: SyncAfterExtractIn,
    ctx: WorkspaceContext = Depends(validate_workspace),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Call after PDF extraction saves an invoice. Does not change OCR logic."""
    from app.services.ap_invoice_post_service import maybe_sync_ap_invoice_after_pdf_extract

    workspace_id = _authorize_invoice_write(db, ctx, [body.invoice_id], body.company_id, body.workspace_id)
    return maybe_sync_ap_invoice_after_pdf_extract(
        invoice_id=body.invoice_id,
        company_id=(body.company_id or "").strip(),
        workspace_id=workspace_id,
        db=db,
        confidence_override=body.confidence,
    )


class BulkUpsertApIn(BaseModel):
    company_id: str = Field(..., min_length=1)
    invoices: list[dict[str, Any]] = Field(..., min_length=1)


@router.post("/ap/bulk-upsert", summary="Bulk upsert AP invoices (service role, bypasses RLS)")
async def bulk_upsert_ap_invoices(
    body: BulkUpsertApIn,
    ctx: WorkspaceContext = Depends(validate_workspace),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Excel / bulk import path — uses Supabase service role so browser RLS cannot block."""
    company_id = require_company_access(db, ctx, body.company_id, "write")
    from app.services.ap_bulk_invoice_service import bulk_upsert_invoices

    return bulk_upsert_invoices(company_id=company_id, rows=body.invoices)


class ListApInvoicesIn(BaseModel):
    company_id: str = Field(..., min_length=1)
    limit: int = Field(default=500, ge=1, le=2000)


@router.post("/ap/list-invoices", summary="List AP invoices (service role, bypasses RLS)")
async def list_ap_invoices(
    body: ListApInvoicesIn,
    ctx: WorkspaceContext = Depends(validate_workspace),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Invoice List path when browser Supabase session is missing (FinReport JWT only)."""
    company_id = require_company_access(db, ctx, body.company_id, "read")
    from app.services.ap_bulk_invoice_service import list_invoices_for_company

    return list_invoices_for_company(company_id=company_id, limit=body.limit)


class GetApInvoiceIn(BaseModel):
    company_id: str = Field(..., min_length=1)
    invoice_id: str = ""
    invoice_number: str = ""


@router.post("/ap/get-invoice", summary="Get one AP invoice by id or invoice_number (service role)")
async def get_ap_invoice(
    body: GetApInvoiceIn,
    ctx: WorkspaceContext = Depends(validate_workspace),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    company_id = require_company_access(db, ctx, body.company_id, "read")
    from app.services.ap_bulk_invoice_service import get_invoice_for_match

    return get_invoice_for_match(
        company_id=company_id,
        invoice_id=(body.invoice_id or "").strip() or None,
        invoice_number=(body.invoice_number or "").strip() or None,
    )


class PatchApInvoiceIn(BaseModel):
    company_id: str = Field(..., min_length=1)
    invoice_id: str = Field(..., min_length=1)
    fields: dict[str, Any] = Field(default_factory=dict)


@router.post("/ap/patch-invoice", summary="Patch AP invoice match fields (service role)")
async def patch_ap_invoice(
    body: PatchApInvoiceIn,
    ctx: WorkspaceContext = Depends(validate_workspace),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    company_id = require_company_access(db, ctx, body.company_id, "write")
    from app.services.ap_bulk_invoice_service import patch_invoice_for_match

    return patch_invoice_for_match(
        company_id=company_id,
        invoice_id=body.invoice_id.strip(),
        fields=body.fields or {},
    )


class ListApPosIn(BaseModel):
    company_id: str = Field(..., min_length=1)
    limit: int = Field(default=500, ge=1, le=2000)


@router.post("/ap/list-purchase-orders", summary="List purchase orders (service role)")
async def list_ap_purchase_orders(
    body: ListApPosIn,
    ctx: WorkspaceContext = Depends(validate_workspace),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    company_id = require_company_access(db, ctx, body.company_id, "read")
    from app.services.ap_bulk_invoice_service import list_purchase_orders_for_company

    return list_purchase_orders_for_company(company_id=company_id, limit=body.limit)


class BulkUpsertPosIn(BaseModel):
    company_id: str = Field(..., min_length=1)
    purchase_orders: list[dict[str, Any]] = Field(..., min_length=1)


@router.post("/ap/bulk-upsert-purchase-orders", summary="Bulk upsert POs (service role, bypasses RLS)")
async def bulk_upsert_ap_purchase_orders(
    body: BulkUpsertPosIn,
    ctx: WorkspaceContext = Depends(validate_workspace),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    company_id = require_company_access(db, ctx, body.company_id, "write")
    from app.services.ap_bulk_invoice_service import bulk_upsert_purchase_orders

    return bulk_upsert_purchase_orders(
        company_id=company_id,
        rows=body.purchase_orders,
    )


class EnsureWorkspacePosIn(BaseModel):
    company_id: str = Field(..., min_length=1)


@router.post("/ap/ensure-workspace-matches", summary="Copy sibling-workspace POs and relink GRNs")
async def ensure_workspace_ap_matches(
    body: EnsureWorkspacePosIn,
    ctx: WorkspaceContext = Depends(validate_workspace),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    company_id = require_company_access(db, ctx, body.company_id, "write")
    from app.services.ap_bulk_invoice_service import ensure_workspace_pos_and_relink_grns

    return ensure_workspace_pos_and_relink_grns(company_id=company_id)


class BulkUpsertGrnsIn(BaseModel):
    company_id: str = Field(..., min_length=1)
    goods_receipts: list[dict[str, Any]] = Field(..., min_length=1)


@router.post("/ap/bulk-upsert-goods-receipts", summary="Bulk upsert GRNs (service role, bypasses RLS)")
async def bulk_upsert_ap_goods_receipts(
    body: BulkUpsertGrnsIn,
    ctx: WorkspaceContext = Depends(validate_workspace),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    company_id = require_company_access(db, ctx, body.company_id, "write")
    from app.services.ap_bulk_invoice_service import bulk_upsert_goods_receipts

    return bulk_upsert_goods_receipts(
        company_id=company_id,
        rows=body.goods_receipts,
    )


class ListApGrnsIn(BaseModel):
    company_id: str = Field(..., min_length=1)
    po_id: str = ""
    limit: int = Field(default=500, ge=1, le=2000)


@router.post("/ap/list-goods-receipts", summary="List goods receipts (service role)")
async def list_ap_goods_receipts(
    body: ListApGrnsIn,
    ctx: WorkspaceContext = Depends(validate_workspace),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    company_id = require_company_access(db, ctx, body.company_id, "read")
    from app.services.ap_bulk_invoice_service import list_goods_receipts_for_company

    return list_goods_receipts_for_company(
        company_id=company_id,
        po_id=(body.po_id or "").strip() or None,
        limit=body.limit,
    )


class ApSettleIn(BaseModel):
    invoice_id: str = Field(..., description="Supabase AP invoice UUID")
    company_id: str
    workspace_id: str = ""
    amount: float | None = Field(None, description="Settlement amount; default = outstanding")
    payment_reference: str | None = None
    payment_date: str | None = Field(None, description="ISO date YYYY-MM-DD")
    idempotency_key: str | None = None
    bank_account_code: str | None = None


@router.post("/ap/settle-invoice", summary="Settle AP invoice (Dr 3001 / Cr bank) — Mark Paid gate")
async def settle_ap_invoice_route(
    body: ApSettleIn,
    ctx: WorkspaceContext = Depends(validate_workspace),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Fail-closed settlement JE. Caller may update Supabase Paid only after ok=true."""
    from datetime import date as _date

    from app.exceptions.period_control import PeriodControlError
    from app.services.ap_settlement_service import ApSettlementError, settle_ap_invoice

    tenant_id = ctx.workspace_id
    body.workspace_id = _authorize_invoice_write(
        db, ctx, [body.invoice_id], body.company_id, body.workspace_id
    )
    pay_date = None
    if body.payment_date:
        try:
            pay_date = _date.fromisoformat(body.payment_date[:10])
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="Invalid payment_date") from exc
    try:
        return settle_ap_invoice(
            db,
            tenant_id=body.workspace_id or tenant_id,
            company_id=body.company_id,
            invoice_id=body.invoice_id,
            amount=body.amount,
            payment_reference=body.payment_reference,
            payment_date=pay_date,
            idempotency_key=body.idempotency_key,
            bank_account_code=body.bank_account_code,
            actor=getattr(ctx, "user_email", None) or getattr(ctx, "email", None),
        )
    except PeriodControlError as exc:
        raise HTTPException(
            status_code=409,
            detail={"code": exc.payload.get("error", "PERIOD"), "message": str(exc)},
        ) from exc
    except ApSettlementError as exc:
        raise HTTPException(status_code=422, detail={"code": exc.code, "message": exc.message}) from exc


class MarkOpsPaymentIn(BaseModel):
    invoice_id: str = Field(..., description="Supabase AP invoice UUID")
    company_id: str
    workspace_id: str = ""
    payment_status: str = Field("paid", description="Ops status to sync: 'paid' or 'partial'")
    paid_at: str | None = Field(None, description="ISO datetime override; defaults to now")


@router.post(
    "/ap/mark-ops-payment-status",
    summary="H1 — Sync ops payment status to Supabase after a confirmed GL settlement",
)
async def mark_ops_payment_status(
    body: MarkOpsPaymentIn,
    ctx: WorkspaceContext = Depends(validate_workspace),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Gate: only syncs to Supabase when a posted AP_SETTLEMENT or ap_payment_run JE exists for
    this invoice in the GL.  Never updates Supabase directly by invoice id alone.

    Returns:
      - ok=true + sync result when GL evidence is present and Supabase updated.
      - ok=false + code="NO_GL_SETTLEMENT" when no posted JE exists (safe refusal).
      - ok=true + je_posted=true + ops_sync_pending=true when GL ok but Supabase fails.
    """
    from datetime import datetime as _dt

    from app.models.uae_accounting_full import UAEJournalEntry
    from app.services.ap_payment_run_service import (
        SupabaseSyncUpdateError,
        _mark_invoice_payment_status,
    )

    resolved_ws = _authorize_invoice_write(
        db, ctx, [body.invoice_id], body.company_id, body.workspace_id
    )
    tenant_id = resolved_ws or ctx.workspace_id

    # Gate: a posted AP_SETTLEMENT or ap_payment_run JE must exist for this invoice.
    gl_evidence = (
        db.query(UAEJournalEntry.id)
        .filter(
            UAEJournalEntry.tenant_id == tenant_id,
            UAEJournalEntry.reference == body.invoice_id,
            UAEJournalEntry.source.in_(["AP_SETTLEMENT", "ap_payment_run"]),
            UAEJournalEntry.status == "posted",
        )
        .first()
    )
    if gl_evidence is None:
        return {
            "ok": False,
            "code": "NO_GL_SETTLEMENT",
            "message": (
                f"No posted AP_SETTLEMENT or ap_payment_run journal found for invoice "
                f"{body.invoice_id} in tenant {tenant_id}. "
                "Ops status not updated."
            ),
            "invoice_id": body.invoice_id,
        }

    paid_at = body.paid_at or _dt.utcnow().isoformat()
    payload = {
        "payment_status": body.payment_status,
        "paid_at": paid_at,
        "je_posted": True,
    }
    if body.payment_status == "paid":
        payload["status"] = "Paid"

    try:
        result = _mark_invoice_payment_status(
            invoice_id=body.invoice_id,
            company_id=body.company_id,
            workspace_id=resolved_ws,
            payload=payload,
        )
        return {"ok": True, "je_posted": True, "ops_sync": result}
    except SupabaseSyncUpdateError as exc:
        return {
            "ok": True,
            "je_posted": True,
            "ops_sync_pending": True,
            "message": "JE posted, ops sync pending",
            "sync_error": {"code": exc.code, "detail": exc.message},
            "invoice_id": body.invoice_id,
        }
    except Exception as exc:
        return {
            "ok": True,
            "je_posted": True,
            "ops_sync_pending": True,
            "message": "JE posted, ops sync pending",
            "sync_error": {"code": "SYNC_EXCEPTION", "detail": str(exc)},
            "invoice_id": body.invoice_id,
        }


@router.get("/ap/control-reconciliation", summary="AP control recon v0: GL 3001 vs open supporting AP")
async def ap_control_reconciliation(
    company_id: str = Query(...),
    workspace_id: str = Query(""),
    tolerance: float = Query(1.0),
    ctx: WorkspaceContext = Depends(validate_workspace),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from app.services.ap_settlement_service import reconcile_ap_control

    require_company_access(db, ctx, company_id, "read")
    ws = resolve_workspace(db, ctx, workspace_id) or ctx.workspace_id
    return reconcile_ap_control(
        db,
        tenant_id=ws,
        company_id=company_id,
        tolerance=tolerance,
    )


@router.get("/ap/gulftax-status", summary="GulfTax AI health check")
async def gulftax_status() -> dict[str, Any]:
    """
    Ping the GulfTax AI service and return its health.
    Used by the UAE Sidebar widget to show online/offline status.
    """
    from app.services.gulftax_bridge import health_check
    return await health_check()


# ══════════════════════════════════════════════════════════════════════════════
# STATS (for dashboard header cards)
# ══════════════════════════════════════════════════════════════════════════════

@router.get("/stats", summary="Dashboard stats for UAE Accounting section")
async def get_stats(
    ctx: WorkspaceContext = Depends(validate_workspace),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    tenant_id = ctx.workspace_id
    connected_count = (
        db.query(ConnectedAccount)
        .filter(ConnectedAccount.tenant_id == tenant_id, ConnectedAccount.is_active == True)
        .count()
    )
    tb_count = (
        db.query(UAETrialBalance)
        .filter(UAETrialBalance.tenant_id == tenant_id)
        .count()
    )
    ifrs_count = (
        db.query(UAETrialBalance)
        .filter(
            UAETrialBalance.tenant_id == tenant_id,
            UAETrialBalance.ifrs_trial_balance_id != None,
        )
        .count()
    )
    return {
        "connected_accounts": connected_count,
        "trial_balances_synced": tb_count,
        "ifrs_statements_generated": ifrs_count,
    }
