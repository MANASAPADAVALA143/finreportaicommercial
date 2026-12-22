"""Gnanova Finance Demo LLC — an integrated, clearly-labelled demo company.

Creates ONE new workspace owned by the caller. It never writes into an existing workspace.

Everything is posted through the application's own services so the four finance modules
(AP, AR, Working Capital, CFO statements) read the same ledger:

  AR  : create_draft_sales_invoice -> post_sales_invoice_to_gl_and_tax -> record_ar_receipt /
        post_unallocated_receipt -> apply_cash
  AP  : post_invoice_to_gl_and_tax -> settle_ap_invoice
  GL  : create_journal_entry (capital, payroll, rent, utilities, PPE, depreciation)
  FP&A: fpa_master_data rows carrying GL account codes (budget)

Safety properties
  * Idempotent: the workspace / company ids are derived from the owner id (uuid5); a repeat call
    returns the existing demo and writes nothing.
  * Labelled: workspaces.industry_label == "DEMO", name ends "(DEMO)", every reference "DEMO-*".
  * Deletion only removes a workspace carrying the DEMO label that the caller owns.
  * External isolation: demo postings must never reach the real Supabase (GulfTax / VAT return
    rows / invoice flags). The services call Supabase directly, so those few calls are intercepted
    *only for the demo workspace* (delegating untouched for every other tenant). See
    _isolated_external_calls().
  * No schema change. No production guard is relaxed: startup seeding and the ABC seed stay blocked.
"""
from __future__ import annotations

import contextlib
import json
import logging
import threading
import uuid
from datetime import date, timedelta
from typing import Any, Iterator

from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)

DEMO_NAME = "Gnanova Finance Demo LLC (DEMO)"
DEMO_LEGAL = "Gnanova Finance Demo LLC"
DEMO_LABEL = "DEMO"
DEMO_ACTOR = "DEMO-SEED"
BANK = "1002"

_NS = uuid.UUID("6f1d2c3a-4b5e-4f60-8a71-5d0e6f1d2c3a")

# AP invoice ids the settlement stand-in is allowed to answer for (demo only).
_DEMO_AP: dict[str, dict[str, Any]] = {}
_DEMO_COMPANIES: dict[str, str] = {}     # company_id -> workspace_id
_DEMO_WORKSPACES: set[str] = set()
# The stand-ins replace module attributes, which are process-wide: two overlapping seeds could
# restore them out of order and leave a wrapper installed. Serialise the patched section.
_PATCH_LOCK = threading.Lock()


class DemoSeedError(RuntimeError):
    pass


# ── identity ────────────────────────────────────────────────────────────────

def demo_workspace_id(owner_user_id: str) -> str:
    return str(uuid.uuid5(_NS, f"ws|{owner_user_id}"))


def demo_company_id(owner_user_id: str) -> str:
    return str(uuid.uuid5(_NS, f"co|{owner_user_id}"))


# ── external isolation ──────────────────────────────────────────────────────

@contextlib.contextmanager
def _isolated_external_calls(ws_id: str, company_id: str) -> Iterator[None]:
    """Serialised wrapper around the stand-ins (see _patched_external_calls)."""
    with _PATCH_LOCK, _patched_external_calls(ws_id, company_id):
        yield


