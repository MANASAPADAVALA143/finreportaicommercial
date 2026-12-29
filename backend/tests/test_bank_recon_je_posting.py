"""Closes the bank-reconciliation JE-posting gap: journal_entry_required
and je_posted already existed on ReconciliationAdjustment, but nothing
ever set je_posted -- an approved adjustment never reached the real GL.
POST .../adjustment/{id}/post-to-gl is that missing connection, reusing
the existing create_journal_entry service (the same one AP posts
through), not a parallel posting path."""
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

from app.api.routes import bank_recon
from app.core import company_access
from app.core.database import Base, get_db
from app.middleware.workspace import WorkspaceContext, validate_workspace
from app.models.bank_recon import AdjustmentType, AffectsSide
from app.models.company_setup import AccountingPeriod
from app.models.uae_accounting_full import UAEAccount, UAEJournalEntry, UAEJournalLine
from app.models.workspace import WorkspaceRole

WS_A = "aaaaaaaa-0000-4000-8000-000000000001"
NEW_WS = {"workspace_name": "Sept bank", "period_start": "2026-09-01", "period_end": "2026-09-30"}


class Env:
    def __init__(self):
        self.workspace = WS_A

    def ctx(self) -> WorkspaceContext:
        return WorkspaceContext(
            workspace_id=self.workspace, workspace=SimpleNamespace(id=self.workspace),
            user=SimpleNamespace(id="user-1", email="a@example.com", role="user"),
            role=WorkspaceRole.accountant,
        )


@pytest.fixture()
def env(monkeypatch):
    e = Env()
    monkeypatch.setattr(company_access, "_workspace_role", lambda _db, _ctx, ws: "accountant")
    return e


@pytest.fixture()
def factory():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    tables = [t for t in Base.metadata.sorted_tables if t.name in {
        "recon_workspaces", "match_groups", "book_transactions", "bank_transactions",
        "subledger_transactions", "recon_adjustments", "recon_exceptions", "recon_audit_trail",
        "uae_journal_entries", "uae_journal_lines", "uae_accounts", "accounting_periods",
    }]
    Base.metadata.create_all(engine, tables=tables)
    return sessionmaker(bind=engine)


@pytest.fixture()
def client(factory, env):
    app = FastAPI()
    app.include_router(bank_recon.router)

    def _db():
        db = factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[validate_workspace] = env.ctx
    return TestClient(app)


def _make_workspace(client) -> int:
    r = client.post("/api/recon/workspace", json=NEW_WS)
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _add_adjustment(client, ws_id: int, *, adjustment_type: str, amount: float, affects_side: str = "book",
                     journal_entry_required: bool = True) -> int:
    r = client.post(
        f"/api/recon/workspace/{ws_id}/adjustment",
        json={"adjustment_type": adjustment_type, "description": "test adjustment", "amount": amount,
              "affects_side": affects_side, "journal_entry_required": journal_entry_required},
    )
    assert r.status_code == 200, r.text
    return r.json()["id"]


def test_posting_an_adjustment_creates_a_real_posted_journal_entry(client):
    ws_id = _make_workspace(client)
    adj_id = _add_adjustment(client, ws_id, adjustment_type="bank_charges", amount=45.0)

    r = client.post(
        f"/api/recon/workspace/{ws_id}/adjustment/{adj_id}/post-to-gl",
        json={"bank_gl_account_code": "1002", "bank_gl_account_name": "Cash at Bank - ENBD", "posted_by": "reviewer@example.com"},
    )
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["je_posted"] is True
    je_id = out["journal_entry_id"]
    assert je_id

    adjustments = client.get(f"/api/recon/workspace/{ws_id}/adjustments").json()["adjustments"]
    adj = next(a for a in adjustments if a["id"] == adj_id)
    assert adj["je_posted"] is True
    assert adj["journal_entry_id"] == je_id


def test_posting_the_same_adjustment_twice_is_rejected(client):
    ws_id = _make_workspace(client)
    adj_id = _add_adjustment(client, ws_id, adjustment_type="bank_charges", amount=20.0)
    body = {"bank_gl_account_code": "1002"}
    first = client.post(f"/api/recon/workspace/{ws_id}/adjustment/{adj_id}/post-to-gl", json=body)
    assert first.status_code == 200
    second = client.post(f"/api/recon/workspace/{ws_id}/adjustment/{adj_id}/post-to-gl", json=body)
    assert second.status_code == 409


def test_an_adjustment_not_flagged_journal_entry_required_cannot_be_posted(client):
    ws_id = _make_workspace(client)
    adj_id = _add_adjustment(client, ws_id, adjustment_type="timing_outstanding_cheque", amount=100.0,
                              affects_side="bank", journal_entry_required=False)
    r = client.post(
        f"/api/recon/workspace/{ws_id}/adjustment/{adj_id}/post-to-gl",
        json={"bank_gl_account_code": "1002"},
    )
    assert r.status_code == 422


def test_interest_income_debits_bank_and_credits_income(client, factory):
    ws_id = _make_workspace(client)
    adj_id = _add_adjustment(client, ws_id, adjustment_type="interest_income", amount=12.5)
    r = client.post(
        f"/api/recon/workspace/{ws_id}/adjustment/{adj_id}/post-to-gl",
        json={"bank_gl_account_code": "1002"},
    )
    assert r.status_code == 200, r.text
    je_id = r.json()["journal_entry_id"]

    db = factory()
    je = db.query(UAEJournalEntry).filter_by(id=je_id).first()
    assert je is not None and je.status == "posted"
    lines = {l.account_code: l for l in je.lines}
    assert float(lines["1002"].debit) == 12.5
    assert float(lines["6021"].credit) == 12.5
    db.close()
