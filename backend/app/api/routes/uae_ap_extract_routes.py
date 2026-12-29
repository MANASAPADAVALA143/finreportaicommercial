"""AP document-extraction integration gap, closed.

AR already had a full chain: upload -> extract-pdf (Claude Vision) ->
create-from-extraction -> classify -> approve-and-post (uae_ar_routes.py).
AP had the accounting engine (UAEVendor/UAEPurchaseInvoice,
ap_invoice_post_service.post_invoice_to_gl_and_tax, already used by the
demo seed and by /ap/approve-and-post) and an image-OCR endpoint
(/api/agent/extract-image), but nothing that turned an extracted supplier
invoice into a reviewable draft in that engine. This module is exactly
that missing connection -- no new ledger, no new posting logic.

Supplier Invoice Upload -> AI Extraction -> Create Draft AP Invoice ->
GL Classification (guessed, always reviewable) -> Human Approval ->
Authorised GL Posting (post_invoice_to_gl_and_tax, unchanged).

AI never approves or posts on its own: create-from-extraction only ever
creates a status="draft" row; the GL entry is created only when
draft/{id}/approve-and-post is called, which is the explicit human
approval action.
"""
from __future__ import annotations

import logging
import uuid
from datetime import date, timedelta
from typing import Any, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.tenant_scope import company_guard, request_user_email, request_workspace, workspace_member
from app.models.uae_ap import UAEPurchaseInvoice, UAEPurchaseInvoiceLine, UAEVendor

logger = logging.getLogger(__name__)

_AP_EXTRACTION_COLUMNS_READY = False


def _ensure_ap_extraction_columns(db: Session) -> None:
    """Additive schema patch for created_by/approved_by/needs_review/
    vendor_match_confidence/source_document_ref on uae_purchase_invoices.

    SQLite only (local/dev/test convenience), mirroring the pattern in
    app/services/statement_generator.py. On any other dialect this does
    NOT run ALTER TABLE -- apply Alembic migration 043_ap_extraction_controls
    instead."""
    global _AP_EXTRACTION_COLUMNS_READY
    if _AP_EXTRACTION_COLUMNS_READY:
        return
    from sqlalchemy import inspect, text

    bind = db.get_bind()
    dialect = getattr(bind.dialect, "name", "")
    needed = {"created_by", "approved_by", "needs_review", "vendor_match_confidence", "source_document_ref"}
    try:
        cols = {c["name"] for c in inspect(bind).get_columns("uae_purchase_invoices")}
        if needed <= cols:
            _AP_EXTRACTION_COLUMNS_READY = True
            return
    except Exception:
        pass
    if dialect != "sqlite":
        logger.warning(
            "uae_purchase_invoices is missing AP-extraction control columns on dialect=%s — "
            "run Alembic migration 043_ap_extraction_controls; runtime patch is SQLite-only "
            "and will not touch this database.", dialect,
        )
        return
    for stmt in (
        "ALTER TABLE uae_purchase_invoices ADD COLUMN created_by VARCHAR(200)",
        "ALTER TABLE uae_purchase_invoices ADD COLUMN approved_by VARCHAR(200)",
        "ALTER TABLE uae_purchase_invoices ADD COLUMN needs_review BOOLEAN DEFAULT 0",
        "ALTER TABLE uae_purchase_invoices ADD COLUMN vendor_match_confidence NUMERIC(3,2)",
        "ALTER TABLE uae_purchase_invoices ADD COLUMN source_document_ref VARCHAR(200)",
    ):
        try:
            db.execute(text(stmt))
        except Exception:
            pass
    db.commit()
    _AP_EXTRACTION_COLUMNS_READY = True


router = APIRouter(
    prefix="/api/uae/ap",
    tags=["UAE AP — extraction"],
    dependencies=[Depends(workspace_member), Depends(company_guard)],
)


def _ws(request: Request, query_ws: str | None = None) -> str:
    return request_workspace(request, query_ws)


def _company_id(request: Request, query_cid: str | None = None) -> str | None:
    return query_cid or request.headers.get("x-company-id")


class ExtractedApLineItemIn(BaseModel):
    description: Optional[str] = None
    quantity: Optional[float] = 1
    unit_price: Optional[float] = 0
    vat_rate: Optional[float] = 5
    line_total: Optional[float] = None


