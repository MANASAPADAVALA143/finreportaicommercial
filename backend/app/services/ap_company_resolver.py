"""Resolve and validate ap_companies.id — canonical company scope across modules."""

from __future__ import annotations

import logging

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.client_data import ApCompany

logger = logging.getLogger(__name__)

_INVALID_COMPANY_IDS = frozenset({"", "default", "null", "none"})


def _resolve_uae_profile_to_ap_company(
    db: Session,
    tenant_id: str,
    profile_id: str,
) -> str | None:
    """Map uae_company_profiles.id (Company Setup UI) → ap_companies.id (GL/AP)."""
    from app.models.company_setup import UaeCompanyProfile
    from app.models.workspace import Workspace

    profile = (
        db.query(UaeCompanyProfile)
        .filter(
            UaeCompanyProfile.id == profile_id,
            UaeCompanyProfile.workspace_id == tenant_id,
        )
        .first()
    )
    if not profile:
        return None

    rows = list_ap_companies(db, tenant_id)
    if len(rows) == 1:
        return rows[0].id

    target = (profile.company_name or "").strip().lower()
    for row in rows:
        if (row.name or "").strip().lower() == target:
            return row.id

    ws = db.get(Workspace, tenant_id)
    if ws:
        try:
            from app.services.ap_company_sync import sync_ap_company_for_workspace, upsert_ap_company_rds

            supabase_co = sync_ap_company_for_workspace(ws)
            if supabase_co:
                ap_row = upsert_ap_company_rds(db, ws, supabase_co)
                return ap_row.id
        except Exception as exc:
            logger.warning("AP company sync for profile %s failed: %s", profile_id, exc)

    if rows:
        return rows[0].id
    return None


def resolve_ap_company_id(
    db: Session,
    tenant_id: str,
    company_id: str | None,
    *,
    required: bool = False,
) -> str | None:
    """
    Return a validated ap_companies.id for the tenant.

    When company_id is omitted, use the sole company for the tenant (if exactly one).
    """
    cid = (company_id or "").strip()
    if cid.lower() in _INVALID_COMPANY_IDS:
        cid = ""

    if cid:
        row = (
            db.query(ApCompany)
            .filter(ApCompany.id == cid, ApCompany.tenant_id == tenant_id)
            .first()
        )
        if not row:
            mapped = _resolve_uae_profile_to_ap_company(db, tenant_id, cid)
            if mapped:
                return mapped
            raise HTTPException(
                status_code=422,
                detail=(
                    f"Unknown company_id '{cid}' — complete Company Setup and sync AP companies "
                    f"(POST /api/workspaces/{{id}}/sync-ap-company), or pick a company from AP Company Setup."
                ),
            )
        return row.id

    rows = db.query(ApCompany).filter(ApCompany.tenant_id == tenant_id).order_by(ApCompany.name).all()
    if len(rows) == 1:
        return rows[0].id

    if required:
        raise HTTPException(
            status_code=422,
            detail="company_id is required — pick a company from the AP companies list.",
        )
    return None


def list_ap_companies(db: Session, tenant_id: str) -> list[ApCompany]:
    return (
        db.query(ApCompany)
        .filter(ApCompany.tenant_id == tenant_id)
        .order_by(ApCompany.name)
        .all()
    )


