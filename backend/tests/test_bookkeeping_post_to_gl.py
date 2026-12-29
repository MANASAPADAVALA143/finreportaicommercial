"""Bookkeeping Autopilot is a separate engine from the UAE GL that AP/AR/
bank-recon post through -- this does not merge them. post-to-gl is the
one explicit, human-triggered bridge: a reviewed transaction with no
outstanding receipt can be posted as a real journal entry, one at a
time, the same pattern as AP's approve-and-post and bank-recon's
post-to-gl."""
from __future__ import annotations

import os
from datetime import datetime
from types import SimpleNamespace

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models.bookkeeping as bk_models
from app.api.routes import bookkeeping as bk
from app.core import company_access
from app.core.database import Base, get_db
from app.middleware.workspace import WorkspaceContext, validate_workspace
from app.models.bookkeeping import BookkeepingTransaction, MissingReceiptRow, TransactionCategoryRow
import app.models.company_setup  # noqa: F401 -- registers accounting_periods on Base.metadata
from app.models.uae_accounting_full import UAEJournalEntry, UAEJournalLine
from app.models.workspace import WorkspaceRole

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
    monkeypatch.setattr(company_access, "_company_workspace_ids", lambda _db, _cid: [])
    return Env()


@pytest.fixture()
def factory():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    bk_tables = [
        obj.__table__
        for obj in vars(bk_models).values()
        if isinstance(obj, type) and hasattr(obj, "__table__") and obj.__module__ == bk_models.__name__
    ]
    gl_tables = [t for t in Base.metadata.sorted_tables if t.name in {
        "uae_journal_entries", "uae_journal_lines", "accounting_periods",
    }]
    Base.metadata.create_all(engine, tables=bk_tables + gl_tables)
    return sessionmaker(bind=engine)


@pytest.fixture()
def client(factory, env):
    app = FastAPI()
    app.include_router(bk.router)

    def _db():
        db = factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[validate_workspace] = env.ctx
    return TestClient(app)


def _key() -> str:
    return f"ws:{WS_A}:client-1"


def _txn(factory, *, auto_approved: bool = True, flag_for_review: bool = False, missing_receipt: bool = False,
          txn_type: str = "debit") -> int:
    db = factory()
    t = BookkeepingTransaction(
        client_id=_key(), period_year=2026, period_month=11, txn_date=datetime(2026, 11, 5),
        description="Office supplies", amount=250.0, type=txn_type,
        auto_approved=auto_approved, flag_for_review=flag_for_review, category="Office Supplies",
    )
    db.add(t)
    db.flush()
    if missing_receipt:
        db.add(MissingReceiptRow(transaction_id=t.id, amount=250.0, resolved=False))
    db.commit()
    tid = t.id
    db.close()
    return tid


def _post_body(**overrides) -> dict:
    body = {
        "client_id": "client-1",
        "expense_account_code": "5100",
        "bank_account_code": "1002",
        "posted_by": "reviewer@example.com",
    }
    body.update(overrides)
    return body


def test_an_approved_transaction_with_no_missing_receipt_posts_a_real_je(client, factory):
    tid = _txn(factory, auto_approved=True)
    r = client.post(f"/api/bookkeeping/transactions/{tid}/post-to-gl", json=_post_body())
    assert r.status_code == 200, r.text
    je_id = r.json()["journal_entry_id"]

    db = factory()
    je = db.query(UAEJournalEntry).filter_by(id=je_id).first()
    assert je is not None
    assert je.tenant_id == WS_A
    assert je.status == "posted"
    lines = db.query(UAEJournalLine).filter_by(journal_entry_id=je.id).all()
    by_code = {l.account_code: l for l in lines}
    assert float(by_code["5100"].debit) == 250.0
    assert float(by_code["1002"].credit) == 250.0
    db.close()


def test_a_transaction_still_flagged_for_review_cannot_be_posted(client, factory):
    tid = _txn(factory, auto_approved=False, flag_for_review=True)
    r = client.post(f"/api/bookkeeping/transactions/{tid}/post-to-gl", json=_post_body())
    assert r.status_code == 422, r.text


def test_a_staff_corrected_transaction_can_be_posted_even_if_still_flagged(client, factory):
    tid = _txn(factory, auto_approved=False, flag_for_review=True)
    db = factory()
    db.add(TransactionCategoryRow(transaction_id=tid, category="Office Supplies", confidence=0.5,
                                   method="staff", staff_corrected=True))
    db.commit()
    db.close()
    r = client.post(f"/api/bookkeeping/transactions/{tid}/post-to-gl", json=_post_body())
    assert r.status_code == 200, r.text


def test_an_unresolved_missing_receipt_blocks_posting(client, factory):
    tid = _txn(factory, auto_approved=True, missing_receipt=True)
    r = client.post(f"/api/bookkeeping/transactions/{tid}/post-to-gl", json=_post_body())
    assert r.status_code == 422, r.text
    assert "receipt" in r.text.lower()


def test_posting_the_same_transaction_twice_is_rejected(client, factory):
    tid = _txn(factory, auto_approved=True)
    first = client.post(f"/api/bookkeeping/transactions/{tid}/post-to-gl", json=_post_body())
    assert first.status_code == 200, first.text
    second = client.post(f"/api/bookkeeping/transactions/{tid}/post-to-gl", json=_post_body())
    assert second.status_code == 409, second.text


def test_a_credit_type_transaction_debits_bank_and_credits_the_expense_account(client, factory):
    tid = _txn(factory, auto_approved=True, txn_type="credit")
    r = client.post(f"/api/bookkeeping/transactions/{tid}/post-to-gl", json=_post_body())
    assert r.status_code == 200, r.text
    je_id = r.json()["journal_entry_id"]

    db = factory()
    lines = db.query(UAEJournalLine).filter_by(journal_entry_id=je_id).all()
    by_code = {l.account_code: l for l in lines}
    assert float(by_code["1002"].debit) == 250.0
    assert float(by_code["5100"].credit) == 250.0
    db.close()