class ExtractedApDataIn(BaseModel):
    invoice_number: Optional[str] = None
    invoice_date: Optional[str] = None
    due_date: Optional[str] = None
    vendor_name: Optional[str] = None
    vendor_trn: Optional[str] = None
    expense_category_guess: Optional[str] = "other"
    gl_code_guess: Optional[str] = None
    line_items: list[ExtractedApLineItemIn] = Field(default_factory=list)
    subtotal: Optional[float] = None
    vat_amount: Optional[float] = None
    total_amount: Optional[float] = None
    currency: Optional[str] = "AED"
    notes: Optional[str] = None


class CreateApFromExtractionIn(BaseModel):
    workspace_id: str
    company_id: str
    extracted_data: ExtractedApDataIn
    vat_treatment: Optional[str] = None
    auto_approve: bool = False
    source_document_ref: Optional[str] = None  # filename/hash from /extract-pdf, for traceability
    confirm_vendor_match: bool = False  # human has reviewed a flagged (needs_review) vendor match


def _find_vendor_match(db: Session, tenant_id: str, vendor_name: str) -> tuple[UAEVendor | None, float]:
    """Same ilike-substring match post_invoice_to_gl_and_tax already uses for
    its own vendor resolution, surfaced here so the human reviewer sees it
    *before* anything is created, with a confidence score for the UI to
    flag. 1.0 = exact (case-insensitive) name match, 0.6 = substring match,
    0.0 = no match (a new vendor will be created)."""
    name = (vendor_name or "").strip()
    if not name:
        return None, 0.0
    vendors = db.query(UAEVendor).filter(UAEVendor.tenant_id == tenant_id, UAEVendor.is_active.is_(True)).all()
    for v in vendors:
        if (v.name or "").strip().lower() == name.lower():
            return v, 1.0
    needle = name[:20].lower()
    for v in vendors:
        if needle and needle in (v.name or "").lower():
            return v, 0.6
    return None, 0.0


def _find_duplicate(db: Session, tenant_id: str, vendor_id: str | None, invoice_number: str) -> UAEPurchaseInvoice | None:
    q = db.query(UAEPurchaseInvoice).filter(
        UAEPurchaseInvoice.tenant_id == tenant_id, UAEPurchaseInvoice.invoice_number == invoice_number,
    )
    if vendor_id:
        q = q.filter(UAEPurchaseInvoice.vendor_id == vendor_id)
    return q.first()


@router.post("/extract-pdf", summary="Extract supplier invoice fields from PDF/image via Claude Vision")
async def extract_ap_pdf(
    request: Request,
    file: UploadFile = File(...),
    workspace_id: Optional[str] = Form(None),
    company_id: Optional[str] = Form(None),
    db: Session = Depends(get_db),
):
    """OCR / Claude Vision extraction for AP — does not create anything. The
    response includes a vendor-match preview and a duplicate-invoice-number
    preview so a human reviewer sees both before create-from-extraction."""
    from app.services.ap_pdf_extract_service import extract_ap_document, validate_ap_extract_file
    from app.services.llm_service import LLMNotConfiguredError, LLMRateLimitError

    ws = _ws(request, workspace_id)
    _ = company_id or _company_id(request)

    content = await file.read()
    try:
        validate_ap_extract_file(file.filename, file.content_type, len(content))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    try:
        result = extract_ap_document(file_bytes=content, filename=file.filename, content_type=file.content_type)
    except LLMNotConfiguredError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except LLMRateLimitError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("AP PDF extract failed: %s", exc)
        raise HTTPException(status_code=502, detail=f"Extraction failed: {exc}") from exc

    data = result["extracted_data"]
    vendor, confidence = _find_vendor_match(db, ws, data.get("vendor_name") or "")
    dup = None
    if data.get("invoice_number"):
        dup = _find_duplicate(db, ws, vendor.id if vendor else None, data["invoice_number"])
    result["vendor_match"] = (
        {"vendor_id": vendor.id, "vendor_name": vendor.name, "confidence": confidence} if vendor
        else {"vendor_id": None, "vendor_name": None, "confidence": 0.0, "note": "No matching vendor — a new one will be created"}
    )
    result["duplicate_warning"] = (
        {"invoice_id": dup.id, "status": dup.status} if dup is not None else None
    )
    return result


