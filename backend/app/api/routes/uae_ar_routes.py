"""UAE AR — sales invoices, send, payment, aging, cash application."""
from __future__ import annotations

import io
import logging
import uuid
from datetime import date, datetime, timedelta
from typing import Any, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.tenant_scope import company_guard, request_user_email, request_workspace, workspace_member
from app.exceptions.period_control import PeriodControlError
from app.models.company_setup import UaeCompanyProfile
from app.models.uae_accounting_full import (
    UAECustomer,
    UAESalesInvoice,
    UAESalesInvoiceLine,
    UAEBankAccount,
    UAEBankStatement,
    UAEBankStatementLine,
)
from app.services.dso_service import build_dso_metrics
from app.services.notification_service import get_workspace_role_email, send_notification
from app.services.payment_prediction_service import predict_payments
from app.services.credit_note_service import issue_credit_note, list_credit_notes, void_credit_note
from app.services.ar_invoice_post_service import post_sales_invoice_to_gl_and_tax
from app.services.ar_classify_service import (
    apply_classification_to_invoice,
    classify_ar_invoice_sync,
)
from app.services.ar_bulk_import_service import run_ar_bulk_import
from app.services.ar_sales_invoice_service import (
    ARLineItemInput,
    create_ar_invoice_with_classify,
    get_or_create_customer,
    next_invoice_number,
)
from app.services.ar_receipt_service import ReceiptValidationError, record_ar_receipt
from app.services.ar_control_recon_service import reconcile_ar_control
from app.services.ar_cash_application_service import (
    CashApplicationError,
    apply_cash,
    list_allocations,
    post_unallocated_receipt,
    receipt_summary,
)
from app.services.ar_aging_service import compute_ar_aging
from app.services.ar_customer_risk_service import compute_customer_risk, filter_by_risk_tier
from app.services.ar_receipt_match import names_customer, names_invoice
from app.services.dunning_service import get_dunning_history, get_dunning_templates, run_dunning as run_dunning_service
from app.services.recurring_invoice_service import (
    cancel_template,
    create_template,
    generate_due_invoices,
    get_generated_invoices,
    list_templates,
    pause_template,
    resume_template,
)

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/uae/ar",
    tags=["UAE AR"],
    dependencies=[Depends(workspace_member), Depends(company_guard)],
)


def _ws(request: Request, query_ws: str | None = None) -> str:
    return request_workspace(request, query_ws)


def _company_id(request: Request, query_cid: str | None = None) -> str | None:
    return query_cid or request.headers.get("x-company-id")


def _f(v: Any) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def _get_or_create_customer(
    db: Session, tenant_id: str, name: str, trn: str | None = None,
) -> UAECustomer:
    return get_or_create_customer(db, tenant_id, name, trn)


def _next_invoice_number(db: Session, tenant_id: str, company_id: str | None) -> str:
    return next_invoice_number(db, tenant_id, company_id)


def _result_to_create_response(result) -> dict[str, Any]:
    """Map CreateARInvoiceResult to create-invoice API response."""
    if result.skipped_hard_block:
        return {
            "invoice_id": None,
            "invoice_number": result.invoice_number,
            "subtotal": result.subtotal,
            "vat_amount": result.vat_amount,
            "total": result.total,
            "status": "skipped",
            "posted": False,
            "needs_manual_review": True,
            "je_id": None,
            "je_reference": None,
            "gulftax": None,
            "gulftax_decision": result.gulftax_decision,
            "gulftax_reasoning": result.gulftax_reasoning,
            "flag_for_review": True,
            "vat_treatment": result.vat_treatment,
            "gulftax_risk_score": result.gulftax_risk_score,
            "gulftax_confidence": result.gulftax_confidence,
            "trn_valid": result.trn_valid,
            "message": result.message,
        }
    return {
        "invoice_id": result.invoice_id,
        "invoice_number": result.invoice_number,
        "subtotal": result.subtotal,
        "vat_amount": result.vat_amount,
        "total": result.total,
        "status": result.status,
        "posted": result.posted,
        "needs_manual_review": result.needs_manual_review,
        "je_id": result.je_id,
        "je_reference": result.je_reference,
        "gulftax": result.gulftax,
        "gulftax_decision": result.gulftax_decision,
        "gulftax_reasoning": result.gulftax_reasoning,
        "flag_for_review": result.flag_for_review,
        "vat_treatment": result.vat_treatment,
        "gulftax_risk_score": result.gulftax_risk_score,
        "gulftax_confidence": result.gulftax_confidence,
        "trn_valid": result.trn_valid,
        "message": result.message,
    }


def _flag_overdue(inv: UAESalesInvoice, today: date, db: Session) -> bool:
    if inv.status == "sent" and inv.due_date and inv.due_date < today:
        inv.status = "overdue"
        db.add(inv)
        email = get_workspace_role_email(db, inv.tenant_id, ["AR Manager", "CFO"])
        if email and not inv.overdue_notified_at:
            cust_name = inv.customer.name if inv.customer else "Customer"
            send_notification(
                email,
                f"Overdue invoice {inv.invoice_number}",
                f"Invoice {inv.invoice_number} for {cust_name} is overdue. "
                f"Amount: AED {_f(inv.outstanding or inv.total_amount):,.2f}",
            )
            inv.overdue_notified_at = datetime.utcnow()
            db.add(inv)
        return True
    return inv.status == "overdue" or bool(
        inv.status in ("posted", "partial") and inv.due_date and inv.due_date < today and _f(inv.outstanding) > 0
    )