@contextlib.contextmanager
def _patched_external_calls(ws_id: str, company_id: str) -> Iterator[None]:
    """Keep demo postings off the real Supabase without altering any service.

    Wrappers answer only for the demo workspace/company/invoice ids and delegate to the original
    function for every other caller, so concurrent real requests are unaffected.
    """
    from app.services import ap_invoice_post_service as ap_post
    from app.services import ap_settlement_service as ap_settle
    from app.services import ar_invoice_post_service as ar_post
    from app.services import gulftax_supabase as gts
    from app.services import gulftax_sync_service as gts_sync

    _DEMO_WORKSPACES.add(ws_id)
    _DEMO_COMPANIES[company_id] = ws_id

    orig_gts_fetch = gts_sync._fetch_invoice
    orig_erp = ap_post._push_to_erp_if_configured
    orig_vat = gts.insert_vat_return_entry
    orig_mark = gts.mark_invoice_je_posted
    orig_ar_sync = ar_post.sync_ar_invoice_to_gulftax
    orig_fetch = ap_settle.fetch_supabase_invoice
    orig_cws = ap_settle.fetch_company_workspace_id

    def vat(**kw):
        if kw.get("workspace_id") in _DEMO_WORKSPACES:
            return None
        return orig_vat(**kw)

    def mark(invoice_id, je_reference):
        if invoice_id in _DEMO_AP:
            return True
        return orig_mark(invoice_id, je_reference)

    def ar_sync(db, sales_invoice_id, cid, *a, **kw):
        if kw.get("workspace_id") in _DEMO_WORKSPACES or cid in _DEMO_COMPANIES:
            return {"ok": True, "skipped": True, "reason": "demo workspace: GulfTax sync not performed"}
        return orig_ar_sync(db, sales_invoice_id, cid, *a, **kw)

    def fetch(invoice_id):
        if invoice_id in _DEMO_AP:
            return dict(_DEMO_AP[invoice_id])
        return orig_fetch(invoice_id)

    def cws(company_id_):
        if company_id_ in _DEMO_COMPANIES:
            return _DEMO_COMPANIES[company_id_]
        return orig_cws(company_id_)

    def gts_fetch(invoice_id):
        if invoice_id in _DEMO_AP:
            return dict(_DEMO_AP[invoice_id])
        return orig_gts_fetch(invoice_id)

    def erp_push(invoice_id, invoice_number, vendor_name):
        if invoice_id in _DEMO_AP:
            return None          # never push demo bills to a connected Zoho / QuickBooks
        return orig_erp(invoice_id, invoice_number, vendor_name)

    gts_sync._fetch_invoice = gts_fetch
    ap_post._push_to_erp_if_configured = erp_push
    gts.insert_vat_return_entry = vat
    gts.mark_invoice_je_posted = mark
    ar_post.sync_ar_invoice_to_gulftax = ar_sync
    ap_settle.fetch_supabase_invoice = fetch
    ap_settle.fetch_company_workspace_id = cws
    try:
        yield
    finally:
        gts_sync._fetch_invoice = orig_gts_fetch
        ap_post._push_to_erp_if_configured = orig_erp
        gts.insert_vat_return_entry = orig_vat
        gts.mark_invoice_je_posted = orig_mark
        ar_post.sync_ar_invoice_to_gulftax = orig_ar_sync
        ap_settle.fetch_supabase_invoice = orig_fetch
        ap_settle.fetch_company_workspace_id = orig_cws


# ── scenario ────────────────────────────────────────────────────────────────

def _month_start(today: date, back: int) -> date:
    y, m = today.year, today.month - back
    while m <= 0:
        m += 12
        y -= 1
    return date(y, m, 1)


def _scenario(today: date) -> dict[str, Any]:
    d = lambda back, day: _month_start(today, back) + timedelta(days=day - 1)   # noqa: E731
    clamp = lambda x: min(x, today)                                               # noqa: E731
    customers = [
        ("Dubai Retail Group", "100111111100003"),
        ("Abu Dhabi Hotels LLC", "100222222200003"),
        ("Sharjah Construction Co", "100333333300003"),
        ("RAK Manufacturing FZE", "100444444400003"),
    ]
    vendors = ["Emirates Office Supplies", "Gulf IT Solutions", "Dubai Logistics Co", "Sharjah Steel Trading"]
    # (customer idx, months back, day, net amount, due-days, receipt plan)
    #   receipt plan: ("full"|"part"|"none", amount if part, months-back of receipt, day)
    invoices = [
        (0, 5, 5, 120000, 30, ("full", None, 4, 10)),
        (1, 5, 18, 80000, 30, ("full", None, 4, 25)),
        (2, 4, 6, 95000, 30, ("full", None, 3, 12)),
        (3, 4, 20, 60000, 30, ("part", 40000, 3, 28)),
        (0, 3, 8, 110000, 30, ("full", None, 2, 15)),
        (1, 3, 22, 70000, 30, ("none", None, 0, 0)),          # overdue
        (2, 2, 7, 130000, 30, ("part", 60000, 1, 14)),
        (3, 2, 19, 90000, 30, ("none", None, 0, 0)),          # overdue
        (0, 1, 9, 140000, 30, ("none", None, 0, 0)),
        (1, 1, 24, 85000, 30, ("none", None, 0, 0)),
        (2, 0, 3, 100000, 30, ("none", None, 0, 0)),
        (3, 0, 10, 75000, 45, ("none", None, 0, 0)),
    ]
    # (vendor idx, months back, day, net, gl code, paid?)
    bills = [
        (0, 5, 8, 18000, "7140", True), (1, 5, 20, 24000, "7001", True),
        (2, 4, 10, 30000, "7001", True), (3, 4, 22, 45000, "7001", True),
        (0, 3, 9, 15000, "7140", True), (1, 3, 24, 28000, "7150", True),
        (2, 2, 11, 36000, "7001", False), (3, 2, 21, 52000, "7001", False),
        (0, 1, 12, 17000, "7120", False), (1, 1, 26, 26000, "7140", False),
        (2, 0, 4, 38000, "7001", False), (3, 0, 12, 41000, "7001", False),
    ]
    return {"d": d, "clamp": clamp, "customers": customers, "vendors": vendors,
            "invoices": invoices, "bills": bills}


