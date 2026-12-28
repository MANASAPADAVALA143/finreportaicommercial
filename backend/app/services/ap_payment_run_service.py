"""AP Payment Run Center — select, approve, execute, bank file."""

from __future__ import annotations

import csv
import io
import logging
import uuid
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.database import engine
from app.models.ap_payment_run import ApPaymentRun, ApPaymentRunItem
from app.models.client_data import ApInvoice, ApVendor
logger = logging.getLogger(__name__)

# Slice 1: settle Trade Payables control (same account credited at invoice recognition).
AP_PAYABLE_CODE = "3001"
AP_PAYABLE_NAME = "Trade Payables"
# 1000 is a CoA header — post to approved cash leaf (default ENBD).
CASH_BANK_CODE = "1002"
CASH_BANK_NAME = "Cash at Bank - ENBD"
PAYMENT_JE_SOURCE = "AP_SETTLEMENT"

VALID_STATUSES = {
    "draft",
    "pending_approval",
    "approved",
    "executed",
    "executed_sync_pending",
    "execute_aborted",
    "rejected",
    "cancelled",
}


class SupabaseSyncUpdateError(RuntimeError):
    """Supabase payment-status update did not affect exactly one invoice row."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def ensure_payment_runs_table() -> None:
    ApPaymentRun.__table__.create(bind=engine, checkfirst=True)
    ApPaymentRunItem.__table__.create(bind=engine, checkfirst=True)


def _property_id(inv: ApInvoice) -> str | None:
    ex = _extra(inv)
    raw = ex.get("property_id") or ex.get("propertyId") or ex.get("property")
    if raw is None:
        return None
    return str(raw).strip() or None


def _property_label(inv: ApInvoice) -> str | None:
    ex = _extra(inv)
    for key in ("property_name", "property", "property_label", "building"):
        if ex.get(key):
            return str(ex[key]).strip()
    pid = _property_id(inv)
    return pid


def _f(v: Any) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def _extra(inv: ApInvoice) -> dict[str, Any]:
    ex = inv.extra if isinstance(inv.extra, dict) else {}
    return dict(ex or {})


def _payment_status(inv: ApInvoice) -> str:
    ex = _extra(inv)
    ps = str(ex.get("payment_status") or "").strip().lower()
    if ps:
        return ps
    if str(inv.status or "").strip().lower() == "paid":
        return "paid"
    return "unpaid"


def _is_approved(inv: ApInvoice) -> bool:
    return str(inv.status or "").strip().lower() in {"approved", "posted"}


def _is_unpaid(inv: ApInvoice) -> bool:
    if str(inv.status or "").strip().lower() == "paid":
        return False
    return _payment_status(inv) not in {"paid", "cancelled", "canceled"}


def _vat_amount(inv: ApInvoice) -> float:
    if inv.vat_amount is not None:
        return _f(inv.vat_amount)
    return _f(inv.tax_amount)


def _net_amount(inv: ApInvoice) -> float:
    gross = _f(inv.total_amount)
    vat = _vat_amount(inv)
    if inv.subtotal_amount is not None and _f(inv.subtotal_amount) > 0:
        return _f(inv.subtotal_amount)
    return max(0.0, gross - vat)


def _category(inv: ApInvoice) -> str:
    ex = _extra(inv)
    return str(ex.get("category") or inv.vat_treatment or "Uncategorized")


def _discount_available(inv: ApInvoice) -> float | None:
    ex = _extra(inv)
    for key in ("early_payment_discount", "discount_available", "discount_amount"):
        if key in ex and ex[key] is not None:
            return _f(ex[key])
    return None


def _days_overdue(due: date | None, as_of: date | None = None) -> int:
    if not due:
        return 0
    today = as_of or date.today()
    return max(0, (today - due).days)


def mark_invoice_paid(inv: ApInvoice, *, run_id: str, run_number: str) -> None:
    """Mark invoice paid without touching AP approve-and-post paths."""
    ex = _extra(inv)
    ex["payment_status"] = "paid"
    ex["payment_run_id"] = run_id
    ex["payment_run_number"] = run_number
    ex["paid_at"] = datetime.utcnow().isoformat()
    inv.extra = ex
    inv.status = "Paid"
    # If RDS ever gains a top-level payment_status column, set it too.
    if hasattr(inv, "payment_status"):
        try:
            setattr(inv, "payment_status", "paid")
        except Exception:
            pass


def vendor_iban_map(
    db: Session,
    *,
    workspace_id: str,
    company_id: str,
    vendor_names: list[str],
) -> dict[str, str | None]:
    names = {n.strip().lower() for n in vendor_names if n}
    if not names:
        return {}
    rows = (
        db.query(ApVendor)
        .filter(ApVendor.tenant_id == workspace_id, ApVendor.company_id == company_id)
        .all()
    )
    out: dict[str, str | None] = {}
    for v in rows:
        key = (v.name or "").strip().lower()
        if key not in names:
            continue
        ex = v.extra if isinstance(v.extra, dict) else {}
        iban = ex.get("iban") or ex.get("vendor_iban") or ex.get("bank_iban") or None
        out[key] = str(iban).strip() if iban else None
    return out


def _supabase_open_for_payment(row: dict[str, Any]) -> bool:
    """Mirror InvoiceFlow open-for-payment; require Approved/Posted-like status."""
    status = str(row.get("status") or "").strip().lower()
    payment_status = str(row.get("payment_status") or "").strip().lower()
    if status in {"paid", "rejected"}:
        return False
    if payment_status in {"paid", "cancelled", "canceled"}:
        return False
    if status in {"approved", "posted"}:
        return True
    if "approv" in status:
        return True
    # Explicit GL-posted flag from InvoiceFlow
    if row.get("je_posted") is True:
        return True
    return False


def _assert_company_in_workspace(company_id: str, workspace_id: str) -> None:
    """Fail-closed: company must belong to the payment-run workspace."""
    from app.services.ap_settlement_service import fetch_company_workspace_id

    company_ws = fetch_company_workspace_id(company_id)
    if not company_ws:
        raise ValueError(
            "WORKSPACE_UNVERIFIED: cannot verify company workspace ownership for eligibility"
        )
    if company_ws != workspace_id:
        raise ValueError(
            "WORKSPACE_MISMATCH: company does not belong to the requested workspace"
        )


def _invoice_in_workspace(row: dict[str, Any], workspace_id: str, company_id: str) -> bool:
    """Row-level tenancy: require company_id; honour invoice.workspace_id when set."""
    row_company = str(row.get("company_id") or "").strip()
    if not row_company or row_company != company_id:
        return False
    row_ws = str(row.get("workspace_id") or "").strip()
    if row_ws and row_ws != workspace_id:
        return False
    return True


def _assert_single_updated_row(res: Any, *, invoice_id: str, scope: str) -> None:
    rows = list(getattr(res, "data", None) or [])
    if len(rows) == 0:
        raise SupabaseSyncUpdateError(
            "SYNC_ZERO_ROWS",
            f"Supabase payment-status update matched zero invoices for {invoice_id} ({scope})",
        )
    if len(rows) > 1:
        raise SupabaseSyncUpdateError(
            "SYNC_MULTIPLE_ROWS",
            f"Supabase payment-status update matched {len(rows)} invoices for {invoice_id} ({scope})",
        )


def _fetch_invoice_ownership(invoice_id: str) -> dict[str, Any] | None:
    """Load company_id / workspace_id for a Supabase invoice (ownership check)."""
    from app.core.supabase import get_supabase

    sb = get_supabase()
    try:
        res = (
            sb.table("invoices")
            .select("id,company_id,workspace_id")
            .eq("id", invoice_id)
            .limit(1)
            .execute()
        )
    except Exception as exc:
        msg = str(exc).lower()
        if "workspace_id" in msg and (
            "column" in msg or "schema" in msg or "could not find" in msg
        ):
            res = (
                sb.table("invoices")
                .select("id,company_id")
                .eq("id", invoice_id)
                .limit(1)
                .execute()
            )
        else:
            raise
    rows = list(getattr(res, "data", None) or [])
    return rows[0] if rows else None


def _assert_invoice_owned_for_sync(
    inv: dict[str, Any] | None,
    *,
    invoice_id: str,
    company_id: str,
    workspace_id: str,
) -> None:
    """Fail-closed ownership before any company-only sync update."""
    if not inv:
        raise SupabaseSyncUpdateError(
            "SYNC_INVOICE_NOT_FOUND",
            f"Cannot verify ownership for invoice {invoice_id} before sync update",
        )
    inv_company = str(inv.get("company_id") or "").strip()
    if not inv_company or inv_company != company_id:
        raise SupabaseSyncUpdateError(
            "SYNC_COMPANY_MISMATCH",
            f"Invoice {invoice_id} company_id does not match payment-run company",
        )
    inv_ws = str(inv.get("workspace_id") or "").strip()
    if inv_ws and inv_ws != workspace_id:
        raise SupabaseSyncUpdateError(
            "SYNC_WORKSPACE_MISMATCH",
            f"Invoice {invoice_id} workspace_id={inv_ws} does not match "
            f"requested workspace {workspace_id}; refusing company-only sync",
        )


def _mark_invoice_payment_status(
    *,
    invoice_id: str,
    company_id: str,
    workspace_id: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Update Supabase payment status; require exactly one matching row.

    Uses ``select('id')`` so PostgREST returns the updated representation.

    - company + workspace filter is preferred.
    - Zero rows with that filter → sync failure (no company-only fallback).
    - Multiple rows → integrity failure.
    - Company-only fallback is allowed only when ``invoices.workspace_id`` is a
      missing schema column, and only after confirming invoice ownership.
    """
    from app.core.supabase import get_supabase

    sb = get_supabase()

    def _update_with_filters(**filters: str):
        q = sb.table("invoices").update(payload)
        for col, val in filters.items():
            q = q.eq(col, val)
        return q.select("id").execute()

    def _company_only_after_ownership() -> dict[str, Any]:
        inv = _fetch_invoice_ownership(invoice_id)
        _assert_invoice_owned_for_sync(
            inv,
            invoice_id=invoice_id,
            company_id=company_id,
            workspace_id=workspace_id,
        )
        # The invoice carries no workspace here, so the company must prove it.
        try:
            _assert_company_in_workspace(company_id, workspace_id)
        except ValueError as exc:
            raise SupabaseSyncUpdateError(
                "SYNC_WORKSPACE_MISMATCH",
                f"Company {company_id} is not in workspace {workspace_id}; refusing company-only sync",
            ) from exc
        res = _update_with_filters(id=invoice_id, company_id=company_id)
        _assert_single_updated_row(res, invoice_id=invoice_id, scope="company-only")
        return {"ok": True, "invoice_id": invoice_id, "rows": 1, "scope": "company-only"}

    try:
        res = _update_with_filters(
            id=invoice_id, company_id=company_id, workspace_id=workspace_id
        )
    except Exception as ws_exc:
        msg = str(ws_exc).lower()
        if (
            "workspace_id" in msg
            and ("column" in msg or "schema" in msg or "could not find" in msg)
        ):
            # Schema lacks invoices.workspace_id — ownership-checked company-only only.
            return _company_only_after_ownership()
        raise

    rows = list(getattr(res, "data", None) or [])
    if len(rows) == 1:
        return {"ok": True, "invoice_id": invoice_id, "rows": 1, "scope": "company+workspace"}
    if len(rows) > 1:
        raise SupabaseSyncUpdateError(
            "SYNC_MULTIPLE_ROWS",
            f"Supabase payment-status update matched {len(rows)} invoices for {invoice_id} "
            "(company+workspace)",
        )
    # Zero rows with workspace filter: fail closed. Do NOT retry company-only —
    # that could update a cross-workspace invoice that shares the company_id.
    raise SupabaseSyncUpdateError(
        "SYNC_ZERO_ROWS",
        f"Supabase payment-status update matched zero invoices for {invoice_id} "
        "(company+workspace); refusing company-only fallback",
    )


