"""Closes the GL-reconciliation JE-posting gap: je-action accept used to
only flip a JSON status string on the suggested JE -- it never reached
the real GL. This now posts through the same create_journal_entry
service AP/AR/bank-recon post through, and rejects placeholder accounts
("Bank / Cash") instead of silently posting into a non-existent code."""
from __future__ import annotations

import os
from types import SimpleNamespace

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.orm.attributes import flag_modified
from sqlalchemy.pool import StaticPool

from app.core import company_access
from app.core.database import Base, get_db
from app.middleware.workspace import WorkspaceContext, validate_workspace
from app.models.company_setup import AccountingPeriod
from app.models.gl_reconciliation import GLReconciliation
from app.models.uae_accounting_full import UAEAccount, UAEJournalEntry, UAEJournalLine
from app.models.workspace import WorkspaceRole
from app.routers import gl_reconciliation as gl

WS_A = "aaaaaaaa-0000-4000-8000-000000000001"


class Env:
    def ctx(self) -> WorkspaceContext:
        return WorkspaceContext(
            workspace_id=WS_A, workspace=SimpleNamespace(id=WS_A),
            user=SimpleNamespace(id="user-1", email="a@example.com", role="user"),
            role=WorkspaceRole.accountant,
        )


@pytest.fixture()
def env(monkeypatch):
    monkeypatch.setattr(company_access, "_workspace_role", lambda _db, _ctx, ws: "accountant")
    return Env()


@pytest.fixture()
def factory():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    tables = [t for t in Base.metadata.sorted_tables if t.name in {
        "gl_reconciliations", "uae_journal_entries", "uae_journal_lines", "uae_accounts", "accounting_periods",
    }]
    Base.metadata.create_all(engine, tables=tables)
    return sessionmaker(bind=engine)


@pytest.fixture()
def client(factory, env):
    app = FastAPI()
    app.include_router(gl.router)

    def _db():
        db = factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[validate_workspace] = env.ctx
    return TestClient(app)


def _seed_recon(factory, suggested_jes: list[dict]) -> str:
    db = factory()
    row = GLReconciliation(
        recon_id="r1", workspace_id=WS_A, entity_id="e1", period="2026-11", account_code="1002",
        status="started", summary_json={}, matches_json=[], unmatched_gl=[], unmatched_bank=[],
        suggested_jes=suggested_jes, audit_trail=[], snapshot_json={},
    )
    db.add(row)
    db.commit()
    db.close()
    return "r1"


def test_accepting_a_suggestion_with_placeholder_accounts_is_rejected_without_an_override(client, factory):
    _seed_recon(factory, [{
        "id": "je_sug_1", "status": "pending_review", "description": "Post unrecorded bank transaction",
        "date": "2026-11-05", "debit_account": "7160", "debit_account_name": "Bank Charges",
        "credit_account": "Bank / Cash", "credit_account_name": "Bank clearing", "amount": 25.0,
    }])
    r = client.post("/api/recon/gl/je-action/r1", json={"je_id": "je_sug_1", "action": "accept"})
    assert r.status_code == 422


def test_accepting_with_real_account_codes_posts_a_real_journal_entry(client, factory):
    _seed_recon(factory, [{
        "id": "je_sug_1", "status": "pending_review", "description": "Post unrecorded bank transaction",
        "date": "2026-11-05", "debit_account": "7160", "debit_account_name": "Bank Charges",
        "credit_account": "Bank / Cash", "credit_account_name": "Bank clearing", "amount": 25.0,
    }])
    r = client.post(
        "/api/recon/gl/je-action/r1",
        json={"je_id": "je_sug_1", "action": "accept", "credit_account_code": "1002", "posted_by": "reviewer@example.com"},
    )
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["status"] == "accepted"
    je_id = out["journal_entry_id"]
    assert je_id

    db = factory()
    je = db.query(UAEJournalEntry).filter_by(id=je_id).first()
    assert je is not None and je.status == "posted"
    lines = {l.account_code: l for l in je.lines}
    assert float(lines["7160"].debit) == 25.0
    assert float(lines["1002"].credit) == 25.0
    db.close()


def test_accepting_the_same_suggestion_twice_is_rejected(client, factory):
    _seed_recon(factory, [{
        "id": "je_sug_1", "status": "pending_review", "description": "Post unrecorded bank transaction",
        "date": "2026-11-05", "debit_account": "7160", "debit_account_name": "Bank Charges",
        "credit_account": "Bank / Cash", "credit_account_name": "Bank clearing", "amount": 25.0,
    }])
    body = {"je_id": "je_sug_1", "action": "accept", "credit_account_code": "1002"}
    first = client.post("/api/recon/gl/je-action/r1", json=body)
    assert first.status_code == 200
    second = client.post("/api/recon/gl/je-action/r1", json=body)
    assert second.status_code == 409


def test_rejecting_a_suggestion_never_posts_anything(client, factory):
    _seed_recon(factory, [{
        "id": "je_sug_1", "status": "pending_review", "description": "Post unrecorded bank transaction",
        "date": "2026-11-05", "debit_account": "7160", "debit_account_name": "Bank Charges",
        "credit_account": "Bank / Cash", "credit_account_name": "Bank clearing", "amount": 25.0,
    }])
    r = client.post("/api/recon/gl/je-action/r1", json={"je_id": "je_sug_1", "action": "reject"})
    assert r.status_code == 200
    assert r.json()["status"] == "rejected"

    db = factory()
    assert db.query(UAEJournalEntry).count() == 0
    db.close()