# ── main entry ──────────────────────────────────────────────────────────────

def find_demo_workspace(db: Session, owner_user_id: str):
    from app.models.workspace import Workspace

    ws = db.get(Workspace, demo_workspace_id(owner_user_id))
    return ws if ws is not None and (ws.industry_label or "") == DEMO_LABEL else None


def seed_demo_company(db: Session, *, owner_user_id: str, today: date | None = None) -> dict[str, Any]:
    """Create (once) and populate the demo workspace for `owner_user_id`."""
    from app.models.client_data import ApCompany
    from app.models.company_setup import UaeCompanyProfile
    from app.models.workspace import Workspace, WorkspaceMember, WorkspaceRole, WorkspaceVATSettings
    from app.services.uae_coa_service import seed_uae_chart_of_accounts

    today = today or date.today()
    ws_id = demo_workspace_id(owner_user_id)
    cid = demo_company_id(owner_user_id)

    existing = db.get(Workspace, ws_id)
    if existing is not None:
        if (existing.industry_label or "") != DEMO_LABEL:
            raise DemoSeedError("A non-demo workspace already holds the demo id; refusing to touch it.")
        return {"created": False, "workspace_id": ws_id, "company_id": cid,
                "message": "Demo workspace already exists; nothing was written."}

    ws = Workspace(
        id=ws_id, name=DEMO_NAME, legal_entity_name=DEMO_LEGAL, trn_number="100999999900003",
        country="UAE", currency="AED", fiscal_year_start_month=1, fiscal_year_end_month=12,
        industry="Trading", industry_label=DEMO_LABEL,
    )
    db.add(ws)
    db.flush()
    db.add(WorkspaceMember(id=str(uuid.uuid4()), workspace_id=ws_id, user_id=owner_user_id,
                           role=WorkspaceRole.owner))
    db.add(WorkspaceVATSettings(id=str(uuid.uuid4()), workspace_id=ws_id, entity_type="mainland",
                                vat_registered=True, standard_rate="5", filing_frequency="quarterly"))
    db.add(UaeCompanyProfile(id=cid, workspace_id=ws_id, company_name=DEMO_LEGAL,
                             trade_name=DEMO_NAME, legal_type="LLC", trn="100999999900003",
                             base_currency="AED", reporting_standard="IFRS", financial_year_start=1,
                             industry="Trading", status="active", setup_step=5, coa_option="default"))
    db.flush()
    db.add(ApCompany(id=cid, tenant_id=ws_id, name=DEMO_NAME, slug=f"demo-{cid[:8]}"))
    db.commit()
    seed_uae_chart_of_accounts(ws_id, db, company_id=cid)

    try:
        with _isolated_external_calls(ws_id, cid):
            summary = _populate(db, ws_id=ws_id, cid=cid, today=today)
    except Exception:
        db.rollback()
        # Roll the partial demo back so a retry starts clean (demo workspace only).
        delete_demo_workspace(db, owner_user_id=owner_user_id, _force_cleanup=True)
        raise
    summary.update({"created": True, "workspace_id": ws_id, "company_id": cid})
    return summary