def fetch_company_invoices(sb: Any, company_id: str, page_size: int = 1000) -> list[dict[str, Any]]:
    """Every invoice row of one company. Supabase returns at most 1,000 rows per request, so this reads page by
    page; it reads all columns because optional ones (category, property_id) do not exist in every project."""
    rows: list[dict[str, Any]] = []
    while True:
        page = list(
            sb.table("invoices").select("*").eq("company_id", company_id).order("id")
            .range(len(rows), len(rows) + page_size - 1).execute().data or []
        )
        rows += page
        if len(page) < page_size:
            return rows


def list_eligible_invoices(
    db: Session,
    *,
    workspace_id: str,
    company_id: str,
    due_from: date | None = None,
    due_to: date | None = None,
    vendor_search: str | None = None,
    amount_min: float | None = None,
    amount_max: float | None = None,
    category: str | None = None,
    property_id: str | None = None,
) -> list[dict[str, Any]]:
    """Slice 1: authoritative eligibility from Supabase `invoices` (not RDS-only).

    Tenancy: company must belong to ``workspace_id`` via ``companies.workspace_id``.
    Invoices are then filtered by ``company_id``; optional ``invoices.workspace_id``
    must match when present. Rows missing ``company_id`` are excluded.
    """
    from app.core.supabase import get_supabase

    workspace_id = (workspace_id or "").strip()
    company_id = (company_id or "").strip()
    if not workspace_id or not company_id:
        raise ValueError("workspace_id and company_id are required for eligibility")
    _assert_company_in_workspace(company_id, workspace_id)

    rows = fetch_company_invoices(get_supabase(), company_id)
    outstanding = _supporting_outstanding(db, workspace_id=workspace_id, company_id=company_id)
    out: list[dict[str, Any]] = []
    today = date.today()
    cat_filter = (category or "").strip().lower()
    prop_filter = (property_id or "").strip().lower()
    vendor_q = (vendor_search or "").strip().lower()

    for row in rows:
        if not _invoice_in_workspace(row, workspace_id, company_id):
            continue
        if not _supabase_open_for_payment(row):
            continue
        due = None
        raw_due = row.get("due_date")
        if raw_due:
            try:
                due = date.fromisoformat(str(raw_due)[:10])
            except ValueError:
                due = None
        if due_from and due and due < due_from:
            continue
        if due_to and due and due > due_to:
            continue
        vendor_name = str(row.get("vendor_name") or "")
        if vendor_q and vendor_q not in vendor_name.lower():
            continue
        gross = _f(row.get("total_amount"))
        if amount_min is not None and gross < amount_min:
            continue
        if amount_max is not None and gross > amount_max:
            continue
        cat = str(row.get("category") or "Uncategorized")
        if cat_filter and cat_filter not in {"all", ""} and cat.lower() != cat_filter:
            continue
        prop_id = str(row.get("property_id") or "").strip() or None
        prop_label = str(row.get("property_name") or "")
        if prop_filter and prop_filter not in {"all", ""}:
            hay = f"{prop_id or ''} {prop_label}".lower()
            if prop_filter not in hay:
                continue
        inv_date = None
        raw_inv = row.get("invoice_date")
        if raw_inv:
            try:
                inv_date = date.fromisoformat(str(raw_inv)[:10])
            except ValueError:
                inv_date = None
        vat = _f(row.get("vat_amount"))
        net = _f(row.get("net_amount"))
        if net <= 0:
            net = max(0.0, gross - vat)
        # Exclude fully settled / paid; keep partial (payment_status=partial) eligible.
        if str(row.get("payment_status") or "").strip().lower() == "paid":
            continue
        # The amount payable is what the subledger still owes, not the invoice total.
        payable = outstanding.get(str(row.get("invoice_number") or ""))
        if payable is not None:
            if payable <= 0.009:
                continue
            if gross > 0 and payable < gross:
                vat = round(vat * payable / gross, 2)
                net = round(payable - vat, 2)
                gross = payable
        out.append(
            {
                "id": row.get("id"),
                "invoice_number": row.get("invoice_number"),
                "vendor_name": vendor_name,
                "due_date": due.isoformat() if due else None,
                "invoice_date": inv_date.isoformat() if inv_date else None,
                "amount": gross,
                "net_amount": net,
                "vat_amount": vat,
                "days_overdue": _days_overdue(due, today),
                "discount_available": None,
                "category": cat,
                "property_id": prop_id,
                "property_name": prop_label or None,
                "currency": row.get("currency") or "AED",
                "status": row.get("status"),
                "payment_status": row.get("payment_status") or "unpaid",
                "source": "supabase",
                "workspace_id": workspace_id,
                "company_id": company_id,
            }
        )
    out.sort(key=lambda r: r.get("due_date") or "9999-99-99")
    return out