def _invoice_dict(inv: UAESalesInvoice, today: date, db: Session, einvoicing_status: str | None = None) -> dict[str, Any]:
    is_overdue = _flag_overdue(inv, today, db)
    cust = inv.customer
    return {
        "id": inv.id,
        "invoice_number": inv.invoice_number,
        "customer_name": cust.name if cust else "Customer",
        "customer_trn": inv.buyer_trn or (cust.trn if cust else None),
        "invoice_date": inv.invoice_date.isoformat() if inv.invoice_date else None,
        "due_date": inv.due_date.isoformat() if inv.due_date else None,
        "subtotal": _f(inv.subtotal),
        "vat_amount": _f(inv.vat_amount),
        "total": _f(inv.total_amount),
        "amount_due": _f(inv.outstanding),
        "status": inv.status or "draft",
        "einvoicing_status": einvoicing_status,
        "is_overdue": is_overdue,
        "je_reference": inv.journal_entry_id,
        "sent_at": inv.sent_at.isoformat() if inv.sent_at else None,
        "paid_date": inv.paid_date.isoformat() if inv.paid_date else None,
        "payment_reference": inv.payment_reference,
        "vat_treatment": inv.vat_treatment,
        "gulftax_decision": inv.gulftax_decision,
        "gulftax_risk_score": _f(inv.gulftax_risk_score) if inv.gulftax_risk_score is not None else None,
        "gulftax_confidence": _f(inv.gulftax_confidence) if inv.gulftax_confidence is not None else None,
        "trn_valid": inv.trn_valid,
        "flag_for_review": bool(inv.flag_for_review),
        "gulftax_reasoning": inv.gulftax_reasoning,
        "line_items": [
            {
                "description": ln.description,
                "qty": _f(ln.quantity),
                "unit_price": _f(ln.unit_price),
                "vat_rate": _f(ln.vat_rate),
                "vat_amount": _f(ln.vat_amount),
                "line_total": _f(ln.line_total),
            }
            for ln in (inv.lines or [])
        ],
    }


def _build_pdf(inv: UAESalesInvoice, company: UaeCompanyProfile | None) -> bytes:
    try:
        from fpdf import FPDF
    except ImportError as exc:
        raise HTTPException(501, "PDF export requires fpdf2") from exc

    cust = inv.customer
    co_name = company.company_name if company else "Company"
    co_trn = company.trn if company else (inv.seller_trn or "")
    co_addr = company.address if company else ""

    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 14)
    pdf.cell(0, 8, co_name, ln=1)
    pdf.set_font("Helvetica", "", 10)
    if co_addr:
        pdf.multi_cell(0, 5, co_addr)
    if co_trn:
        pdf.cell(0, 5, f"TRN: {co_trn}", ln=1)
    pdf.ln(4)
    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(0, 10, "TAX INVOICE", ln=1, align="C")
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(0, 6, f"Invoice: {inv.invoice_number}", ln=1)
    pdf.cell(0, 6, f"Date: {inv.invoice_date}", ln=1)
    pdf.cell(0, 6, f"Due: {inv.due_date}", ln=1)
    pdf.ln(2)
    pdf.cell(0, 6, f"Bill To: {cust.name if cust else 'Customer'}", ln=1)
    if inv.buyer_trn or (cust and cust.trn):
        pdf.cell(0, 6, f"Customer TRN: {inv.buyer_trn or cust.trn}", ln=1)
    pdf.ln(4)
    pdf.set_font("Helvetica", "B", 9)
    pdf.cell(70, 7, "Description", 1)
    pdf.cell(15, 7, "Qty", 1, align="R")
    pdf.cell(25, 7, "Unit", 1, align="R")
    pdf.cell(15, 7, "VAT%", 1, align="R")
    pdf.cell(25, 7, "VAT", 1, align="R")
    pdf.cell(30, 7, "Total", 1, align="R", ln=1)
    pdf.set_font("Helvetica", "", 9)
    for ln in inv.lines or []:
        pdf.cell(70, 7, (ln.description or "")[:40], 1)
        pdf.cell(15, 7, f"{_f(ln.quantity):.2f}", 1, align="R")
        pdf.cell(25, 7, f"{_f(ln.unit_price):,.2f}", 1, align="R")
        pdf.cell(15, 7, f"{_f(ln.vat_rate):.0f}", 1, align="R")
        pdf.cell(25, 7, f"{_f(ln.vat_amount):,.2f}", 1, align="R")
        pdf.cell(30, 7, f"{_f(ln.line_total):,.2f}", 1, align="R", ln=1)
    pdf.ln(2)
    pdf.cell(130, 7, "Subtotal", align="R")
    pdf.cell(50, 7, f"AED {_f(inv.subtotal):,.2f}", ln=1, align="R")
    pdf.cell(130, 7, "VAT", align="R")
    pdf.cell(50, 7, f"AED {_f(inv.vat_amount):,.2f}", ln=1, align="R")
    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(130, 8, "Grand Total", align="R")
    pdf.cell(50, 8, f"AED {_f(inv.total_amount):,.2f}", ln=1, align="R")
    pdf.ln(4)
    pdf.set_font("Helvetica", "I", 8)
    pdf.multi_cell(
        0, 4,
        f"TRN: {co_trn} — VAT Invoice per UAE Federal Tax Authority",
    )
    return pdf.output()


class LineItemIn(BaseModel):
    description: str
    qty: float = 1.0
    unit_price: float
    vat_rate: float = 5.0


class CreateInvoiceIn(BaseModel):
    customer_name: str
    customer_trn: Optional[str] = None
    invoice_date: str
    due_date: str
    line_items: list[LineItemIn]
    company_id: str
    workspace_id: Optional[str] = None


