"""AP supplier-invoice PDF/image extraction via Claude Vision.

Mirrors app.services.ar_pdf_extract_service exactly (same file validation,
same media-block/Claude Vision call shape, same confidence-notes idiom) so
the two document-intake paths stay consistent, but with AP's own field set
and GL-code guess. Extraction only -- never creates or posts anything. The
caller (uae_ap_extract_routes.create_ap_invoice_from_extraction) decides
whether and how to turn this into a draft invoice.
"""
from __future__ import annotations

import base64
import logging
from typing import Any

from anthropic import Anthropic

from app.core.claude_model import DEFAULT_CLAUDE_MODEL
from app.services.ap_invoice_post_service import AP_EXPENSE_DEFAULT
from app.services.json_llm_extract import parse_llm_json_dict
from app.services.llm_service import LLMNotConfiguredError, _key

logger = logging.getLogger(__name__)

ALLOWED_EXTENSIONS = {".pdf", ".jpg", ".jpeg", ".png"}
ALLOWED_MIME = {"application/pdf", "image/jpeg", "image/jpg", "image/png"}
MAX_FILE_BYTES = 10 * 1024 * 1024

AP_EXTRACT_SYSTEM = (
    "You are a UAE finance document extraction specialist. "
    "Extract structured data from this supplier (purchase) invoice or bill. "
    "Return ONLY valid JSON, no other text. "
    "If a field is not found, return null for that field. "
    "All amounts in AED unless currency symbol says otherwise."
)

AP_EXTRACT_USER = """Extract these fields as JSON:
{
  "invoice_number": string | null,
  "invoice_date": "YYYY-MM-DD" | null,
  "due_date": "YYYY-MM-DD" | null,
  "vendor_name": string | null,
  "vendor_trn": string | null,
  "expense_category_guess": "one of: professional_fees|rent|utilities|salaries|travel|bank_charges|cogs|other",
  "line_items": [
    {"description": string, "quantity": number, "unit_price": number, "vat_rate": number, "line_total": number}
  ],
  "subtotal": number | null,
  "vat_amount": number | null,
  "total_amount": number | null,
  "currency": "AED" | string,
  "notes": string | null
}
This is the vendor/supplier bill being processed as a payable, not a sales invoice.
vat_rate is typically 5 or 0."""

REQUIRED_CORE_FIELDS = ("vendor_name", "invoice_number", "invoice_date", "total_amount")

# Keyword -> GL code, reusing the same canonical UAE CoA codes the posting
# service already maps onto (map_ap_gl_code / AP_GL_CODE_ALIASES), so a
# guess here and the code the posting service ultimately uses never diverge.
_CATEGORY_GL_CODE = {
    "professional_fees": "7140",
    "rent": "7110",
    "utilities": "7120",
    "salaries": "7101",
    "travel": "7150",
    "bank_charges": "7160",
    "cogs": "7001",
    "other": AP_EXPENSE_DEFAULT,
}


def validate_ap_extract_file(filename: str | None, content_type: str | None, size: int) -> str:
    """Return normalized extension or raise ValueError with a clear message."""
    if size <= 0:
        raise ValueError("Uploaded file is empty")
    if size > MAX_FILE_BYTES:
        raise ValueError("File exceeds maximum size of 10MB")

    name = (filename or "").strip()
    lower = name.lower()
    ext = "." + lower.rsplit(".", 1)[-1] if "." in lower else ""

    mime = (content_type or "").split(";")[0].strip().lower()
    if ext not in ALLOWED_EXTENSIONS and mime not in ALLOWED_MIME:
        raise ValueError("Invalid file type. Only PDF, JPG, and PNG are accepted (max 10MB).")

    if ext not in ALLOWED_EXTENSIONS:
        if mime == "application/pdf":
            ext = ".pdf"
        elif mime == "image/png":
            ext = ".png"
        else:
            ext = ".jpg"
    return ext


def _media_block(data: bytes, ext: str, content_type: str | None) -> dict[str, Any]:
    b64 = base64.standard_b64encode(data).decode("ascii")
    if ext == ".pdf" or (content_type or "").startswith("application/pdf"):
        return {"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": b64}}
    mime = "image/png" if ext == ".png" else "image/jpeg"
    if content_type and content_type.startswith("image/"):
        mime = content_type.split(";")[0].strip()
    return {"type": "image", "source": {"type": "base64", "media_type": mime, "data": b64}}


def _to_float(v: Any) -> float | None:
    if v is None or v == "":
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _normalize_line_items(raw_items: Any) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    if not isinstance(raw_items, list):
        return items
    for li in raw_items:
        if not isinstance(li, dict):
            continue
        qty = _to_float(li.get("quantity")) or 1.0
        unit = _to_float(li.get("unit_price")) or 0.0
        vat_rate = _to_float(li.get("vat_rate"))
        vat_rate = 5.0 if vat_rate is None else vat_rate
        line_total = _to_float(li.get("line_total"))
        if line_total is None:
            line_total = round(qty * unit * (1 + vat_rate / 100), 2)
        items.append({
            "description": str(li.get("description") or "Line item").strip() or "Line item",
            "quantity": qty, "unit_price": unit, "vat_rate": vat_rate, "line_total": line_total,
        })
    return items