def _supporting_outstanding(db: Session, *, workspace_id: str, company_id: str) -> dict[str, float]:
    """Outstanding per invoice number from the supporting AP subledger (newest row wins, as settlement does)."""
    from app.models.uae_ap import UAEPurchaseInvoice

    rows = (
        db.query(UAEPurchaseInvoice.invoice_number, UAEPurchaseInvoice.outstanding)
        .filter(UAEPurchaseInvoice.tenant_id == workspace_id, UAEPurchaseInvoice.company_id == company_id)
        .order_by(UAEPurchaseInvoice.created_at.asc())
        .all()
    )
    return {str(number): round(_f(amount), 2) for number, amount in rows if number}


def _invoices_in_open_runs(db: Session, *, workspace_id: str, company_id: str, invoice_ids: list[str]) -> dict[str, str]:
    """Invoice id -> run number for runs that can still pay it (each approved run exports its own bank file)."""
    rows = (
        db.query(ApPaymentRunItem.invoice_id, ApPaymentRun.run_number)
        .join(ApPaymentRun, ApPaymentRun.id == ApPaymentRunItem.payment_run_id)
        .filter(
            ApPaymentRun.workspace_id == workspace_id,
            ApPaymentRun.company_id == company_id,
            ApPaymentRun.status.in_(["draft", "pending_approval", "approved"]),
            ApPaymentRunItem.invoice_id.in_(invoice_ids),
        )
        .all()
    )
    return {str(iid): str(number) for iid, number in rows}