class ARClassifyRequest(BaseModel):
    """Classify an AR sales invoice (sale direction) via embedded GulfTax."""
    invoice_number: str = Field(..., description="Sales invoice number")
    customer_name: str = Field(..., description="Buyer / customer name")
    total_amount: float = Field(..., gt=0, description="Invoice total in AED")
    invoice_date: str = Field(..., description="YYYY-MM-DD")
    description: str = Field(default="", description="Line item description or notes")
    entity_type: str = Field(default="mainland", description="mainland | free_zone | designated_zone")
    buyer_trn: str = Field(default="", description="Customer TRN — empty allowed for B2C")
    company_id: str = Field(default="default", description="Internal company identifier")


class ApproveAndPostIn(BaseModel):
    invoice_id: str
    company_id: Optional[str] = None
    workspace_id: Optional[str] = None


class ExtractedLineItemIn(BaseModel):
    description: str = "Line item"
    quantity: float = 1.0
    unit_price: float = 0.0
    vat_rate: float = 5.0
    line_total: Optional[float] = None


class ExtractedDataIn(BaseModel):
    document_type: Optional[str] = "invoice"
    invoice_number: Optional[str] = None
    invoice_date: Optional[str] = None
    due_date: Optional[str] = None
    customer_name: Optional[str] = None
    customer_trn: Optional[str] = None
    seller_name: Optional[str] = None
    seller_trn: Optional[str] = None
    line_items: list[ExtractedLineItemIn] = Field(default_factory=list)
    subtotal: Optional[float] = None
    vat_amount: Optional[float] = None
    total_amount: Optional[float] = None
    currency: Optional[str] = "AED"
    payment_terms: Optional[str] = None
    notes: Optional[str] = None


class CreateFromExtractionIn(BaseModel):
    workspace_id: str
    company_id: str
    extracted_data: ExtractedDataIn
    vat_treatment: Optional[str] = None
    auto_approve: bool = False


class SendInvoiceIn(BaseModel):
    invoice_id: str
    customer_email: str


class RecordPaymentIn(BaseModel):
    invoice_id: str
    payment_date: str
    bank_account_code: str
    amount_received: float
    reference: Optional[str] = None
    idempotency_key: Optional[str] = None
    company_id: str
    workspace_id: Optional[str] = None


class AutoMatchIn(BaseModel):
    company_id: str
    workspace_id: Optional[str] = None
    bank_account_code: Optional[str] = None


class RunDunningIn(BaseModel):
    company_id: str
    workspace_id: Optional[str] = None


class IssueCreditNoteIn(BaseModel):
    amount: float = Field(..., gt=0)
    reason: Optional[str] = None
    company_id: Optional[str] = None
    workspace_id: Optional[str] = None
    issued_date: Optional[str] = None


class PredictPaymentIn(BaseModel):
    invoice_id: Optional[str] = None
    company_id: str
    workspace_id: Optional[str] = None


class CreateRecurringInvoiceIn(BaseModel):
    customer_id: str
    description: str
    amount: float = Field(..., gt=0)
    vat_rate: float = Field(5.0, ge=0)
    recurrence_type: str
    interval: int = Field(1, ge=1)
    start_date: str
    end_date: Optional[str] = None
    company_id: str
    workspace_id: Optional[str] = None


class GenerateDueRecurringIn(BaseModel):
    company_id: Optional[str] = None
    workspace_id: Optional[str] = None


@router.get("/invoices")
def list_invoices(
    request: Request,
    company_id: Optional[str] = None,
    workspace_id: Optional[str] = None,
    status: Optional[str] = None,
    db: Session = Depends(get_db),
):
    ws = _ws(request, workspace_id)
    cid = _company_id(request, company_id)
    today = date.today()
    q = db.query(UAESalesInvoice).filter(UAESalesInvoice.tenant_id == ws)
    if cid:
        q = q.filter(UAESalesInvoice.company_id == cid)
    if status:
        q = q.filter(UAESalesInvoice.status == status.lower())
    invoices = q.order_by(UAESalesInvoice.invoice_date.desc()).limit(500).all()
    from app.services.einvoicing_service_unified import get_latest_submission_status

    status_map = get_latest_submission_status(db, ws, [inv.id for inv in invoices])
    result = [_invoice_dict(inv, today, db, status_map.get(inv.id)) for inv in invoices]
    db.commit()
    return {"invoices": result, "count": len(result)}


@router.get("/aging")
def ar_aging(
    request: Request,
    company_id: Optional[str] = None,
    workspace_id: Optional[str] = None,
    db: Session = Depends(get_db),
):
    ws = _ws(request, workspace_id)
    cid = _company_id(request, company_id)
    today = date.today()

    # Preserve existing side effect of this endpoint: auto-flag sent invoices as
    # overdue and notify AR Manager/CFO on first detection. Kept scoped to this
    # endpoint only — uae_full_routes and ar_collections never triggered this,
    # and unifying the bucket math shouldn't spread the notification side effect
    # to callers that didn't previously have it.
    q = db.query(UAESalesInvoice).filter(
        UAESalesInvoice.tenant_id == ws,
        UAESalesInvoice.status.notin_(["paid"]),
        UAESalesInvoice.outstanding > 0,
    )
    if cid:
        q = q.filter(UAESalesInvoice.company_id == cid)
    for inv in q.all():
        _flag_overdue(inv, today, db)
    db.commit()

    report = compute_ar_aging(db, ws, cid, today)
    buckets = [
        {
            "bucket": b["label"],
            "invoice_count": b["invoice_count"],
            "total_aed": b["amount"],
            "customers": b["customers"],
        }
        for b in report["buckets"]
        if b["invoice_count"] > 0
    ]
    return {"buckets": buckets, "total_outstanding": report["total_outstanding"], "currency": "AED"}