def _populate(db: Session, *, ws_id: str, cid: str, today: date) -> dict[str, Any]:
    from app.models.fpa_master import FpaMasterRow
    from app.models.uae_accounting_full import UAECustomer
    from app.models.uae_ap import UAEPurchaseInvoice
    from app.services.ap_invoice_post_service import ApInvoicePostRequest, post_invoice_to_gl_and_tax
    from app.services.ap_settlement_service import settle_ap_invoice
    from app.services.ar_cash_application_service import apply_cash, post_unallocated_receipt
    from app.services.ar_invoice_post_service import post_sales_invoice_to_gl_and_tax
    from app.services.ar_receipt_service import record_ar_receipt
    from app.services.ar_sales_invoice_service import create_draft_sales_invoice
    from app.services.uae_journal_service import create_journal_entry

    sc = _scenario(today)
    d, clamp = sc["d"], sc["clamp"]
    counts = {"ar_invoices": 0, "ar_receipts": 0, "ap_bills": 0, "ap_payments": 0, "manual_journals": 0}

    def manual(on: date, desc: str, ref: str, lines: list[tuple[str, float, float]]) -> None:
        create_journal_entry(
            tenant_id=ws_id, entry_date=clamp(on), description=f"[DEMO] {desc}", reference=ref,
            source="manual", company_id=cid, db=db, auto_post=True, commit=True,
            lines=[{"account_code": c, "account_name": c, "debit": dr, "credit": cr, "description": desc}
                   for c, dr, cr in lines],
        )
        counts["manual_journals"] += 1

    # -- GL: capital, PPE, then monthly payroll / rent / utilities / depreciation / bank charges
    manual(d(5, 1), "Share capital injection", "DEMO-CAP-001", [(BANK, 600000.0, 0.0), ("5001", 0.0, 600000.0)])
    manual(d(5, 2), "Purchase of equipment", "DEMO-PPE-001", [("2001", 120000.0, 0.0), (BANK, 0.0, 120000.0)])
    for back in range(5, -1, -1):
        tag = _month_start(today, back).strftime("%Y%m")
        manual(d(back, 28), f"Payroll {tag}", f"DEMO-PAY-{tag}", [("7101", 85000.0, 0.0), (BANK, 0.0, 85000.0)])
        manual(d(back, 1), f"Office rent {tag}", f"DEMO-RENT-{tag}", [("7110", 22000.0, 0.0), (BANK, 0.0, 22000.0)])
        manual(d(back, 15), f"Utilities {tag}", f"DEMO-UTIL-{tag}", [("7120", 3500.0, 0.0), (BANK, 0.0, 3500.0)])
        manual(d(back, 28), f"Depreciation {tag}", f"DEMO-DEP-{tag}", [("7111", 2000.0, 0.0), ("2002", 0.0, 2000.0)])
        manual(d(back, 27), f"Bank charges {tag}", f"DEMO-BNK-{tag}", [("7160", 450.0, 0.0), (BANK, 0.0, 450.0)])

    # -- AR: customers, invoices (posted through the AR posting service), receipts
    cust_ids: list[str] = []
    for name, trn in sc["customers"]:
        c = UAECustomer(id=str(uuid.uuid4()), tenant_id=ws_id, name=name, trn=trn, emirate="Dubai",
                        email=f"ar@{name.split()[0].lower()}.demo.invalid")
        db.add(c)
        cust_ids.append(c.id)
    db.commit()

    posted: list[dict[str, Any]] = []
    for idx, (ci, back, day, net, due_days, plan) in enumerate(sc["invoices"], start=1):
        inv_date = clamp(d(back, day))
        draft = create_draft_sales_invoice(
            db, tenant_id=ws_id, company_id=cid, customer_id=cust_ids[ci], invoice_date=inv_date,
            due_date=inv_date + timedelta(days=due_days), description=f"[DEMO] Goods supplied #{idx}",
            amount=float(net), vat_rate=5.0,
        )
        db.commit()
        res = post_sales_invoice_to_gl_and_tax(draft.id, tenant_id=ws_id, company_id=cid, db=db,
                                               approved_by=DEMO_ACTOR)
        if not res.get("ok"):
            raise DemoSeedError(f"AR invoice {idx} failed to post: {res}")
        counts["ar_invoices"] += 1
        posted.append({"id": draft.id, "total": round(net * 1.05, 2), "plan": plan, "n": idx, "cust": cust_ids[ci]})

    for p in posted:
        kind, amt, rb, rday = p["plan"]
        if kind == "none":
            continue
        pay = p["total"] if kind == "full" else float(amt)
        record_ar_receipt(db, tenant_id=ws_id, company_id=cid, invoice_id=p["id"], amount_received=pay,
                          payment_date=clamp(d(rb, rday)), bank_account_code=BANK,
                          reference=f"DEMO-RCPT-{p['n']:03d}")
        counts["ar_receipts"] += 1

    # one unallocated receipt, partly applied to a still-open invoice (the rest stays unapplied)
    target = next(p for p in posted if p["plan"][0] == "none" and p["n"] == 9)
    rc = post_unallocated_receipt(db, tenant_id=ws_id, company_id=cid, customer_id=target["cust"], amount=30000.0,
                                  payment_date=clamp(d(0, 5)), bank_account_code=BANK, reference="DEMO-UNALLOC-001")
    apply_cash(db, tenant_id=ws_id, company_id=cid, receipt_je_id=rc["receipt_je_id"],
               allocations=[{"invoice_id": target["id"], "amount": 18000.0, "idempotency_key": "DEMO-ALLOC-001"}],
               allocation_date=clamp(d(0, 6)))
    counts["ar_receipts"] += 1

    # -- AP: bills via the AP posting service, older bills settled via the settlement service
    for n, (vi, back, day, net, gl, paid) in enumerate(sc["bills"], start=1):
        inv_date = clamp(d(back, day))
        vat = round(net * 0.05, 2)
        inv_id = f"DEMO-AP-{n:03d}"
        number = f"DEMO-BILL-{n:03d}"
        _DEMO_AP[inv_id] = {"id": inv_id, "company_id": cid, "workspace_id": ws_id, "status": "Approved",
                            "approval_status": "approved", "je_posted": True, "invoice_number": number}
        res = post_invoice_to_gl_and_tax(
            ApInvoicePostRequest(invoice_number=number, vendor_name=sc["vendors"][vi],
                                 total_amount=round(net + vat, 2), vat_amount_aed=vat,
                                 invoice_date=inv_date.isoformat(), workspace_id=ws_id, company_id=cid,
                                 invoice_id=inv_id, gl_code=gl, due_date=(inv_date + timedelta(days=30)).isoformat()),
            tenant_id=ws_id, db=db)
        if not res.get("ok", res.get("je_posted")):
            raise DemoSeedError(f"AP bill {n} failed to post: {res}")
        counts["ap_bills"] += 1
        pi = db.query(UAEPurchaseInvoice).filter_by(tenant_id=ws_id, invoice_number=number).first()
        if pi is not None:                      # the posting service stamps due_date = invoice date
            pi.due_date = inv_date + timedelta(days=30)
            db.commit()
        if paid:
            settle_ap_invoice(db, tenant_id=ws_id, company_id=cid, invoice_id=inv_id, amount=round(net + vat, 2),
                              payment_reference=f"DEMO-PAY-{n:03d}", payment_date=clamp(inv_date + timedelta(days=25)),
                              bank_account_code=BANK, actor=DEMO_ACTOR)
            counts["ap_payments"] += 1

    # -- Budget (FP&A upload, rows carry GL account codes so Budget vs Actual matches the ledger)
    upload = f"DEMO-{ws_id[:8]}"
    first_active = _month_start(today, 5)           # the company starts trading here

    def budget_year(monthly: float) -> list[float]:
        # No budget for months before the company existed, so YTD variances stay meaningful.
        return [monthly if date(today.year, m, 1) >= first_active else 0.0 for m in range(1, 13)]

    rev_m, cogs_m = 95000.0, 40000.0
    for code, name, typ, monthly in [
        ("6001", "Sales - Standard Rated (5% VAT)", "income", rev_m),
        ("7001", "Cost of Goods Sold", "expense", cogs_m),
        ("7101", "Salaries & Wages", "expense", 85000.0),
        ("7110", "Office Rent", "expense", 22000.0),
        ("7120", "Utilities", "expense", 3500.0),
        ("7140", "Professional Fees", "expense", 16000.0),
        ("7111", "Depreciation - PPE", "expense", 2000.0),
    ]:
        db.add(FpaMasterRow(upload_id=upload, section="PL", currency="AED", fiscal_year=f"FY{today.year}",
                            account_code=code, account_name=name, account_type=typ, company_id=cid,
                            monthly_actuals=json.dumps([0.0] * 12), monthly_budgets=json.dumps(budget_year(monthly)),
                            notes="DEMO budget"))
    db.commit()
    counts["budget_lines"] = 7
    return {"counts": counts, "label": DEMO_LABEL}