def _lock_company_runs(db: Session, company_id: str) -> None:
    """Serialise run creation per company so two requests cannot both claim an invoice or run number."""
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"ap_payment_run:{company_id}"})


def next_run_number(db: Session, workspace_id: str, company_id: str) -> str:
    year = datetime.utcnow().year
    prefix = f"PR-{year}-"
    count = (
        db.query(ApPaymentRun)
        .filter(
            ApPaymentRun.workspace_id == workspace_id,
            ApPaymentRun.company_id == company_id,
            ApPaymentRun.run_number.like(f"{prefix}%"),
        )
        .count()
    )
    return f"{prefix}{count + 1:03d}"


def create_payment_run(
    db: Session,
    *,
    workspace_id: str,
    company_id: str,
    invoice_ids: list[str],
    created_by: str | None,
    payment_date: date | None = None,
    bank_account: str | None = None,
    notes: str | None = None,
) -> ApPaymentRun:
    """Create draft run from Supabase invoice ids (authoritative InvoiceFlow store)."""
    ensure_payment_runs_table()
    ids = list(dict.fromkeys(str(i).strip() for i in invoice_ids if str(i).strip()))
    if not ids:
        raise ValueError("invoice_ids required")
    _lock_company_runs(db, company_id)
    claimed = _invoices_in_open_runs(db, workspace_id=workspace_id, company_id=company_id, invoice_ids=ids)
    if claimed:
        iid, number = next(iter(claimed.items()))
        raise ValueError(f"Invoice {iid} is already in open payment run {number}")

    eligible = {
        str(r["id"]): r
        for r in list_eligible_invoices(db, workspace_id=workspace_id, company_id=company_id)
        if r.get("id")
    }
    selected: list[dict[str, Any]] = []
    for iid in ids:
        row = eligible.get(iid)
        if not row:
            raise ValueError(
                f"Invoice {iid} is not eligible (must be approved/posted and unpaid in Supabase)"
            )
        selected.append(row)

    total_gross = sum(_f(i.get("amount")) for i in selected)
    total_vat = sum(_f(i.get("vat_amount")) for i in selected)
    total_net = sum(_f(i.get("net_amount")) for i in selected)

    run = ApPaymentRun(
        id=str(uuid.uuid4()),
        run_number=next_run_number(db, workspace_id, company_id),
        workspace_id=workspace_id,
        company_id=company_id,
        created_by=created_by,
        created_at=datetime.utcnow(),
        status="draft",
        payment_date=payment_date or date.today(),
        bank_account=(bank_account or "").strip() or CASH_BANK_CODE,
        notes=(notes or "").strip() or None,
        total_invoices=len(selected),
        total_net_aed=round(total_net, 2),
        total_vat_aed=round(total_vat, 2),
        total_gross_aed=round(total_gross, 2),
        invoice_ids=[str(i["id"]) for i in selected],
        extra={
            "invoice_source": "supabase",
            "line_details": {
                str(i["id"]): {
                    "invoice_number": i.get("invoice_number"),
                    "net_amount": _f(i.get("net_amount")),
                    "vat_amount": _f(i.get("vat_amount")),
                    "gross_amount": _f(i.get("amount")),
                    "vendor_name": i.get("vendor_name"),
                }
                for i in selected
            },
        },
    )
    db.add(run)
    db.flush()
    for inv in selected:
        db.add(
            ApPaymentRunItem(
                id=str(uuid.uuid4()),
                payment_run_id=run.id,
                invoice_id=str(inv["id"]),
                vendor_name=inv.get("vendor_name"),
                amount_aed=round(_f(inv.get("amount")), 2),
                property_id=inv.get("property_id"),
                created_at=datetime.utcnow(),
            )
        )
    db.commit()
    db.refresh(run)
    return run