@router.get("/customer-risk")
def ar_customer_risk(
    request: Request,
    company_id: Optional[str] = None,
    workspace_id: Optional[str] = None,
    risk_tier: Optional[str] = None,
    db: Session = Depends(get_db),
):
    ws = _ws(request, workspace_id)
    cid = _company_id(request, company_id)
    report = compute_customer_risk(db, ws, cid, date.today())
    return filter_by_risk_tier(report, risk_tier)


@router.post("/classify-invoice", summary="Classify AR sales invoice with GulfTax AI (sale direction)")
def ar_classify_invoice(body: ARClassifyRequest) -> dict[str, Any]:
    """
    Pass an AR sales invoice through GulfTax AI (transaction_type=sale).
    Returns VAT treatment, confidence, risk decision, and TRN validity.
    Does not persist — callers store results on uae_sales_invoices.
    """
    return classify_ar_invoice_sync(
        invoice_number=body.invoice_number,
        customer_name=body.customer_name,
        total_amount=body.total_amount,
        invoice_date=body.invoice_date,
        description=body.description,
        buyer_trn=body.buyer_trn,
        company_id=body.company_id,
        entity_type=body.entity_type,
    )


@router.post("/approve-and-post", summary="Post AR sales invoice to UAE GL and GulfTax output VAT")
def approve_and_post_ar(body: ApproveAndPostIn, request: Request, db: Session = Depends(get_db)):
    """Approve draft/pending AR invoice → JE (1100 / classification revenue / 3010) + GulfTax."""
    ws = _ws(request, body.workspace_id)
    poster = request_user_email(request) or "system"
    result = post_sales_invoice_to_gl_and_tax(
        body.invoice_id,
        tenant_id=ws,
        company_id=body.company_id or _company_id(request),
        db=db,
        approved_by=poster,
    )
    if not result.get("ok") and not result.get("success"):
        err = result.get("error", "post_failed")
        err_type = result.get("error_type") or "unknown"
        status = 404 if err_type == "not_found" else 400
        raise HTTPException(
            status_code=status,
            detail={"error": err, "error_type": err_type, "message": str(err)},
        )
    return {
        "success": True,
        "ok": True,
        "invoice_id": result.get("invoice_id") or body.invoice_id,
        "journal_entry_id": result.get("journal_entry_id") or result.get("je_id"),
        "gulftax_transaction_id": result.get("gulftax_transaction_id"),
        "status": result.get("status", "posted"),
        "invoice_number": result.get("invoice_number"),
        "je_reference": result.get("je_reference"),
        "je_posted": result.get("je_posted", True),
        "skipped": result.get("skipped", False),
        "gulftax": result.get("gulftax"),
        "einvoicing": result.get("einvoicing"),
        "message": result.get("message"),
    }


@router.post("/create-invoice")
def create_invoice(body: CreateInvoiceIn, request: Request, db: Session = Depends(get_db)):
    ws = _ws(request, body.workspace_id)
    cid = body.company_id
    if not body.line_items:
        raise HTTPException(status_code=400, detail="At least one line item required")

    line_items = [
        ARLineItemInput(
            description=li.description,
            qty=li.qty,
            unit_price=li.unit_price,
            vat_rate=li.vat_rate,
        )
        for li in body.line_items
    ]
    result = create_ar_invoice_with_classify(
        db,
        tenant_id=ws,
        company_id=cid,
        customer_name=body.customer_name.strip(),
        customer_trn=body.customer_trn,
        invoice_date=date.fromisoformat(body.invoice_date),
        due_date=date.fromisoformat(body.due_date),
        line_items=line_items,
        skip_on_hard_block=False,
        commit=True,
    )
    if not result.success and not result.skipped_hard_block:
        err = result.error or "create_failed"
        if "period" in str(err).lower():
            raise HTTPException(status_code=422, detail=err) from None
        raise HTTPException(status_code=400, detail=err)
    return _result_to_create_response(result)


