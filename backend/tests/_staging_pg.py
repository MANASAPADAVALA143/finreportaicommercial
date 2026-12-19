"""Shared helpers for PostgreSQL acceptance tests against the authorised staging DB (55434).

Every test builds its own isolated scope (tenant + company, STAGING-ARS1- prefix) so
assertions are exact and cross-test pollution is impossible. Only the authorised target
is accepted; any other URL aborts the session.
"""
from __future__ import annotations

import os
import uuid
from datetime import date, timedelta
from typing import Iterable

from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

STAGING_URL = "postgresql+psycopg2://baselinen:baselinen@127.0.0.1:55434/ap_slice1_baseline_n"


def _guarded_url() -> str:
    url = os.environ.get("STAGING_PG_URL", STAGING_URL)
    u = make_url(url)
    if u.host not in ("127.0.0.1", "localhost") or u.port != 55434 or u.database != "ap_slice1_baseline_n":
        raise RuntimeError("Acceptance tests may only target 127.0.0.1:55434/ap_slice1_baseline_n")
    return url


os.environ.setdefault("ENVIRONMENT", "staging")
_engine = create_engine(_guarded_url(), future=True)
SessionFactory = sessionmaker(bind=_engine)

from app.models.client_data import ApCompany  # noqa: E402
from app.models.uae_accounting_full import (  # noqa: E402
    UAECustomer,
    UAEJournalEntry,
    UAESalesInvoice,
)
from app.models.uae_ap import UAEPurchaseInvoice, UAEVendor  # noqa: E402
from app.services.uae_coa_service import seed_uae_chart_of_accounts  # noqa: E402
from app.services.uae_journal_service import create_journal_entry  # noqa: E402

TODAY = date.today()
THIS_PERIOD = TODAY.strftime("%Y-%m")


class Scope:
    def __init__(self) -> None:
        tag = uuid.uuid4().hex[:8]
        self.tenant = f"STAGING-ARS1-T{tag}"
        self.company = f"STAGING-ARS1-C{tag}"
        self.customer_id = f"STAGING-ARS1-CU{tag}"
        self.vendor_id = f"STAGING-ARS1-V{tag}"


def new_scope(db: Session, *, with_ap: bool = False) -> Scope:
    sc = Scope()
    seed_uae_chart_of_accounts(sc.tenant, db, company_id=sc.company)
    db.add(UAECustomer(id=sc.customer_id, tenant_id=sc.tenant, name="STAGING AR Customer",
                       email="staging-ar@test.invalid"))
    if with_ap:
        db.add(ApCompany(id=sc.company, tenant_id=sc.tenant, name=f"STAGING {sc.company}",
                         slug=sc.company.lower()))
        db.add(UAEVendor(id=sc.vendor_id, tenant_id=sc.tenant, name="STAGING AP Vendor"))
    db.commit()
    return sc


def post_je(db: Session, sc: Scope, lines: Iterable[tuple[str, float, float]], *,
            on: date | None = None, source: str = "manual", reference: str | None = None,
            description: str = "STAGING test JE") -> UAEJournalEntry:
    return create_journal_entry(
        tenant_id=sc.tenant,
        entry_date=on or TODAY,
        description=description,
        lines=[{"account_code": c, "account_name": c, "debit": d, "credit": k, "description": description}
               for c, d, k in lines],
        reference=reference or f"STG-{uuid.uuid4().hex[:10]}",
        source=source,
        company_id=sc.company,
        db=db,
        auto_post=True,
        commit=True,
    )


def sales_invoice(db: Session, sc: Scope, *, total: float = 1050.0, status: str = "sent",
                  due_in_days: int = 30, posted: bool = True, on: date | None = None,
                  outstanding: float | None = None) -> UAESalesInvoice:
    """Sales invoice with (optionally) its GL posting: DR 1100 / CR 6001 / CR 3010 (5% VAT)."""
    net = round(total / 1.05, 2)
    vat = round(total - net, 2)
    day = on or TODAY
    inv = UAESalesInvoice(
        id=str(uuid.uuid4()), tenant_id=sc.tenant, company_id=sc.company, customer_id=sc.customer_id,
        invoice_number=f"INV-ARS-{uuid.uuid4().hex[:8]}", invoice_date=day,
        due_date=day + timedelta(days=due_in_days), period=day.strftime("%Y-%m"),
        subtotal=net, vat_amount=vat, total_amount=total, paid_amount=0.0,
        outstanding=total if outstanding is None else outstanding, status=status,
    )
    db.add(inv)
    db.flush()
    if posted:
        je = post_je(db, sc, [("1100", total, 0.0), ("6001", 0.0, net), ("3010", 0.0, vat)],
                     on=day, source="ar_sales_invoice", description=f"Invoice {inv.invoice_number}")
        inv.journal_entry_id = je.id
    db.commit()
    return inv


def purchase_invoice(db: Session, sc: Scope, *, total: float = 525.0, status: str = "posted",
                     due_in_days: int = 30, outstanding: float | None = None) -> UAEPurchaseInvoice:
    net = round(total / 1.05, 2)
    inv = UAEPurchaseInvoice(
        id=str(uuid.uuid4()), tenant_id=sc.tenant, company_id=sc.company, vendor_id=sc.vendor_id,
        invoice_number=f"BILL-ARS-{uuid.uuid4().hex[:8]}", invoice_date=TODAY,
        due_date=TODAY + timedelta(days=due_in_days), subtotal=net, vat_amount=round(total - net, 2),
        total_amount=total, outstanding=total if outstanding is None else outstanding, status=status,
    )
    db.add(inv)
    db.commit()
    return inv