def get_run(
    db: Session,
    *,
    run_id: str,
    workspace_id: str,
    company_id: str | None = None,
) -> ApPaymentRun | None:
    ensure_payment_runs_table()
    q = db.query(ApPaymentRun).filter(
        ApPaymentRun.id == run_id,
        ApPaymentRun.workspace_id == workspace_id,
    )
    if company_id:
        q = q.filter(ApPaymentRun.company_id == company_id)
    return q.first()


def list_runs(
    db: Session,
    *,
    workspace_id: str,
    company_id: str,
    status: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> list[ApPaymentRun]:
    ensure_payment_runs_table()
    q = db.query(ApPaymentRun).filter(
        ApPaymentRun.workspace_id == workspace_id,
        ApPaymentRun.company_id == company_id,
    )
    if status and status.lower() != "all":
        q = q.filter(ApPaymentRun.status == status.lower())
    if date_from:
        q = q.filter(ApPaymentRun.created_at >= datetime.combine(date_from, datetime.min.time()))
    if date_to:
        q = q.filter(ApPaymentRun.created_at <= datetime.combine(date_to, datetime.max.time()))
    return q.order_by(ApPaymentRun.created_at.desc()).all()


def invoices_for_run(db: Session, run: ApPaymentRun) -> list[ApInvoice]:
    ids = list(run.invoice_ids or [])
    if not ids:
        return []
    rows = (
        db.query(ApInvoice)
        .filter(
            ApInvoice.tenant_id == run.workspace_id,
            ApInvoice.company_id == run.company_id,
            ApInvoice.id.in_(ids),
        )
        .all()
    )
    by_id = {r.id: r for r in rows}
    return [by_id[i] for i in ids if i in by_id]


def run_to_dict(run: ApPaymentRun, invoices: list[ApInvoice] | None = None) -> dict[str, Any]:
    vendor_count = len({(i.vendor_name or "").strip().lower() for i in (invoices or []) if i.vendor_name})
    if invoices is None:
        vendor_count = 0
    return {
        "id": run.id,
        "run_number": run.run_number,
        "workspace_id": run.workspace_id,
        "company_id": run.company_id,
        "created_by": run.created_by,
        "created_at": run.created_at.isoformat() if run.created_at else None,
        "submitted_at": run.submitted_at.isoformat() if run.submitted_at else None,
        "approved_by": run.approved_by,
        "approved_at": run.approved_at.isoformat() if run.approved_at else None,
        "executed_at": run.executed_at.isoformat() if run.executed_at else None,
        "status": run.status,
        "rejection_reason": run.rejection_reason,
        "payment_date": run.payment_date.isoformat() if getattr(run, "payment_date", None) else None,
        "bank_account": getattr(run, "bank_account", None),
        "notes": getattr(run, "notes", None),
        "total_invoices": run.total_invoices,
        "invoice_count": run.total_invoices,
        "vendor_count": vendor_count,
        "total_net_aed": _f(run.total_net_aed),
        "total_vat_aed": _f(run.total_vat_aed),
        "total_gross_aed": _f(run.total_gross_aed),
        "total_amount_aed": _f(run.total_gross_aed),
        "invoice_ids": list(run.invoice_ids or []),
        "journal_entry_id": run.journal_entry_id,
    }


def invoice_row_dict(inv: ApInvoice) -> dict[str, Any]:
    return {
        "id": inv.id,
        "invoice_number": inv.invoice_number,
        "vendor_name": inv.vendor_name,
        "due_date": inv.due_date.isoformat() if inv.due_date else None,
        "amount": _f(inv.total_amount),
        "amount_aed": _f(inv.total_amount),
        "net_amount": _net_amount(inv),
        "vat_amount": _vat_amount(inv),
        "days_overdue": _days_overdue(inv.due_date),
        "discount_available": _discount_available(inv),
        "category": _category(inv),
        "property_id": _property_id(inv),
        "property_name": _property_label(inv),
        "status": inv.status,
        "payment_status": _payment_status(inv),
        "currency": inv.currency or "AED",
    }


def submit_run(db: Session, run: ApPaymentRun) -> ApPaymentRun:
    if run.status != "draft":
        raise ValueError("Only DRAFT runs can be submitted")
    run.status = "pending_approval"
    run.submitted_at = datetime.utcnow()
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


def approve_run(db: Session, run: ApPaymentRun, *, approved_by: str | None) -> ApPaymentRun:
    if run.status != "pending_approval":
        raise ValueError("Only PENDING_APPROVAL runs can be approved")
    actor = (approved_by or "").strip().lower()
    creator = (run.created_by or "").strip().lower()
    if actor and creator and actor == creator:
        raise ValueError("Maker-checker: approver must be different from the creator")
    run.status = "approved"
    run.approved_by = approved_by
    run.approved_at = datetime.utcnow()
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


def cancel_run(db: Session, run: ApPaymentRun, *, cancelled_by: str | None = None) -> ApPaymentRun:
    if run.status in {"executed", "executed_sync_pending", "execute_aborted", "cancelled"}:
        raise ValueError("Executed or already cancelled runs cannot be cancelled")
    run.status = "cancelled"
    ex = run.extra if isinstance(run.extra, dict) else {}
    ex = dict(ex or {})
    ex["cancelled_by"] = cancelled_by
    ex["cancelled_at"] = datetime.utcnow().isoformat()
    run.extra = ex
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


def monthly_dashboard_stats(
    db: Session,
    *,
    workspace_id: str,
    company_id: str,
    as_of: date | None = None,
) -> dict[str, Any]:
    ensure_payment_runs_table()
    today = as_of or date.today()
    month_start = today.replace(day=1)
    week_end = today + timedelta(days=(6 - today.weekday()))
    runs = (
        db.query(ApPaymentRun)
        .filter(
            ApPaymentRun.workspace_id == workspace_id,
            ApPaymentRun.company_id == company_id,
        )
        .all()
    )
    executed = 0
    total_paid = 0.0
    pending = 0
    scheduled_week = 0
    for run in runs:
        st = str(run.status or "").lower()
        created = run.created_at.date() if run.created_at else None
        pay_d = run.payment_date if getattr(run, "payment_date", None) else created
        if st == "executed" and run.executed_at and run.executed_at.date() >= month_start:
            executed += 1
            total_paid += _f(run.total_gross_aed)
        if st == "pending_approval":
            pending += 1
        if st in {"draft", "pending_approval", "approved"} and pay_d and today <= pay_d <= week_end:
            scheduled_week += 1
    return {
        "runs_executed": executed,
        "total_paid_aed": round(total_paid, 2),
        "pending_approval": pending,
        "scheduled_this_week": scheduled_week,
        "month": month_start.strftime("%Y-%m"),
    }


def reject_run(
    db: Session,
    run: ApPaymentRun,
    *,
    reason: str,
    rejected_by: str | None = None,
) -> ApPaymentRun:
    if run.status != "pending_approval":
        raise ValueError("Only PENDING_APPROVAL runs can be rejected")
    run.status = "rejected"
    run.rejection_reason = (reason or "").strip() or "Rejected"
    ex = run.extra if isinstance(run.extra, dict) else {}
    ex = dict(ex or {})
    ex["rejected_by"] = rejected_by
    ex["rejected_at"] = datetime.utcnow().isoformat()
    run.extra = ex
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


def execute_run(db: Session, run: ApPaymentRun) -> ApPaymentRun:
    """Settle each run item via shared AP settlement (Dr 3001 / Cr bank)."""
    if run.status != "approved":
        raise ValueError("Only APPROVED runs can be executed")

    ensure_payment_runs_table()
    items = (
        db.query(ApPaymentRunItem)
        .filter(ApPaymentRunItem.payment_run_id == run.id)
        .all()
    )
    if not items and run.invoice_ids:
        # Reconstruct lightweight items from stored ids if orphaned.
        for iid in list(run.invoice_ids or []):
            items.append(
                ApPaymentRunItem(
                    id=str(uuid.uuid4()),
                    payment_run_id=run.id,
                    invoice_id=str(iid),
                    vendor_name=None,
                    amount_aed=None,
                    created_at=datetime.utcnow(),
                )
            )

    if not items:
        raise ValueError("No invoices found on this payment run")

    from app.services.ap_settlement_service import ApSettlementError, settle_ap_invoice

    # Fail-closed bank selection: blank → default 1002 inside settle; invalid explicit → reject.
    selected_bank = (run.bank_account or "").strip() or None

    payment_date = run.payment_date or date.today()
    je_ids: list[str] = []
    settled_amount = 0.0
    sync_failures: list[dict[str, Any]] = []
    settlements: dict[str, Any] = {}

    for item in items:
        iid = str(item.invoice_id or "").strip()
        if not iid:
            continue
        # Do NOT pass original invoice total — settle uses current outstanding.
        try:
            result = settle_ap_invoice(
                db,
                tenant_id=run.workspace_id,
                company_id=run.company_id,
                invoice_id=iid,
                amount=None,
                payment_reference=run.run_number,
                payment_date=payment_date,
                idempotency_key=f"{run.run_number}:{iid}",
                bank_account_code=selected_bank,
                actor=run.approved_by or run.created_by,
            )
        except ApSettlementError as exc:
            # Partial progress recorded before fail-closed abort.
            ex = run.extra if isinstance(run.extra, dict) else {}
            ex = dict(ex or {})
            ex["settlement_journal_entry_ids"] = je_ids
            ex["settled_amount_aed"] = round(settled_amount, 2)
            ex["settlements"] = settlements
            ex["execute_aborted"] = {
                "invoice_id": iid,
                "code": exc.code,
                "message": exc.message,
                "at": datetime.utcnow().isoformat() + "Z",
            }
            # Any prior successful settlement → distinct aborted state (not approved).
            if settlements or je_ids:
                run.status = "execute_aborted"
                run.executed_at = run.executed_at or datetime.utcnow()
                ex["sync_status"] = "aborted_partial"
            run.extra = ex
            db.add(run)
            db.commit()
            raise ValueError(f"{exc.code}: {exc.message}") from exc

        if result.get("journal_entry_id"):
            je_ids.append(str(result["journal_entry_id"]))
        paid_amt = _f(result.get("amount"))
        settled_amount += paid_amt
        settlements[iid] = {
            "amount_settled": paid_amt,
            "journal_entry_id": result.get("journal_entry_id"),
            "fully_settled": result.get("fully_settled") is True,
            "outstanding_before": result.get("outstanding_before"),
            "outstanding_after": result.get("outstanding_after"),
            "bank_account_code": result.get("bank_account_code") or selected_bank or CASH_BANK_CODE,
            "duplicate": bool(result.get("duplicate")),
        }

        if result.get("fully_settled") is True:
            try:
                _mark_invoice_payment_status(
                    invoice_id=iid,
                    company_id=run.company_id,
                    workspace_id=run.workspace_id,
                    payload={
                        "payment_status": "paid",
                        "status": "Paid",
                        "paid_at": datetime.utcnow().isoformat(),
                        "payment_reference": run.run_number,
                    },
                )
            except Exception as sync_exc:
                logger.exception("Supabase mark paid failed for %s after settlement", iid)
                sync_failures.append(
                    {
                        "invoice_id": iid,
                        "error": str(sync_exc),
                        "retryable": True,
                        "journal_entry_id": result.get("journal_entry_id"),
                        "target_payment_status": "paid",
                        "fully_settled": True,
                    }
                )
            else:
                rds = (
                    db.query(ApInvoice)
                    .filter(
                        ApInvoice.id == iid,
                        ApInvoice.tenant_id == run.workspace_id,
                        ApInvoice.company_id == run.company_id,
                    )
                    .first()
                )
                if rds is not None:
                    mark_invoice_paid(rds, run_id=run.id, run_number=run.run_number)
                    db.add(rds)
        elif result.get("fully_settled") is False:
            try:
                _mark_invoice_payment_status(
                    invoice_id=iid,
                    company_id=run.company_id,
                    workspace_id=run.workspace_id,
                    payload={
                        "payment_status": "partial",
                        "payment_reference": run.run_number,
                    },
                )
            except Exception as sync_exc:
                sync_failures.append(
                    {
                        "invoice_id": iid,
                        "error": str(sync_exc),
                        "retryable": True,
                        "journal_entry_id": result.get("journal_entry_id"),
                        "target_payment_status": "partial",
                        "fully_settled": False,
                    }
                )

    run.executed_at = datetime.utcnow()
    run.journal_entry_id = je_ids[-1] if je_ids else None
    ex = run.extra if isinstance(run.extra, dict) else {}
    ex = dict(ex or {})
    ex["settlement_journal_entry_ids"] = je_ids
    ex["settled_amount_aed"] = round(settled_amount, 2)
    ex["settlements"] = settlements
    if sync_failures:
        run.status = "executed_sync_pending"
        ex["supabase_sync_failures"] = sync_failures
        ex["sync_status"] = "failed_retryable"
    else:
        run.status = "executed"
        ex["sync_status"] = "ok"
        ex.pop("supabase_sync_failures", None)
    run.extra = ex
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


def retry_supabase_sync(db: Session, run: ApPaymentRun) -> ApPaymentRun:
    """Retry failed Supabase payment-status updates only — never create another JE."""
    if run.status != "executed_sync_pending":
        raise ValueError("Only executed_sync_pending runs can retry Supabase sync")

    ensure_payment_runs_table()
    ex = dict(run.extra or {}) if isinstance(run.extra, dict) else {}
    failures = list(ex.get("supabase_sync_failures") or [])
    if not failures:
        run.status = "executed"
        ex["sync_status"] = "ok"
        run.extra = ex
        db.add(run)
        db.commit()
        db.refresh(run)
        return run

    settlements = ex.get("settlements") if isinstance(ex.get("settlements"), dict) else {}
    remaining: list[dict[str, Any]] = []
    succeeded: list[str] = []

    for fail in failures:
        iid = str(fail.get("invoice_id") or "").strip()
        if not iid:
            continue
        meta = settlements.get(iid) or {}
        fully = fail.get("fully_settled")
        if fully is None:
            fully = meta.get("fully_settled")
        target = str(fail.get("target_payment_status") or ("paid" if fully else "partial"))
        if target == "paid":
            payload = {
                "payment_status": "paid",
                "status": "Paid",
                "paid_at": datetime.utcnow().isoformat(),
                "payment_reference": run.run_number,
            }
        else:
            payload = {
                "payment_status": "partial",
                "payment_reference": run.run_number,
            }
        try:
            _mark_invoice_payment_status(
                invoice_id=iid,
                company_id=run.company_id,
                workspace_id=run.workspace_id,
                payload=payload,
            )
            succeeded.append(iid)
            if target == "paid":
                rds = (
                    db.query(ApInvoice)
                    .filter(
                        ApInvoice.id == iid,
                        ApInvoice.tenant_id == run.workspace_id,
                        ApInvoice.company_id == run.company_id,
                    )
                    .first()
                )
                if rds is not None:
                    mark_invoice_paid(rds, run_id=run.id, run_number=run.run_number)
                    db.add(rds)
        except Exception as sync_exc:
            logger.exception("Supabase sync retry failed for %s", iid)
            remaining.append(
                {
                    **fail,
                    "error": str(sync_exc),
                    "retryable": True,
                    "last_retry_at": datetime.utcnow().isoformat() + "Z",
                }
            )

    attempts = list(ex.get("sync_retry_attempts") or [])
    attempts.append(
        {
            "at": datetime.utcnow().isoformat() + "Z",
            "retried": [str(f.get("invoice_id")) for f in failures],
            "succeeded": succeeded,
            "still_failed": [str(r.get("invoice_id")) for r in remaining],
        }
    )
    ex["sync_retry_attempts"] = attempts

    if remaining:
        run.status = "executed_sync_pending"
        ex["supabase_sync_failures"] = remaining
        ex["sync_status"] = "failed_retryable"
    else:
        run.status = "executed"
        ex["sync_status"] = "ok"
        ex.pop("supabase_sync_failures", None)

    run.extra = ex
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


def _settled_amount_for_item(run: ApPaymentRun, invoice_id: str) -> float | None:
    ex = run.extra if isinstance(run.extra, dict) else {}
    settlements = ex.get("settlements") if isinstance(ex, dict) else None
    if isinstance(settlements, dict):
        meta = settlements.get(str(invoice_id)) or {}
        if meta.get("amount_settled") is not None:
            return _f(meta.get("amount_settled"))
    return None


def _run_items(db: Session, run: ApPaymentRun) -> list[ApPaymentRunItem]:
    return (
        db.query(ApPaymentRunItem)
        .filter(ApPaymentRunItem.payment_run_id == run.id)
        .all()
    )


def build_bank_file_csv(db: Session, run: ApPaymentRun) -> str:
    if run.status == "execute_aborted":
        raise ValueError(
            "Bank file blocked: payment run is execute_aborted after partial settlement. "
            "Reconcile remaining invoices before exporting."
        )
    ex = run.extra if isinstance(run.extra, dict) else {}
    has_settlements = bool(ex.get("settlements"))
    if run.status == "approved" and has_settlements:
        raise ValueError(
            "Bank file blocked: settlements already recorded on an approved run; "
            "refuse original item amounts"
        )

    items = _run_items(db, run)
    ibans = vendor_iban_map(
        db,
        workspace_id=run.workspace_id,
        company_id=run.company_id,
        vendor_names=[i.vendor_name for i in items if i.vendor_name],
    )
    payment_date = (run.executed_at.date() if run.executed_at else date.today()).isoformat()
    executed = run.status in {"executed", "executed_sync_pending"}
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["vendor_name", "vendor_iban", "amount", "reference", "payment_date"])
    for item in items:
        key = (item.vendor_name or "").strip().lower()
        settled = _settled_amount_for_item(run, str(item.invoice_id))
        if executed or has_settlements:
            if settled is None:
                raise ValueError(
                    f"Missing recorded settlement amount for invoice {item.invoice_id}; "
                    "bank file refuses original run-item amount after any settlement"
                )
            amount = settled
        else:
            amount = _f(item.amount_aed)
        writer.writerow(
            [
                item.vendor_name or "",
                ibans.get(key) or "",
                f"{amount:.2f}",
                item.invoice_id or run.run_number,
                payment_date,
            ]
        )
    return buf.getvalue()