@router.post("/bulk-import", summary="Bulk import AR sales invoices from Excel/CSV")
async def bulk_import_ar_invoices(
    request: Request,
    file: UploadFile = File(...),
    company_id: Optional[str] = Form(None),
    workspace_id: Optional[str] = Form(None),
    db: Session = Depends(get_db),
):
    ws = _ws(request, workspace_id)
    cid = company_id or _company_id(request)
    if not cid:
        raise HTTPException(status_code=400, detail="company_id is required")

    if not file.filename:
        raise HTTPException(status_code=400, detail="Missing filename")

    lower = file.filename.lower()
    if not lower.endswith((".xlsx", ".xls", ".csv")):
        raise HTTPException(
            status_code=400,
            detail="Unsupported file format. Upload .xlsx, .xls, or .csv",
        )

    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded file is empty")

    try:
        return run_ar_bulk_import(
            db,
            content=content,
            filename=file.filename,
            tenant_id=ws,
            company_id=cid,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("AR bulk import failed: %s", exc)
        raise HTTPException(status_code=500, detail=f"Bulk import failed: {exc}") from exc


@router.post("/extract-pdf", summary="Extract AR sales invoice fields from PDF/image via Claude Vision")
async def extract_ar_pdf(
    request: Request,
    file: UploadFile = File(...),
    workspace_id: Optional[str] = Form(None),
    company_id: Optional[str] = Form(None),
):
    """OCR / Claude Vision extraction for AR — does not create an invoice."""
    from app.services.ar_pdf_extract_service import extract_ar_document, validate_ar_extract_file
    from app.services.llm_service import LLMNotConfiguredError, LLMRateLimitError

    _ = _ws(request, workspace_id)
    _ = company_id or _company_id(request)

    content = await file.read()
    try:
        validate_ar_extract_file(file.filename, file.content_type, len(content))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    try:
        return extract_ar_document(
            file_bytes=content,
            filename=file.filename,
            content_type=file.content_type,
        )
    except LLMNotConfiguredError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except LLMRateLimitError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("AR PDF extract failed: %s", exc)
        raise HTTPException(status_code=502, detail=f"Extraction failed: {exc}") from exc


@router.post("/create-from-extraction", summary="Create AR invoice from reviewed PDF extraction")
def create_ar_from_extraction(
    body: CreateFromExtractionIn,
    request: Request,
    db: Session = Depends(get_db),
):
    """Map reviewed extraction → create_ar_invoice_with_classify; optional auto approve-and-post."""
    ws = _ws(request, body.workspace_id)
    cid = body.company_id or _company_id(request)
    if not cid:
        raise HTTPException(status_code=400, detail="company_id is required")

    data = body.extracted_data
    customer_name = (data.customer_name or "").strip()
    if not customer_name:
        raise HTTPException(status_code=400, detail="customer_name is required")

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

    line_items = [
        ARLineItemInput(
            description=(li.description or "Line item").strip() or "Line item",
            qty=float(li.quantity or 1),
            unit_price=float(li.unit_price or 0),
            vat_rate=float(li.vat_rate if li.vat_rate is not None else 5),
        )
        for li in data.line_items
    ]

    # Draft first when not auto-approving; post via same path as approve-and-post when true.
    result = create_ar_invoice_with_classify(
        db,
        tenant_id=ws,
        company_id=cid,
        customer_name=customer_name,
        customer_trn=(data.customer_trn or None),
        invoice_date=inv_date,
        due_date=due,
        line_items=line_items,
        skip_on_hard_block=False,
        commit=True,
        auto_post=bool(body.auto_approve),
    )

    if not result.success and not result.skipped_hard_block:
        err = result.error or "create_failed"
        if "period" in str(err).lower():
            raise HTTPException(status_code=422, detail=err) from None
        raise HTTPException(status_code=400, detail=err)

    # Prefer extracted invoice number when available (cosmetic / audit trail).
    if result.invoice_id and data.invoice_number:
        inv = db.query(UAESalesInvoice).filter_by(id=result.invoice_id, tenant_id=ws).first()
        if inv and data.invoice_number.strip():
            inv.invoice_number = data.invoice_number.strip()[:50]
            if body.vat_treatment:
                inv.vat_treatment = body.vat_treatment
            db.add(inv)
            db.commit()
            db.refresh(inv)
            result.invoice_number = inv.invoice_number
            result.vat_treatment = inv.vat_treatment or result.vat_treatment

    gulftax_tx_id = None
    if isinstance(result.gulftax, dict):
        gulftax_tx_id = result.gulftax.get("gulftax_transaction_id") or result.gulftax.get("id")

    return {
        "invoice_id": result.invoice_id,
        "invoice_number": result.invoice_number,
        "status": "posted" if result.posted else "draft",
        "journal_entry_id": result.je_id if result.posted else None,
        "gulftax_transaction_id": gulftax_tx_id if result.posted else None,
        "vat_classification": {
            "vat_treatment": result.vat_treatment or body.vat_treatment,
            "gulftax_decision": result.gulftax_decision,
            "gulftax_reasoning": result.gulftax_reasoning,
            "gulftax_risk_score": result.gulftax_risk_score,
            "gulftax_confidence": result.gulftax_confidence,
            "trn_valid": result.trn_valid,
            "flag_for_review": result.flag_for_review,
        },
        "message": result.message,
        "posted": result.posted,
        "je_reference": result.je_reference,
        "gulftax": result.gulftax,
    }


@router.post("/send-invoice")
def send_invoice(body: SendInvoiceIn, request: Request, db: Session = Depends(get_db)):
    ws = _ws(request)
    inv = db.query(UAESalesInvoice).filter_by(id=body.invoice_id, tenant_id=ws).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found")

    if not inv.journal_entry_id and inv.status == "draft":
        # Do not auto-post HARD_BLOCK drafts on send
        if (inv.gulftax_decision or "") == "HARD_BLOCK":
            raise HTTPException(
                status_code=400,
                detail=(
                    "Invoice is HARD_BLOCKED by GulfTax and cannot be posted. "
                    f"{inv.gulftax_reasoning or 'Resolve VAT/TRN issues first.'}"
                ),
            )
        post_result = post_sales_invoice_to_gl_and_tax(
            inv.id,
            tenant_id=ws,
            company_id=inv.company_id,
            db=db,
        )
        if not post_result.get("ok"):
            raise HTTPException(status_code=400, detail=post_result.get("error", "post_failed"))
        db.refresh(inv)

    company = None
    if inv.company_id:
        company = db.query(UaeCompanyProfile).filter_by(id=inv.company_id).first()

    pdf_bytes = _build_pdf(inv, company)
    cust_name = inv.customer.name if inv.customer else "Customer"
    co_name = company.company_name if company else "Company"
    total = _f(inv.total_amount)
    subject = f"Invoice {inv.invoice_number} — {co_name}"
    email_body = (
        f"Dear {cust_name}, please find attached invoice {inv.invoice_number} "
        f"for AED {total:,.2f}. Payment due: {inv.due_date}."
    )

    warning = None
    if body.customer_email:
        sent = send_notification(
            body.customer_email,
            subject,
            email_body,
            attachment=pdf_bytes,
            attachment_filename=f"{inv.invoice_number}.pdf",
        )
        if not sent:
            warning = "Email not configured — invoice marked as sent without delivery"
    else:
        warning = "No customer email provided"

    inv.status = "sent"
    inv.sent_at = datetime.utcnow()
    db.add(inv)
    db.commit()

    return {"sent": True, "invoice_number": inv.invoice_number, "warning": warning}


@router.post("/record-payment")
def record_payment(body: RecordPaymentIn, request: Request, db: Session = Depends(get_db)):
    ws = _ws(request, body.workspace_id)
    try:
        pay_date = date.fromisoformat(body.payment_date)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid payment_date") from exc

    try:
        result = record_ar_receipt(
            db,
            tenant_id=ws,
            company_id=body.company_id,
            invoice_id=body.invoice_id,
            amount_received=body.amount_received,
            payment_date=pay_date,
            bank_account_code=body.bank_account_code,
            reference=body.reference,
            idempotency_key=body.idempotency_key,
        )
    except ReceiptValidationError as exc:
        status = 404 if exc.code == "invoice_not_found" else 400
        raise HTTPException(status_code=status, detail=exc.message) from exc
    except PeriodControlError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    return {
        "success": True,
        "receipt_je_id": result["receipt_je_id"],
        "status": result.get("status"),
        "outstanding_after": result.get("outstanding_after"),
        "idempotent_replay": result.get("idempotent_replay", False),
    }


@router.get("/dso-metrics")
def dso_metrics(
    request: Request,
    company_id: str,
    workspace_id: Optional[str] = None,
    period_start: Optional[str] = None,
    period_end: Optional[str] = None,
    db: Session = Depends(get_db),
):
    ws = _ws(request, workspace_id)
    today = date.today()
    start = period_start or today.replace(day=1).isoformat()
    if period_end:
        end = period_end
    else:
        if today.month == 12:
            end = date(today.year, 12, 31).isoformat()
        else:
            end = (date(today.year, today.month + 1, 1) - timedelta(days=1)).isoformat()
    return build_dso_metrics(db, ws, company_id, start, end)


@router.post("/predict-payment")
def predict_payment(body: PredictPaymentIn, request: Request, db: Session = Depends(get_db)):
    ws = _ws(request, body.workspace_id)
    return predict_payments(db, ws, body.company_id, invoice_id=body.invoice_id)


@router.get("/invoices/{invoice_id}/pdf")
def download_invoice_pdf(
    invoice_id: str,
    request: Request,
    db: Session = Depends(get_db),
):
    ws = _ws(request)
    inv = db.query(UAESalesInvoice).filter_by(id=invoice_id, tenant_id=ws).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found")
    company = None
    if inv.company_id:
        company = db.query(UaeCompanyProfile).filter_by(id=inv.company_id).first()
    pdf_bytes = _build_pdf(inv, company)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{inv.invoice_number}.pdf"'},
    )