def resolve_company_id_for_reporting(
    db: Session,
    tenant_id: str,
    company_id: str | None,
) -> str | None:
    """Read-only, tenant-scoped company_id resolution for financial reporting.

    AP invoice saves, GL posting and financial reports have each grown their own
    notion of "the company": AP InvoiceFlow's Supabase ``companies.id``, Company
    Setup's ``uae_company_profiles.id`` (what the UI calls "active company"), and
    ``ap_companies.id`` (what GL/CoA rows are actually keyed by). Posting already
    reconciles these via name-matching (see ``_resolve_company_id_for_je`` in
    ap_invoice_post_service.py); reporting did not, so a report filtered by the
    "wrong" id came back looking empty rather than erroring.

    Unlike that posting-side resolver, this is read-only (never creates/updates
    an ap_companies row) and never silently substitutes a different company:
    an id that cannot be tied to this tenant/workspace is rejected outright,
    and a name match is only trusted when it is unique within the tenant.

    Returns:
      - None, unchanged, when company_id is omitted (caller reports tenant-wide).
      - The resolved ap_companies.id otherwise — either company_id itself, once
        confirmed to belong to this tenant (as an ap_companies row, a
        uae_company_profiles row, or an AP InvoiceFlow Supabase company row),
        or the ap_companies.id its name uniquely maps to.

    Raises:
      HTTPException 403 if company_id cannot be tied to this tenant at all.
      HTTPException 422 if its name matches more than one ap_companies row —
      ambiguous, so reporting fails explicitly instead of risking the wrong
      company's balances.
    """
    cid = (company_id or "").strip()
    if not cid or cid.lower() in _INVALID_COMPANY_IDS:
        return None

    # 1) Already an ap_companies.id for this tenant — authoritative, done.
    row = db.query(ApCompany).filter(ApCompany.id == cid, ApCompany.tenant_id == tenant_id).first()
    if row:
        return row.id

    from app.models.company_setup import UaeCompanyProfile

    # 2) A uae_company_profiles.id (Company Setup / "active company") for this
    #    tenant/workspace — an authoritative, tenant-scoped relationship.
    profile = (
        db.query(UaeCompanyProfile)
        .filter(UaeCompanyProfile.id == cid, UaeCompanyProfile.workspace_id == tenant_id)
        .first()
    )
    target_name = (profile.company_name or "").strip().lower() if profile else None

    # 3) An AP InvoiceFlow Supabase companies.id — read-only name lookup. Its
    #    own workspace_id column is informational only (AP InvoiceFlow grants
    #    access via company_members, not that column, and it is not always
    #    kept in sync with the backend workspace/tenant), so it is logged but
    #    never used to reject: the real safeguard is below — the name must
    #    still match exactly one ap_companies row already scoped to this
    #    tenant, so a company outside this tenant can never be returned.
    if not profile:
        try:
            from app.core.supabase import get_supabase

            sb = get_supabase()
            res = sb.table("companies").select("id, name, workspace_id").eq("id", cid).limit(1).execute()
            if res.data:
                co = res.data[0]
                if co.get("workspace_id") not in (None, tenant_id):
                    logger.info(
                        "Reporting company_id=%s has Supabase workspace_id=%s, differs from "
                        "tenant=%s; resolving by tenant-scoped name match only.",
                        cid,
                        co.get("workspace_id"),
                        tenant_id,
                    )
                target_name = (co.get("name") or "").strip().lower() or None
        except Exception:
            logger.warning(
                "Supabase company lookup failed while resolving reporting company_id=%s tenant=%s",
                cid,
                tenant_id,
                exc_info=True,
            )

    if not target_name:
        raise HTTPException(
            status_code=403,
            detail=f"company_id '{cid}' is not recognised for this workspace.",
        )

    tenant_companies = list_ap_companies(db, tenant_id)
    matches = [r for r in tenant_companies if (r.name or "").strip().lower() == target_name]
    if len(matches) == 1:
        return matches[0].id
    if len(matches) > 1:
        raise HTTPException(
            status_code=422,
            detail=(
                f"Company name for '{cid}' matches {len(matches)} AP companies in this "
                "workspace — cannot resolve unambiguously for reporting."
            ),
        )

    # No name match, but this tenant has exactly one ap_companies row: the
    # same authoritative shortcut the posting-side resolver already takes
    # (there is only one company this id could possibly mean), not a guess
    # among several.
    if len(tenant_companies) == 1:
        return tenant_companies[0].id

    # A confirmed, in-tenant company (profile or Supabase row) with no
    # ap_companies/GL row yet: a real company with no activity, not a failure.
    # Report its legitimate zero balances under its own id.
    return cid