@router.post("/create-from-extraction", summary="Create a draft AP invoice from reviewed PDF extraction")
def create_ap_invoice_from_extraction(body: CreateApFromExtractionIn, request: Request, db: Session = Depends(get_db)):
    """Map reviewed extraction -> a status="draft" UAEPurchaseInvoice. Never
    posts to GL by itself. Vendor is matched or created; a duplicate
    (tenant_id, vendor_id, invoice_number) is rejected rather than silently
    re-created (idempotency). auto_approve is honoured only as an explicit
    second step (approve-and-post below), never inline here, so a human
    always sees the draft before anything reaches the GL."""
    ws = _ws(request, body.workspace_id)
    cid = body.company_id or _company_id(request)
    if not cid:
        raise HTTPException(status_code=400, detail="company_id is required")

    _ensure_ap_extraction_columns(db)
    preparer = request_user_email(request) or "system"
    data = body.extracted_data
    vendor_name = (data.vendor_name or "").strip()
    if not vendor_name:
        raise HTTPException(status_code=400, detail="vendor_name is required")
    invoice_number = (data.invoice_number or "").strip()
    if not invoice_number:
        raise HTTPException(status_code=400, detail="invoice_number is required")
    if not data.line_items:
        raise HTTPException(status_code=400, detail="At least one line item is required")

    try:
        inv_date = date.fromisoformat((data.invoice_date or date.today().isoformat())[:10])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="invoice_date must be YYYY-MM-DD") from exc
    if data.due_date:
        try:
            due = date.fromisoformat(data.due_date[:10])
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="due_date must be YYYY-MM-DD") from exc
    else:
        due = inv_date + timedelta(days=30)

    subtotal = float(data.subtotal) if data.subtotal is not None else sum(
        float(li.unit_price or 0) * float(li.quantity or 1) for li in data.line_items
    )
    vat_amount = float(data.vat_amount) if data.vat_amount is not None else round(subtotal * 0.05, 2)
    total_amount = float(data.total_amount) if data.total_amount is not None else round(subtotal + vat_amount, 2)
    # Deterministic arithmetic check -- never trust the extraction's own
    # total if it disagrees with subtotal + vat beyond rounding.
    if abs((subtotal + vat_amount) - total_amount) > 0.05:
        raise HTTPException(
            status_code=422,
            detail=f"Extracted totals do not reconcile: subtotal {subtotal} + vat {vat_amount} != total {total_amount}",
        )

    vendor, confidence = _find_vendor_match(db, ws, vendor_name)
    if vendor is None:
        vendor = UAEVendor(id=str(uuid.uuid4()), tenant_id=ws, workspace_id=ws, name=vendor_name,
                           trn=(data.vendor_trn or None))
        db.add(vendor)
        db.flush()

    dup = _find_duplicate(db, ws, vendor.id, invoice_number)
    if dup is not None:
        raise HTTPException(
            status_code=409,
            detail=f"Invoice {invoice_number} for this vendor already exists (id={dup.id}, status={dup.status})",
        )

    gl_code = (data.gl_code_guess or "").strip()
    if not gl_code:
        from app.services.ap_pdf_extract_service import guess_gl_code
        gl_code = guess_gl_code(data.expense_category_guess)

    needs_review = confidence < 1.0 or not (data.vendor_trn or "").strip()
    pi = UAEPurchaseInvoice(
        id=str(uuid.uuid4()), tenant_id=ws, workspace_id=ws, company_id=cid,
        invoice_number=invoice_number, vendor_id=vendor.id, invoice_date=inv_date, due_date=due,
        subtotal=subtotal, vat_amount=vat_amount, total_amount=total_amount, outstanding=total_amount,
        status="draft", vat_treatment=(body.vat_treatment or "standard_rated"), source="ocr",
        notes=data.notes, created_by=preparer, needs_review=needs_review,
        vendor_match_confidence=confidence, source_document_ref=body.source_document_ref,
    )
    db.add(pi)
    try:
        db.flush()
    except IntegrityError:
        # Concurrent create-from-extraction calls for the same vendor+invoice_number
        # raced past the check above; the unique index caught the duplicate.
        db.rollback()
        dup = _find_duplicate(db, ws, vendor.id, invoice_number)
        raise HTTPException(
            status_code=409,
            detail=f"Invoice {invoice_number} for this vendor already exists"
            + (f" (id={dup.id}, status={dup.status})" if dup else ""),
        )
    for li in data.line_items:
        qty = float(li.quantity or 1)
        unit = float(li.unit_price or 0)
        line_total = float(li.line_total) if li.line_total is not None else round(qty * unit, 2)
        db.add(UAEPurchaseInvoiceLine(
            id=str(uuid.uuid4()), invoice_id=pi.id, description=(li.description or "Line item").strip() or "Line item",
            quantity=qty, unit_price=unit, line_total=line_total, vat_rate=float(li.vat_rate or 5),
            vat_amount=round(line_total * float(li.vat_rate or 5) / 100, 2), account_code=gl_code,
        ))
    db.commit()
    db.refresh(pi)

    return {
        "invoice_id": pi.id, "invoice_number": pi.invoice_number, "status": pi.status,
        "vendor_id": vendor.id, "vendor_name": vendor.name, "vendor_match_confidence": confidence,
        "gl_code": gl_code, "total_amount": float(pi.total_amount), "workspace_id": ws, "company_id": cid,
        "needs_review": needs_review,
    }