@router.post("/auto-match-payment")
def auto_match_payment(body: AutoMatchIn, request: Request, db: Session = Depends(get_db)):
    ws = _ws(request, body.workspace_id)
    cid = body.company_id

    open_invoices = (
        db.query(UAESalesInvoice)
        .filter(
            UAESalesInvoice.tenant_id == ws,
            UAESalesInvoice.company_id == cid,
            UAESalesInvoice.status.in_(["sent", "posted", "overdue", "partial"]),
            UAESalesInvoice.outstanding > 0,
        )
        .all()
    )

    bank_q = db.query(UAEBankStatementLine).join(UAEBankStatement).join(UAEBankAccount).filter(
        UAEBankStatement.tenant_id == ws,
        UAEBankAccount.company_id == cid,
        UAEBankStatementLine.match_status.in_(["unmatched", "suggested", ""]),
        UAEBankStatementLine.credit > 0,
    )
    if body.bank_account_code:
        acct = (
            db.query(UAEBankAccount)
            .filter(UAEBankAccount.tenant_id == ws, UAEBankAccount.company_id == cid)
            .first()
        )
        if acct:
            bank_q = bank_q.filter(UAEBankStatement.bank_account_id == acct.id)
    bank_lines = bank_q.limit(200).all()

    matched: list[dict[str, Any]] = []
    needs_review: list[dict[str, Any]] = []
    unmatched: list[dict[str, Any]] = []
    used_invoices: set[str] = set()

    for bl in bank_lines:
        amt = _f(bl.credit)
        text = f"{bl.description or ''} {bl.reference or ''}"
        available = [i for i in open_invoices if i.id not in used_invoices]
        same = [i for i in available if abs(_f(i.outstanding) - amt) < 0.01]
        named = [i for i in available if names_invoice(i.invoice_number, text)]
        payer = [i for i in same if i.customer and names_customer(i.customer.name, text)]
        # An equal amount alone is not proof of who paid: the line must also identify the invoice or the customer.
        best = named[0] if len(named) == 1 and named[0] in same else payer[0] if not named and len(payer) == 1 else None
        if best:
            confidence = 1.0 if named else 0.95
            matched.append({
                "invoice_id": best.id,
                "invoice_number": best.invoice_number,
                "amount": amt,
                "confidence": confidence,
            })
            used_invoices.add(best.id)
            # No receipt is posted here, so the line stays open until reconciliation links it to the ledger.
            bl.match_status = "suggested"
            bl.ai_narration = f"suggested:invoice:{best.id}"
            bl.match_confidence = confidence
            db.add(bl)
            continue
        close = [i for i in available if abs(_f(i.outstanding) - amt) <= 100]
        options = named or same or close
        if options:
            options = sorted(options, key=lambda i: abs(_f(i.outstanding) - amt))
            needs_review.append({
                "invoice_id": options[0].id,
                "invoice_number": options[0].invoice_number,
                "amount": amt,
                "confidence": 0.75 if named or same else 0.7,
                "reason": ("Invoice named, but the amount differs or more than one is named" if named
                           else f"Same amount as {len(same)} open invoice(s), but the payer is not identified" if same
                           else "Amount close but not exact"),
                "candidates": [{"invoice_id": i.id, "invoice_number": i.invoice_number,
                                "customer": i.customer.name if i.customer else None, "outstanding": _f(i.outstanding)}
                               for i in options[:10]],
            })
        else:
            unmatched.append({"amount": amt, "reference": bl.reference or bl.description})

    db.commit()
    matched_total = sum(m["amount"] for m in matched)
    return {
        "matched": matched,
        "matched_count": len(matched),
        "matched_total_aed": round(matched_total, 2),
        "needs_review": needs_review,
        "needs_review_count": len(needs_review),
        "unmatched": unmatched,
        "unmatched_count": len(unmatched),
    }