def guess_gl_code(category: str | None) -> str:
    key = (category or "other").strip().lower()
    return _CATEGORY_GL_CODE.get(key, AP_EXPENSE_DEFAULT)


def _normalize_extracted(parsed: dict[str, Any]) -> dict[str, Any]:
    currency = str(parsed.get("currency") or "AED").strip().upper() or "AED"
    category = str(parsed.get("expense_category_guess") or "other").strip().lower()
    return {
        "invoice_number": (str(parsed["invoice_number"]).strip() if parsed.get("invoice_number") else None),
        "invoice_date": (str(parsed["invoice_date"]).strip()[:10] if parsed.get("invoice_date") else None),
        "due_date": (str(parsed["due_date"]).strip()[:10] if parsed.get("due_date") else None),
        "vendor_name": (str(parsed["vendor_name"]).strip() if parsed.get("vendor_name") else None),
        "vendor_trn": (str(parsed["vendor_trn"]).strip() if parsed.get("vendor_trn") else None),
        "expense_category_guess": category,
        "gl_code_guess": guess_gl_code(category),
        "line_items": _normalize_line_items(parsed.get("line_items")),
        "subtotal": _to_float(parsed.get("subtotal")),
        "vat_amount": _to_float(parsed.get("vat_amount")),
        "total_amount": _to_float(parsed.get("total_amount")),
        "currency": currency,
        "notes": (str(parsed["notes"]).strip() if parsed.get("notes") else None),
    }


def detect_vat_treatment(extracted: dict[str, Any]) -> str:
    rates = [r for li in (extracted.get("line_items") or []) if (r := _to_float(li.get("vat_rate"))) is not None]
    vat_amount = _to_float(extracted.get("vat_amount"))
    if rates:
        if any(r >= 4.5 for r in rates):
            return "standard_rated"
        if all(r == 0 for r in rates):
            return "standard_rated" if (vat_amount and vat_amount > 0) else "zero_rated"
    if vat_amount is None or vat_amount == 0:
        if extracted.get("total_amount") is not None and (
            extracted.get("subtotal") is None
            or abs(float(extracted["total_amount"]) - float(extracted.get("subtotal") or 0)) < 0.02
        ):
            return "exempt"
        return "zero_rated"
    return "standard_rated"


def _confidence_notes(extracted: dict[str, Any], status: str) -> str:
    if status == "failed":
        return "Extraction failed — please fill fields manually"
    notes: list[str] = []
    if not extracted.get("vendor_trn"):
        notes.append("Vendor TRN not found — please verify manually")
    if not extracted.get("invoice_number"):
        notes.append("Invoice number missing")
    if not extracted.get("invoice_date"):
        notes.append("Invoice date missing")
    if not extracted.get("line_items"):
        notes.append("No line items extracted")
    if not notes:
        return "All key fields extracted"
    return "; ".join(notes)


def _extraction_status(extracted: dict[str, Any]) -> str:
    missing = [f for f in REQUIRED_CORE_FIELDS if not extracted.get(f)]
    has_lines = bool(extracted.get("line_items"))
    if not missing and has_lines:
        return "success"
    if extracted.get("vendor_name") or extracted.get("invoice_number") or has_lines:
        return "partial"
    return "failed"


def _empty_extracted() -> dict[str, Any]:
    return {
        "invoice_number": None, "invoice_date": None, "due_date": None, "vendor_name": None,
        "vendor_trn": None, "expense_category_guess": "other", "gl_code_guess": AP_EXPENSE_DEFAULT,
        "line_items": [], "subtotal": None, "vat_amount": None, "total_amount": None,
        "currency": "AED", "notes": None,
    }


def extract_ap_document(*, file_bytes: bytes, filename: str | None, content_type: str | None) -> dict[str, Any]:
    """Run Claude Vision extraction and return the AP extract API payload. No DB writes."""
    ext = validate_ap_extract_file(filename, content_type, len(file_bytes))
    key = _key()
    if not key:
        raise LLMNotConfiguredError(
            "ANTHROPIC_API_KEY is not set. Add it to backend/.env and restart the API server."
        )

    media = _media_block(file_bytes, ext, content_type)
    client = Anthropic(api_key=key)
    response = client.messages.create(
        model=DEFAULT_CLAUDE_MODEL, max_tokens=2000, temperature=0, system=AP_EXTRACT_SYSTEM,
        messages=[{"role": "user", "content": [media, {"type": "text", "text": AP_EXTRACT_USER}]}],
    )
    try:
        raw_text = response.content[0].text if response.content else ""
    except Exception:
        raw_text = str(getattr(response, "content", "") or "")

    parsed = parse_llm_json_dict(raw_text)
    if not parsed:
        return {
            "extraction_status": "failed", "extracted_data": _empty_extracted(),
            "vat_treatment": "standard_rated",
            "confidence_notes": "Could not parse AI response as JSON — please fill manually",
            "raw_text": raw_text[:8000],
        }

    extracted = _normalize_extracted(parsed)
    status = _extraction_status(extracted)
    return {
        "extraction_status": status,
        "extracted_data": extracted,
        "vat_treatment": detect_vat_treatment(extracted),
        "confidence_notes": _confidence_notes(extracted, status),
        "raw_text": raw_text[:8000] if status != "success" else "",
    }
