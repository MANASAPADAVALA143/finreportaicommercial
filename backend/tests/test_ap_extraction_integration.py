"""Closes the AP document-extraction integration gap: supplier invoice
upload -> AI extraction -> draft AP invoice -> human approval -> GL
posting, mirroring the AR extract-pdf/create-from-extraction pattern.

Mounts only app.api.routes.uae_ap_extract_routes.router in a minimal
FastAPI app and overrides validate_workspace (same pattern as
test_accounting_memo.py), so workspace_member/company_guard run for
real against this test's own in-memory DB without needing the full
app's auth middleware stack."""
from __future__ import annotations

import os
import uuid
from datetime import date
from types import SimpleNamespace

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.routes import uae_ap_extract_routes
from app.core.database import Base, get_db
from app.middleware.workspace import WorkspaceContext, validate_workspace
from app.models.client_data import ApCompany
from app.models.company_setup import AccountingPeriod, UaeCompanyProfile
from app.models.uae_accounting_full import UAEAccount, UAEJournalEntry, UAEJournalLine
from app.models.uae_ap import UAEPurchaseInvoice, UAEPurchaseInvoiceLine, UAEVendor
from app.models.workspace import Workspace, WorkspaceMember, WorkspaceRole
from app.models.workspace_audit import WorkspaceAuditLog


_TABLES = [
    Workspace.__table__, ApCompany.__table__, UaeCompanyProfile.__table__,
    UAEAccount.__table__, UAEJournalEntry.__table__, UAEJournalLine.__table__,
    UAEVendor.__table__, UAEPurchaseInvoice.__table__, UAEPurchaseInvoiceLine.__table__,
    WorkspaceAuditLog.__table__, AccountingPeriod.__table__, WorkspaceMember.__table__,
]


@pytest.fixture()
def db_session():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine, tables=_TABLES)
    Session = sessionmaker(bind=engine)
    db = Session()
    yield db
    db.close()


def _ctx(ws_id: str, email: str = "preparer@example.com") -> WorkspaceContext:
    return WorkspaceContext(
        workspace_id=ws_id, workspace=SimpleNamespace(id=ws_id),
        user=SimpleNamespace(id=email, email=email, role="accountant"),
        role=WorkspaceRole.owner,
    )


@pytest.fixture()
def client(db_session):
    app = FastAPI()
    app.include_router(uae_ap_extract_routes.router)

    def _get_db():
        yield db_session

    app.dependency_overrides[get_db] = _get_db
    # Overridden per-test via client.app.dependency_overrides[validate_workspace] = ...
    yield TestClient(app)


def _seed_workspace(db) -> tuple[str, str]:
    ws_id = str(uuid.uuid4())
    cid = str(uuid.uuid4())
    db.add(UaeCompanyProfile(id=cid, workspace_id=ws_id, company_name="Acceptance Co", base_currency="AED",
                             reporting_standard="IFRS", financial_year_start=1, status="active"))
    db.commit()
    return ws_id, cid


def _extracted_payload(invoice_number="BILL-001", vendor_name="Gulf Office Supplies LLC", total=1050.0):
    return {
        "invoice_number": invoice_number, "invoice_date": "2026-11-01", "due_date": "2026-12-01",
        "vendor_name": vendor_name, "vendor_trn": "100555555500003",
        "expense_category_guess": "professional_fees",
        "line_items": [{"description": "Office supplies", "quantity": 1, "unit_price": 1000.0, "vat_rate": 5, "line_total": 1050.0}],
        "subtotal": 1000.0, "vat_amount": 50.0, "total_amount": total, "currency": "AED",
    }


def test_create_from_extraction_makes_a_draft_not_a_posted_invoice(client, db_session):
    ws_id, cid = _seed_workspace(db_session)
    client.app.dependency_overrides[validate_workspace] = lambda: _ctx(ws_id)
    body = {"workspace_id": ws_id, "company_id": cid, "extracted_data": _extracted_payload()}
    r = client.post("/api/uae/ap/create-from-extraction", json=body, headers={"x-company-id": cid})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["status"] == "draft"
    pi = db_session.query(UAEPurchaseInvoice).filter_by(id=data["invoice_id"]).first()
    assert pi is not None and pi.status == "draft" and pi.source == "ocr"
    assert pi.journal_entry_id is None