@router.post("/run-dunning")
def run_dunning(body: RunDunningIn, request: Request, db: Session = Depends(get_db)):
    ws = _ws(request, body.workspace_id)
    today = date.today()
    overdue = (
        db.query(UAESalesInvoice)
        .filter(
            UAESalesInvoice.tenant_id == ws,
            UAESalesInvoice.company_id == body.company_id,
            UAESalesInvoice.status.in_(["sent", "overdue", "partial"]),
            UAESalesInvoice.due_date < today,
            UAESalesInvoice.outstanding > 0,
        )
        .all()
    )
    for inv in overdue:
        _flag_overdue(inv, today, db)
    db.flush()
    return run_dunning_service(db, ws, body.company_id, today)


@router.get("/dunning-history")
def dunning_history(
    request: Request,
    company_id: Optional[str] = None,
    dunning_level: Optional[int] = None,
    workspace_id: Optional[str] = None,
    db: Session = Depends(get_db),
):
    ws = _ws(request, workspace_id)
    cid = _company_id(request, company_id)
    if not cid:
        raise HTTPException(status_code=400, detail="company_id required")
    return get_dunning_history(db, ws, cid, dunning_level=dunning_level)


@router.get("/dunning-templates")
def dunning_templates():
    return {"templates": get_dunning_templates()}


@router.post("/recurring-invoices")
def create_recurring_invoice(body: CreateRecurringInvoiceIn, request: Request, db: Session = Depends(get_db)):
    ws = _ws(request, body.workspace_id)
    try:
        return create_template(
            db,
            tenant_id=ws,
            company_id=body.company_id,
            customer_id=body.customer_id,
            description=body.description,
            amount=body.amount,
            vat_rate=body.vat_rate,
            recurrence_type=body.recurrence_type.strip().lower(),
            interval=body.interval,
            start_date=date.fromisoformat(body.start_date),
            end_date=date.fromisoformat(body.end_date) if body.end_date else None,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/recurring-invoices")
def get_recurring_invoices(
    request: Request,
    company_id: Optional[str] = None,
    status: Optional[str] = None,
    workspace_id: Optional[str] = None,
    db: Session = Depends(get_db),
):
    ws = _ws(request, workspace_id)
    cid = _company_id(request, company_id)
    return list_templates(db, ws, cid, status)


@router.post("/recurring-invoices/generate-due")
def generate_due_recurring(
    body: GenerateDueRecurringIn,
    request: Request,
    db: Session = Depends(get_db),
):
    ws = _ws(request, body.workspace_id)
    cid = body.company_id or _company_id(request)
    return generate_due_invoices(db, ws, date.today(), cid)


@router.get("/recurring-invoices/{template_id}/generated")
def recurring_generated_invoices(
    template_id: str,
    request: Request,
    workspace_id: Optional[str] = None,
    db: Session = Depends(get_db),
):
    ws = _ws(request, workspace_id)
    try:
        return get_generated_invoices(db, template_id, ws)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.patch("/recurring-invoices/{template_id}/pause")
def pause_recurring_invoice(
    template_id: str,
    request: Request,
    workspace_id: Optional[str] = None,
    db: Session = Depends(get_db),
):
    ws = _ws(request, workspace_id)
    try:
        return pause_template(db, template_id, ws)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.patch("/recurring-invoices/{template_id}/resume")
def resume_recurring_invoice(
    template_id: str,
    request: Request,
    workspace_id: Optional[str] = None,
    db: Session = Depends(get_db),
):
    ws = _ws(request, workspace_id)
    try:
        return resume_template(db, template_id, ws)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.patch("/recurring-invoices/{template_id}/cancel")
def cancel_recurring_invoice(
    template_id: str,
    request: Request,
    workspace_id: Optional[str] = None,
    db: Session = Depends(get_db),
):
    ws = _ws(request, workspace_id)
    try:
        return cancel_template(db, template_id, ws)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/credit-notes")
def get_credit_notes(
    request: Request,
    company_id: Optional[str] = None,
    customer_id: Optional[str] = None,
    status: Optional[str] = None,
    parent_invoice_id: Optional[str] = None,
    workspace_id: Optional[str] = None,
    db: Session = Depends(get_db),
):
    ws = _ws(request, workspace_id)
    cid = _company_id(request, company_id)
    return list_credit_notes(
        db,
        ws,
        company_id=cid,
        customer_id=customer_id,
        status=status,
        parent_invoice_id=parent_invoice_id,
    )


@router.post("/credit-notes/{credit_note_id}/void")
def void_credit_note_route(
    credit_note_id: str,
    request: Request,
    workspace_id: Optional[str] = None,
    db: Session = Depends(get_db),
):
    ws = _ws(request, workspace_id)
    result = void_credit_note(db, credit_note_id, tenant_id=ws)
    if not result.get("ok"):
        code = 409 if result.get("error") == "void_blocked_invoice_paid_after_credit_note" else 400
        raise HTTPException(status_code=code, detail=result)
    return result


@router.post("/{invoice_id}/credit-note")
def create_credit_note_for_invoice(
    invoice_id: str,
    body: IssueCreditNoteIn,
    request: Request,
    db: Session = Depends(get_db),
):
    ws = _ws(request, body.workspace_id)
    issued = date.fromisoformat(body.issued_date) if body.issued_date else None
    result = issue_credit_note(
        db,
        invoice_id,
        body.amount,
        body.reason or "",
        tenant_id=ws,
        company_id=body.company_id or _company_id(request),
        issued_date=issued,
    )
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result)
    return result


