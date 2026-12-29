"""Closes the "matching against AP payments, AR receipts and existing
GL transactions" gap: the book side of a reconciliation workspace used
to come only from a manually uploaded file. import/book-from-gl pulls
it from the live, posted GL for one bank account instead -- the same
account AP bills and AR receipts already post to through their own
services, so this picks those postings up without a separate AP/AR
join or new matching logic."""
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
from app.models.bank_recon import BookTransaction
from app.models.uae_accounting_full import UAEAccount, UAEJournalEntry, UAEJournalLine
from app.models.workspace import WorkspaceRole

WS_A = "aaaaaaaa-0000-4000-8000-000000000001"
NEW_WS = {"workspace_name": "Nov bank", "period_start": "2026-11-01", "period_end": "2026-11-30"}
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
        "uae_journal_entries", "uae_journal_lines", "uae_accounts",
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


def _post_je(factory, *, entry_number: str, entry_date, bank_debit: float = 0, bank_credit: float = 0,
             source: str = "manual", status: str = "posted") -> None:
    db = factory()
    je = UAEJournalEntry(
        id=str(uuid.uuid4()), tenant_id=WS_A, entry_number=entry_number, entry_date=entry_date,
        period=entry_date.strftime("%Y-%m"), description=f"{source} posting", source=source, status=status,
    )
    db.add(je)
    db.flush()
    db.add(UAEJournalLine(id=str(uuid.uuid4()), journal_entry_id=je.id, account_code=BANK_CODE,
                           account_name="Cash at Bank", debit=bank_debit, credit=bank_credit))
    other_code = "7140" if bank_credit else "1100"
    db.add(UAEJournalLine(id=str(uuid.uuid4()), journal_entry_id=je.id, account_code=other_code,
                           account_name="Contra", debit=bank_credit, credit=bank_debit))
    db.commit()
    db.close()


def test_import_pulls_posted_gl_lines_for_the_bank_account(client, factory):
    ws_id = _make_workspace(client)
    _post_je(factory, entry_number="JE-0001", entry_date=date(2026, 11, 5), bank_credit=500.0, source="ap_invoice")
    _post_je(factory, entry_number="JE-0002", entry_date=date(2026, 11, 10), bank_debit=1200.0, source="ar_invoice")

    r = client.post(f"/api/recon/workspace/{ws_id}/import/book-from-gl?bank_gl_account_code={BANK_CODE}")
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["lines_imported"] == 2

    db = factory()
    rows = db.query(BookTransaction).filter_by(workspace_id=ws_id).all()
    assert len(rows) == 2
    amounts = sorted(float(r.amount) for r in rows)
    assert amounts == [500.0, 1200.0]
    assert all(r.source_system.startswith("live_gl:") for r in rows)
    db.close()


def test_import_excludes_other_accounts_and_other_periods_and_unposted_entries(client, factory):
    ws_id = _make_workspace(client)
    _post_je(factory, entry_number="JE-0003", entry_date=date(2026, 11, 5), bank_debit=10.0)
    _post_je(factory, entry_number="JE-0004", entry_date=date(2026, 10, 5), bank_debit=20.0)  # outside period
    _post_je(factory, entry_number="JE-0005", entry_date=date(2026, 11, 6), bank_debit=30.0, status="draft")  # unposted

    db = factory()
    je_other = UAEJournalEntry(id=str(uuid.uuid4()), tenant_id=WS_A, entry_number="JE-0006",
                                entry_date=date(2026, 11, 7), period="2026-11", status="posted", source="manual")
    db.add(je_other)
    db.flush()
    db.add(UAEJournalLine(id=str(uuid.uuid4()), journal_entry_id=je_other.id, account_code="9999",
                           account_name="Other account", debit=40.0, credit=0))
    db.commit()
    db.close()

    r = client.post(f"/api/recon/workspace/{ws_id}/import/book-from-gl?bank_gl_account_code={BANK_CODE}")
    assert r.status_code == 200, r.text
    assert r.json()["lines_imported"] == 1


def test_importing_twice_does_not_duplicate_the_same_journal_lines(client, factory):
    ws_id = _make_workspace(client)
    _post_je(factory, entry_number="JE-0007", entry_date=date(2026, 11, 8), bank_debit=75.0)

    first = client.post(f"/api/recon/workspace/{ws_id}/import/book-from-gl?bank_gl_account_code={BANK_CODE}")
    assert first.json()["lines_imported"] == 1
    second = client.post(f"/api/recon/workspace/{ws_id}/import/book-from-gl?bank_gl_account_code={BANK_CODE}")
    assert second.json()["lines_imported"] == 0
    assert second.json()["lines_skipped_already_imported"] == 1

    db = factory()
    assert db.query(BookTransaction).filter_by(workspace_id=ws_id).count() == 1
    db.close()
