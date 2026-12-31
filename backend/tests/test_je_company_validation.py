"""Manual JE creation (POST /api/uae/full/journals) must fail-closed on company_id:
a missing, invalid, stale or cross-tenant company_id is rejected before any journal,
journal line or GL posting is created — never silently falls back to a tenant-wide
or unscoped entry. See the fix in uae_full_routes.create_je (resolve_ap_company_id
with required=True, no swallowed exceptions)."""

from __future__ import annotations

import os
from types import SimpleNamespace

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.routes import uae_full_routes as uf
from app.core import company_access
from app.core.database import Base, get_db
from app.middleware.workspace import WorkspaceContext, validate_workspace
from app.models.client_data import ApCompany
from app.models.company_setup import AccountingControls, AccountingPeriod, UaeCompanyProfile
from app.models.uae_accounting_full import UAEAccount, UAEJournalEntry, UAEJournalLine
from app.models.workspace import WorkspaceRole

TENANT_A = "aaaaaaaa-0000-4000-8000-000000000001"
TENANT_B = "bbbbbbbb-0000-4000-8000-000000000002"
TABLES = [ApCompany, UAEAccount, UAEJournalEntry, UAEJournalLine, AccountingControls,
          AccountingPeriod, UaeCompanyProfile]


class Env:
    def __init__(self):
        self.workspace = TENANT_A
        self.roles = {TENANT_A: "accountant", TENANT_B: "accountant"}

    def ctx(self) -> WorkspaceContext:
        role = self.roles.get(self.workspace)
        return WorkspaceContext(
            workspace_id=self.workspace,
            workspace=SimpleNamespace(id=self.workspace),
            user=SimpleNamespace(id="user-1", email="a@example.com", role="user"),
            role=WorkspaceRole(role) if role else None,
        )


@pytest.fixture()
def env(monkeypatch):
    e = Env()
    monkeypatch.setattr(company_access, "_workspace_role", lambda _db, _ctx, ws: e.roles.get(ws))
    return e


@pytest.fixture()
def factory():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine, tables=[t.__table__ for t in TABLES])
    return sessionmaker(bind=engine)


def _app(factory, env: Env) -> FastAPI:
    app = FastAPI()
    app.include_router(uf.router)

    def _db():
        db = factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[validate_workspace] = env.ctx
    return app


@pytest.fixture()
def client(factory, env):
    return TestClient(_app(factory, env))


def _seed_company(factory, tenant_id: str, company_id: str, name: str = "Demo Co"):
    db = factory()
    db.add(ApCompany(id=company_id, tenant_id=tenant_id, name=name, slug=name.lower().replace(" ", "-")))
    db.add(UAEAccount(code="7140", tenant_id=tenant_id, company_id=company_id,
                      name="Professional Fees", account_type="expense", is_active=True))
    db.add(UAEAccount(code="3020", tenant_id=tenant_id, company_id=company_id,
                      name="Accrued Expenses", account_type="liability", is_active=True))
    db.commit()
    db.close()


def _je_body(company_id=None, **overrides):
    body = {
        "entry_date": "2026-12-31",
        "description": "UAT-01 — Professional Fee Accrual Test",
        "source": "manual",
        "lines": [
            {"account_code": "7140", "debit": 1200, "credit": 0},
            {"account_code": "3020", "debit": 0, "credit": 1200},
        ],
        "auto_post": False,
    }
    if company_id is not None:
        body["company_id"] = company_id
    body.update(overrides)
    return body


def _counts(factory):
    db = factory()
    try:
        return db.query(UAEJournalEntry).count(), db.query(UAEJournalLine).count()
    finally:
        db.close()


COMPANY_A = "cccccccc-0000-4000-8000-0000000000a1"
COMPANY_B_OTHER_TENANT = "cccccccc-0000-4000-8000-0000000000b1"


def test_valid_company_journal_creation_and_posting_succeeds(client, factory):
    _seed_company(factory, TENANT_A, COMPANY_A)
    res = client.post("/api/uae/full/journals", json=_je_body(company_id=COMPANY_A))
    assert res.status_code in (200, 201), res.text
    n_je, n_lines = _counts(factory)
    assert n_je == 1 and n_lines == 2


def test_missing_company_id_is_rejected_when_tenant_has_multiple_companies(client, factory):
    _seed_company(factory, TENANT_A, COMPANY_A, "Company One")
    _seed_company(factory, TENANT_A, "cccccccc-0000-4000-8000-0000000000a2", "Company Two")
    res = client.post("/api/uae/full/journals", json=_je_body())  # no company_id
    assert res.status_code == 422, res.text
    assert _counts(factory) == (0, 0)


def test_invalid_company_id_is_rejected(client, factory):
    _seed_company(factory, TENANT_A, COMPANY_A)
    res = client.post("/api/uae/full/journals", json=_je_body(company_id="not-a-real-company-id"))
    assert res.status_code == 422, res.text
    assert _counts(factory) == (0, 0)


def test_stale_company_id_is_rejected(client, factory):
    """Caught by the router's company_guard dependency (403, before create_je's own
    resolve_ap_company_id even runs) — still a hard rejection, no fallback company."""
    _seed_company(factory, TENANT_A, COMPANY_A)
    stale = "cccccccc-0000-4000-8000-00000000dead"
    res = client.post("/api/uae/full/journals", json=_je_body(company_id=stale))
    assert res.status_code in (403, 422), res.text
    assert _counts(factory) == (0, 0)


def test_cross_tenant_company_id_is_rejected(client, factory):
    _seed_company(factory, TENANT_A, COMPANY_A)
    _seed_company(factory, TENANT_B, COMPANY_B_OTHER_TENANT)
    res = client.post("/api/uae/full/journals", json=_je_body(company_id=COMPANY_B_OTHER_TENANT))
    assert res.status_code in (403, 422), res.text
    assert _counts(factory) == (0, 0)


def test_no_financial_writes_after_any_rejected_request(client, factory):
    """Two companies in the tenant, so an omitted company_id is genuinely ambiguous
    (not the sole-company leniency) and must also be rejected, same as a garbage or
    cross-tenant id."""
    _seed_company(factory, TENANT_A, COMPANY_A, "Company One")
    _seed_company(factory, TENANT_A, "cccccccc-0000-4000-8000-0000000000a2", "Company Two")
    _seed_company(factory, TENANT_B, COMPANY_B_OTHER_TENANT)
    for cid in (None, "garbage", COMPANY_B_OTHER_TENANT):
        res = client.post("/api/uae/full/journals", json=_je_body(company_id=cid))
        assert res.status_code in (403, 422), (cid, res.text)
    assert _counts(factory) == (0, 0)


def test_sole_company_tenant_may_omit_company_id(client, factory):
    """When a tenant has exactly one company, omitting company_id is unambiguous and
    still resolves — this is the existing, narrower leniency this fix must not break."""
    _seed_company(factory, TENANT_A, COMPANY_A)
    res = client.post("/api/uae/full/journals", json=_je_body())  # no company_id, sole company
    assert res.status_code in (200, 201), res.text
    n_je, _ = _counts(factory)
    assert n_je == 1