def test_new_vendor_is_created_and_flagged_for_review(client, db_session):
    ws_id, cid = _seed_workspace(db_session)
    client.app.dependency_overrides[validate_workspace] = lambda: _ctx(ws_id)
    body = {"workspace_id": ws_id, "company_id": cid, "extracted_data": _extracted_payload()}
    r = client.post("/api/uae/ap/create-from-extraction", json=body, headers={"x-company-id": cid})
    assert r.status_code == 200
    data = r.json()
    assert data["vendor_match_confidence"] == 0.0
    assert data["needs_review"] is True
    vendor = db_session.query(UAEVendor).filter_by(id=data["vendor_id"]).first()
    assert vendor is not None and vendor.name == "Gulf Office Supplies LLC"


def test_existing_vendor_is_matched_not_duplicated(client, db_session):
    ws_id, cid = _seed_workspace(db_session)
    client.app.dependency_overrides[validate_workspace] = lambda: _ctx(ws_id)
    db_session.add(UAEVendor(id=str(uuid.uuid4()), tenant_id=ws_id, workspace_id=ws_id, name="Gulf Office Supplies LLC"))
    db_session.commit()
    body = {"workspace_id": ws_id, "company_id": cid, "extracted_data": _extracted_payload()}
    r = client.post("/api/uae/ap/create-from-extraction", json=body, headers={"x-company-id": cid})
    assert r.status_code == 200
    data = r.json()
    assert data["vendor_match_confidence"] == 1.0
    assert db_session.query(UAEVendor).filter_by(tenant_id=ws_id).count() == 1


def test_duplicate_invoice_number_for_same_vendor_is_rejected(client, db_session):
    ws_id, cid = _seed_workspace(db_session)
    client.app.dependency_overrides[validate_workspace] = lambda: _ctx(ws_id)
    body = {"workspace_id": ws_id, "company_id": cid, "extracted_data": _extracted_payload()}
    r1 = client.post("/api/uae/ap/create-from-extraction", json=body, headers={"x-company-id": cid})
    assert r1.status_code == 200
    r2 = client.post("/api/uae/ap/create-from-extraction", json=body, headers={"x-company-id": cid})
    assert r2.status_code == 409


def test_arithmetic_mismatch_is_rejected_before_any_draft_is_created(client, db_session):
    ws_id, cid = _seed_workspace(db_session)
    client.app.dependency_overrides[validate_workspace] = lambda: _ctx(ws_id)
    payload = _extracted_payload(total=9999.0)  # doesn't match subtotal + vat
    body = {"workspace_id": ws_id, "company_id": cid, "extracted_data": payload}
    r = client.post("/api/uae/ap/create-from-extraction", json=body, headers={"x-company-id": cid})
    assert r.status_code == 422
    assert db_session.query(UAEPurchaseInvoice).count() == 0


def test_a_different_companys_draft_cannot_be_approved(client, db_session):
    ws_id, cid = _seed_workspace(db_session)
    _, other_cid = _seed_workspace(db_session)
    client.app.dependency_overrides[validate_workspace] = lambda: _ctx(ws_id)
    body = {"workspace_id": ws_id, "company_id": cid, "extracted_data": _extracted_payload()}
    r = client.post("/api/uae/ap/create-from-extraction", json=body, headers={"x-company-id": cid})
    invoice_id = r.json()["invoice_id"]

    r2 = client.post(f"/api/uae/ap/draft/{invoice_id}/approve-and-post", headers={"x-company-id": other_cid})
    assert r2.status_code == 403


def test_a_second_company_in_the_same_workspace_cannot_approve_the_draft(client, db_session):
    ws_id, cid = _seed_workspace(db_session)
    other_cid = str(uuid.uuid4())
    db_session.add(UaeCompanyProfile(id=other_cid, workspace_id=ws_id, company_name="Other Co In Same WS",
                                      base_currency="AED", reporting_standard="IFRS", financial_year_start=1,
                                      status="active"))
    db_session.commit()
    client.app.dependency_overrides[validate_workspace] = lambda: _ctx(ws_id)
    body = {"workspace_id": ws_id, "company_id": cid, "extracted_data": _extracted_payload()}
    r = client.post("/api/uae/ap/create-from-extraction", json=body, headers={"x-company-id": cid})
    invoice_id = r.json()["invoice_id"]

    r2 = client.post(f"/api/uae/ap/draft/{invoice_id}/approve-and-post", headers={"x-company-id": other_cid})
    assert r2.status_code == 403