# ── Cash Application endpoints ────────────────────────────────────────────────

class UnallocatedReceiptIn(BaseModel):
    company_id: str
    workspace_id: str = ""
    customer_id: str
    amount: float
    payment_date: str
    bank_account_code: str = "1002"
    reference: Optional[str] = None
    idempotency_key: Optional[str] = None


class AllocationItemIn(BaseModel):
    invoice_id: str
    amount: float
    idempotency_key: Optional[str] = None
    notes: Optional[str] = None


class ApplyCashIn(BaseModel):
    company_id: str
    workspace_id: str = ""
    receipt_je_id: str
    allocation_date: str
    allocations: list[AllocationItemIn] = Field(..., min_length=1)


@router.post("/receipts", summary="Post an unallocated AR receipt (DR bank / CR 1100) for later allocation")
def post_receipt(body: UnallocatedReceiptIn, request: Request, db: Session = Depends(get_db)):
    ws = _ws(request, body.workspace_id)
    try:
        pay_date = date.fromisoformat(body.payment_date)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid payment_date") from exc
    try:
        result = post_unallocated_receipt(
            db,
            tenant_id=ws,
            company_id=body.company_id,
            customer_id=body.customer_id,
            amount=body.amount,
            payment_date=pay_date,
            bank_account_code=body.bank_account_code,
            reference=body.reference,
            idempotency_key=body.idempotency_key,
        )
    except CashApplicationError as exc:
        raise HTTPException(status_code=400, detail=exc.message) from exc
    except PeriodControlError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    from app.services.agent_framework.triggers import emit
    emit("customer_receipt_posted", workspace_id=ws, company_id=body.company_id, event_key=result["receipt_je_id"])
    return result


@router.post("/apply-cash", summary="Apply a posted AR receipt to one or more invoices")
def apply_cash_route(body: ApplyCashIn, request: Request, db: Session = Depends(get_db)):
    ws = _ws(request, body.workspace_id)
    try:
        alloc_date = date.fromisoformat(body.allocation_date)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid allocation_date") from exc
    actor = request_user_email(request)
    try:
        result = apply_cash(
            db,
            tenant_id=ws,
            company_id=body.company_id,
            receipt_je_id=body.receipt_je_id,
            allocations=[a.model_dump() for a in body.allocations],
            allocation_date=alloc_date,
            actor=actor,
        )
    except CashApplicationError as exc:
        status = 404 if "not_found" in exc.code else 400
        raise HTTPException(status_code=status, detail=exc.message) from exc
    except PeriodControlError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return result


@router.get("/receipts/{receipt_je_id}/summary", summary="Get receipt summary and allocation status")
def get_receipt_summary(
    receipt_je_id: str,
    company_id: Optional[str] = None,
    workspace_id: Optional[str] = None,
    request: Request = None,
    db: Session = Depends(get_db),
):
    ws = _ws(request, workspace_id)
    try:
        return receipt_summary(db, tenant_id=ws, company_id=company_id, receipt_je_id=receipt_je_id)
    except CashApplicationError as exc:
        raise HTTPException(status_code=404, detail=exc.message) from exc


@router.get("/allocations", summary="List cash allocations for a receipt or invoice")
def get_allocations(
    company_id: Optional[str] = None,
    workspace_id: Optional[str] = None,
    receipt_je_id: Optional[str] = None,
    invoice_id: Optional[str] = None,
    limit: int = 100,
    request: Request = None,
    db: Session = Depends(get_db),
):
    ws = _ws(request, workspace_id)
    return {
        "allocations": list_allocations(
            db, tenant_id=ws, company_id=company_id,
            receipt_je_id=receipt_je_id, invoice_id=invoice_id, limit=limit,
        )
    }


# ── AR Control Reconciliation ─────────────────────────────────────────────────

@router.get("/control-reconciliation", summary="AR control recon: GL 1100 vs open sales invoice subledger")
def ar_control_reconciliation(
    company_id: str,
    workspace_id: Optional[str] = None,
    tolerance: float = 1.0,
    request: Request = None,
    db: Session = Depends(get_db),
):
    """Compare GL account 1100 (Trade Receivables) net debit balance against
    the sum of outstanding balances on open sales invoices.

    Returns reconciliation status, difference, and any exceptions (control diff,
    unposted invoices, partial-post anomalies).
    """
    ws = _ws(request, workspace_id)
    return reconcile_ar_control(
        db,
        tenant_id=ws,
        company_id=company_id,
        tolerance=tolerance,
    )