class ApproveDraftIn(BaseModel):
    confirm_vendor_match: bool = False  # required when the draft is flagged needs_review


@router.post("/draft/{invoice_id}/approve-and-post", summary="Human-approve a draft AP invoice and post it to GL")
def approve_and_post_draft(invoice_id: str, request: Request, body: ApproveDraftIn = ApproveDraftIn(), db: Session = Depends(get_db)):
    """The explicit human-approval action: an AI step never calls this on its
    own. Loads the draft (company-scoped, so a draft from another company
    can never be posted here), then reuses the existing, unmodified
    post_invoice_to_gl_and_tax -- no parallel posting logic.

    Two controls on top of that: (1) a draft flagged needs_review (an
    uncertain vendor match, or a missing TRN) cannot be approved until the
    reviewer explicitly confirms it via confirm_vendor_match -- the
    exception cannot be silently carried through to posting; (2) the user
    who approves cannot be the same user who created the draft
    (segregation of duties between preparer and approver)."""
    from app.services.ap_invoice_post_service import ApInvoicePostRequest, post_invoice_to_gl_and_tax

    ws = _ws(request)
    cid = _company_id(request)
    _ensure_ap_extraction_columns(db)
    approver = request_user_email(request) or "system"

    pi = db.query(UAEPurchaseInvoice).filter(
        UAEPurchaseInvoice.id == invoice_id, UAEPurchaseInvoice.tenant_id == ws,
    ).first()
    if pi is None:
        raise HTTPException(status_code=404, detail="Draft invoice not found")
    if cid and pi.company_id and pi.company_id != cid:
        raise HTTPException(status_code=403, detail="Invoice belongs to a different company")
    if pi.status != "draft":
        raise HTTPException(status_code=422, detail=f"Invoice is not a draft (status={pi.status})")
    if pi.needs_review and not body.confirm_vendor_match:
        raise HTTPException(
            status_code=422,
            detail="This draft has an unresolved supplier-identification exception (uncertain vendor "
            "match or missing TRN). Review the vendor and resubmit with confirm_vendor_match=true.",
        )
    if pi.created_by and approver != "system" and pi.created_by == approver:
        raise HTTPException(
            status_code=403,
            detail="Segregation of duties: the preparer of this draft cannot also approve it.",
        )

    vendor = db.query(UAEVendor).filter(UAEVendor.id == pi.vendor_id).first()
    gl_code = (pi.lines[0].account_code if pi.lines else None) or "7140"

    payload = ApInvoicePostRequest(
        invoice_number=pi.invoice_number, vendor_name=(vendor.name if vendor else "Unknown vendor"),
        total_amount=float(pi.total_amount), vat_amount_aed=float(pi.vat_amount or 0),
        vat_treatment=pi.vat_treatment or "standard_rated", decision="AUTO_APPROVE",
        invoice_date=pi.invoice_date.isoformat() if pi.invoice_date else "",
        due_date=pi.due_date.isoformat() if pi.due_date else "",
        workspace_id=pi.workspace_id or ws, company_id=pi.company_id or cid or "", gl_code=gl_code,
    )
    result = post_invoice_to_gl_and_tax(payload, tenant_id=ws, db=db)
    if not result.get("ok", result.get("je_posted")):
        raise HTTPException(status_code=422, detail=f"Posting failed: {result}")

    # post_invoice_to_gl_and_tax resolves this same row by invoice_number
    # (tenant-scoped) but, for an already-existing row, only reads its id --
    # it never flips status/journal_entry_id on a pre-existing draft. Do
    # that here so AP outstanding / aging / working capital see it posted.
    db.refresh(pi)
    pi.status = "posted"
    pi.approved_by = approver
    je_id = result.get("je_id") or result.get("entry_id")
    if je_id:
        pi.journal_entry_id = je_id
    db.add(pi)
    db.commit()

    return {"invoice_id": pi.id, "status": pi.status, "je_posted": True, "posting_result": result}