# ── safe deletion ───────────────────────────────────────────────────────────

# The tables the seed writes, plus what a user can add in the demo that would block deletion,
# children first. Nothing is discovered dynamically.
_DELETE_ORDER: tuple[tuple[str, str], ...] = (
    # (table, scope) — scope "ws" = tenant/workspace id, "co" = company id
    ("uae_cash_allocations", "tenant_id"),
    ("uae_credit_notes", "tenant_id"),
    ("einvoicing_submissions", "tenant_id"),
    ("workspace_audit_log", "workspace_id"),
    ("fpa_master_data", "company_id"),
)


def delete_demo_workspace(db: Session, *, owner_user_id: str, _force_cleanup: bool = False) -> dict[str, Any]:
    """Hard-delete the caller's demo workspace and everything the seed created in it.

    Refuses anything that is not the caller's own workspace carrying the DEMO label and name.
    Only the ids derived from this caller (uuid5) are ever used in a WHERE clause.
    """
    from sqlalchemy import text

    from app.models.workspace import Workspace

    ws_id = demo_workspace_id(owner_user_id)
    cid = demo_company_id(owner_user_id)
    ws = db.get(Workspace, ws_id)
    if ws is None:
        if not _force_cleanup:
            return {"deleted": False, "reason": "no demo workspace for this user"}
    elif (ws.industry_label or "") != DEMO_LABEL or ws.name != DEMO_NAME:
        raise DemoSeedError("Refusing to delete: workspace is not a labelled demo workspace.")

    removed: dict[str, int] = {}

    def run(table: str, sql: str, **params: Any) -> None:
        r = db.execute(text(sql), params)
        removed[table] = removed.get(table, 0) + (r.rowcount or 0)

    for table, col in _DELETE_ORDER:
        val = cid if col == "company_id" else ws_id
        run(table, f"DELETE FROM {table} WHERE {col} = :v", v=val)
    run("uae_sales_invoice_lines", "DELETE FROM uae_sales_invoice_lines WHERE invoice_id IN "
        "(SELECT id FROM uae_sales_invoices WHERE tenant_id = :v)", v=ws_id)
    run("uae_sales_invoices", "DELETE FROM uae_sales_invoices WHERE tenant_id = :v", v=ws_id)
    run("uae_purchase_invoice_lines", "DELETE FROM uae_purchase_invoice_lines WHERE invoice_id IN "
        "(SELECT id FROM uae_purchase_invoices WHERE tenant_id = :v)", v=ws_id)
    run("uae_purchase_invoices", "DELETE FROM uae_purchase_invoices WHERE tenant_id = :v", v=ws_id)
    run("uae_journal_lines", "DELETE FROM uae_journal_lines WHERE journal_entry_id IN "
        "(SELECT id FROM uae_journal_entries WHERE tenant_id = :v)", v=ws_id)
    run("uae_journal_entries", "DELETE FROM uae_journal_entries WHERE tenant_id = :v", v=ws_id)
    run("uae_recurring_invoices", "DELETE FROM uae_recurring_invoices WHERE tenant_id = :v", v=ws_id)
    run("uae_customers", "DELETE FROM uae_customers WHERE tenant_id = :v", v=ws_id)
    run("uae_vendors", "DELETE FROM uae_vendors WHERE tenant_id = :v", v=ws_id)
    run("uae_accounts", "DELETE FROM uae_accounts WHERE tenant_id = :v", v=ws_id)
    run("ap_companies", "DELETE FROM ap_companies WHERE id = :c AND tenant_id = :v", c=cid, v=ws_id)
    run("uae_company_profiles", "DELETE FROM uae_company_profiles WHERE id = :c AND workspace_id = :v", c=cid, v=ws_id)
    run("workspace_vat_settings", "DELETE FROM workspace_vat_settings WHERE workspace_id = :v", v=ws_id)
    run("workspace_members", "DELETE FROM workspace_members WHERE workspace_id = :v", v=ws_id)
    run("workspaces", "DELETE FROM workspaces WHERE id = :v", v=ws_id)
    db.commit()

    _DEMO_WORKSPACES.discard(ws_id)
    _DEMO_COMPANIES.pop(cid, None)
    for k in [k for k, v in _DEMO_AP.items() if v.get("workspace_id") == ws_id]:
        _DEMO_AP.pop(k, None)
    return {"deleted": True, "workspace_id": ws_id, "rows_removed": {k: v for k, v in removed.items() if v}}