def test_unresolved_vendor_review_exception_blocks_approval_until_confirmed(client, db_session):
    ws_id, cid = _seed_workspace(db_session)
    client.app.dependency_overrides[validate_workspace] = lambda: _ctx(ws_id, "preparer@example.com")
    body = {"workspace_id": ws_id, "company_id": cid, "extracted_data": _extracted_payload()}
    r = client.post("/api/uae/ap/create-from-extraction", json=body, headers={"x-company-id": cid})
    data = r.json()
    assert data["needs_review"] is True
    invoice_id = data["invoice_id"]

    client.app.dependency_overrides[validate_workspace] = lambda: _ctx(ws_id, "approver@example.com")
    blocked = client.post(f"/api/uae/ap/draft/{invoice_id}/approve-and-post", headers={"x-company-id": cid})
    assert blocked.status_code == 422

    confirmed = client.post(
        f"/api/uae/ap/draft/{invoice_id}/approve-and-post",
        json={"confirm_vendor_match": True}, headers={"x-company-id": cid},
    )
    assert confirmed.status_code == 200, confirmed.text


def test_the_preparer_of_a_draft_cannot_also_approve_it(client, db_session):
    ws_id, cid = _seed_workspace(db_session)
    client.app.dependency_overrides[validate_workspace] = lambda: _ctx(ws_id, "same-user@example.com")
    body = {"workspace_id": ws_id, "company_id": cid, "extracted_data": _extracted_payload()}
    r = client.post("/api/uae/ap/create-from-extraction", json=body, headers={"x-company-id": cid})
    invoice_id = r.json()["invoice_id"]

    r2 = client.post(
        f"/api/uae/ap/draft/{invoice_id}/approve-and-post",
        json={"confirm_vendor_match": True}, headers={"x-company-id": cid},
    )
    assert r2.status_code == 403
    assert "segregation of duties" in r2.text.lower()


def test_approve_and_post_posts_to_gl_and_flips_status(client, db_session):
    ws_id, cid = _seed_workspace(db_session)
    client.app.dependency_overrides[validate_workspace] = lambda: _ctx(ws_id, "preparer@example.com")
    body = {"workspace_id": ws_id, "company_id": cid, "extracted_data": _extracted_payload()}
    r = client.post("/api/uae/ap/create-from-extraction", json=body, headers={"x-company-id": cid})
    invoice_id = r.json()["invoice_id"]

    client.app.dependency_overrides[validate_workspace] = lambda: _ctx(ws_id, "approver@example.com")
    r2 = client.post(
        f"/api/uae/ap/draft/{invoice_id}/approve-and-post",
        json={"confirm_vendor_match": True}, headers={"x-company-id": cid},
    )
    assert r2.status_code == 200, r2.text
    out = r2.json()
    assert out["status"] == "posted" and out["je_posted"] is True

    db_session.expire_all()
    pi = db_session.query(UAEPurchaseInvoice).filter_by(id=invoice_id).first()
    assert pi.status == "posted"
    assert pi.created_by == "preparer@example.com"
    assert pi.approved_by == "approver@example.com"
    assert pi.source_document_ref is None  # not supplied in this test's payload


def test_concurrent_duplicate_submission_cannot_create_two_invoices(client, db_session):
    """The application-level duplicate check races; the unique index on
    (tenant_id, vendor_id, invoice_number) is the real guard. Simulate the
    race by having a conflicting row already committed when the route's
    own insert runs, and confirm it fails closed (409) rather than
    creating a duplicate."""
    ws_id, cid = _seed_workspace(db_session)
    client.app.dependency_overrides[validate_workspace] = lambda: _ctx(ws_id)
    vendor = UAEVendor(id=str(uuid.uuid4()), tenant_id=ws_id, workspace_id=ws_id, name="Gulf Office Supplies LLC")
    db_session.add(vendor)
    db_session.commit()
    db_session.add(UAEPurchaseInvoice(
        id=str(uuid.uuid4()), tenant_id=ws_id, workspace_id=ws_id, company_id=cid,
        invoice_number="BILL-001", vendor_id=vendor.id, invoice_date=date(2026, 11, 1), due_date=date(2026, 12, 1),
        subtotal=1000.0, vat_amount=50.0, total_amount=1050.0, outstanding=1050.0, status="draft", source="ocr",
    ))
    db_session.commit()

    body = {"workspace_id": ws_id, "company_id": cid, "extracted_data": _extracted_payload()}
    r = client.post("/api/uae/ap/create-from-extraction", json=body, headers={"x-company-id": cid})
    assert r.status_code == 409
    assert db_session.query(UAEPurchaseInvoice).filter_by(tenant_id=ws_id, invoice_number="BILL-001").count() == 1