def build_remittance_csv(db: Session, run: ApPaymentRun) -> str:
    items = _run_items(db, run)
    details = {}
    if isinstance(run.extra, dict):
        details = run.extra.get("line_details") or {}
    payment_date = (run.executed_at.date() if run.executed_at else date.today()).isoformat()
    executed = run.status in {"executed", "executed_sync_pending"}
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "run_number",
            "payment_date",
            "invoice_number",
            "invoice_id",
            "vendor_name",
            "invoice_net_amount",
            "invoice_vat_amount",
            "invoice_gross_amount",
            "amount_paid",
            "currency",
        ]
    )
    for item in items:
        meta = details.get(str(item.invoice_id), {}) if isinstance(details, dict) else {}
        net = _f(meta.get("net_amount"))
        vat = _f(meta.get("vat_amount"))
        gross = _f(meta.get("gross_amount") if meta.get("gross_amount") is not None else item.amount_aed)
        if net <= 0 and gross > 0:
            net = max(0.0, gross - vat)
        settled = _settled_amount_for_item(run, str(item.invoice_id))
        if executed and settled is None:
            raise ValueError(
                f"Missing recorded settlement amount for invoice {item.invoice_id}; "
                "remittance refuses to treat invoice gross as amount paid"
            )
        amount_paid = settled if settled is not None else 0.0
        writer.writerow(
            [
                run.run_number,
                payment_date,
                meta.get("invoice_number") or "",
                item.invoice_id,
                item.vendor_name or meta.get("vendor_name") or "",
                f"{net:.2f}",
                f"{vat:.2f}",
                f"{gross:.2f}",
                f"{amount_paid:.2f}",
                "AED",
            ]
        )
    return buf.getvalue()


def default_due_window() -> tuple[date, date]:
    today = date.today()
    return today, today + timedelta(days=7)
