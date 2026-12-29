"""Closes the "downstream financial impact on cash position / working
capital / CFO dashboard" gap: a locked, zero-variance reconciliation
workspace used to have no effect outside bank_recon's own tables. On
reviewer sign-off this now writes the verified balance to
UAEBankAccount.last_reconciled_balance and a reconciled UAEBankStatement
row -- both of which working_capital_service.build_working_capital
already reads (cash_position.bank_accounts), so no new WC/CFO code is
needed, only the missing write."""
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

from app.api.routes import bank_recon
from app.core import company_access
from app.core.database import Base, get_db
from app.middleware.workspace import WorkspaceContext, validate_workspace
from app.models.bank_recon import BankTransaction, BookTransaction
from app.models.uae_accounting_full import UAEAccount, UAEBankAccount, UAEBankStatement
from app.models.workspace import WorkspaceRole

WS_A = "aaaaaaaa-0000-4000-8000-000000000001"
BANK_CODE = "1002"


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
        "recon_workspaces", "match_groups", "book_transactions", "bank_transactions",
        "subledger_transactions", "recon_adjustments", "recon_exceptions", "recon_audit_trail",
        "uae_journal_entries", "uae_journal_lines", "uae_accounts", "uae_bank_accounts", "uae_bank_statements",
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


def _seed_bank_account(factory) -> None:
    db = factory()
    acct = UAEAccount(id=str(uuid.uuid4()), tenant_id=WS_A, code=BANK_CODE, name="Cash at Bank - ENBD",
                       account_type="Asset")
    db.add(acct)
    db.flush()
    ba = UAEBankAccount(id=str(uuid.uuid4()), tenant_id=WS_A, bank_name="ENBD", account_number="001-234",
                         gl_account_id=acct.id)
    db.add(ba)
    db.commit()
    db.close()


def _make_workspace(client, **extra) -> int:
    body = {"workspace_name": "Nov bank", "period_start": "2026-11-01", "period_end": "2026-11-30", **extra}
    r = client.post("/api/recon/workspace", json=body)
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _sign_off(client, ws_id: int):
    client.post(f"/api/recon/workspace/{ws_id}/preparer-signoff")
    return client.post(f"/api/recon/workspace/{ws_id}/reviewer-signoff")


def test_locking_a_reconciled_workspace_publishes_the_balance_to_the_bank_account(client, factory):
    _seed_bank_account(factory)
    ws_id = _make_workspace(client, bank_gl_account_code=BANK_CODE)

    db = factory()
    db.add(BookTransaction(workspace_id=ws_id, txn_date=date(2026, 11, 5), amount=100.0, debit_credit="D"))
    db.add(BankTransaction(workspace_id=ws_id, txn_date=date(2026, 11, 5), amount=100.0, debit_credit="D"))
    db.commit()
    db.close()

    r = _sign_off(client, ws_id)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["downstream"]["published"] is True
    assert out["downstream"]["closing_balance"] == 100.0

    db = factory()
    ba = db.query(UAEBankAccount).first()
    assert float(ba.last_reconciled_balance) == 100.0
    assert ba.last_reconciled_date is not None
    stmt = db.query(UAEBankStatement).filter_by(bank_account_id=ba.id).first()
    assert stmt is not None
    assert stmt.status == "reconciled"
    assert float(stmt.closing_balance) == 100.0
    db.close()


def test_a_workspace_with_no_bank_gl_account_code_publishes_nothing(client, factory):
    ws_id = _make_workspace(client)
    r = _sign_off(client, ws_id)
    assert r.status_code == 200, r.text
    assert r.json()["downstream"]["published"] is False


def test_a_bank_account_not_linked_to_the_recon_workspace_account_code_is_left_alone(client, factory):
    _seed_bank_account(factory)
    ws_id = _make_workspace(client, bank_gl_account_code="9999")  # no such GL account seeded
    r = _sign_off(client, ws_id)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["downstream"]["published"] is False

    db = factory()
    ba = db.query(UAEBankAccount).first()
    assert ba.last_reconciled_balance is None
    db.close()
