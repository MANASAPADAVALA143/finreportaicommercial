"""Phase 4 Step 1 — Zoho Books GL/Trial Balance retrieval, feeding the same
revision-managed Trial Balance pipeline as Tally. Covers: response
flattening/normalisation, account-type pre-mapping, pagination, rate-limit
retry, token-expiry error surfacing, and revision linkage reuse."""
from __future__ import annotations

from datetime import date

import httpx
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.api.routes.erp_integration import _apply_tally_prefill, _persist_trial_balance_from_df
from app.core.database import Base
from app.models.adjustment_journal import (
    AdjustmentJournal,
    AdjustmentJournalLine,
    AdjustmentReconciliationDecision,
)
from app.models.ifrs_statement import (
    GeneratedStatement,
    GLMapping,
    IFRSLineItemMaster,
    IFRSLink,
    StatementLineItem,
    TrialBalance,
    TrialBalanceLine,
)
from app.services.revision_service import revision_readiness
from app.services.zoho_service import ZohoAuthError, ZohoRateLimitError, ZohoService


def _session() -> Session:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(
        engine,
        tables=[
            TrialBalance.__table__,
            TrialBalanceLine.__table__,
            GLMapping.__table__,
            GeneratedStatement.__table__,
            StatementLineItem.__table__,
            IFRSLink.__table__,
            IFRSLineItemMaster.__table__,
            AdjustmentJournal.__table__,
            AdjustmentJournalLine.__table__,
            AdjustmentReconciliationDecision.__table__,
        ],
    )
    return sessionmaker(bind=engine)()


def _patched_async_client(monkeypatch, responses: list[httpx.Response]):
    """Minimal httpx.AsyncClient MockTransport injection, same approach as
    tests/test_ap_erp_connectors.py's _async_client_and_transport."""
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return responses[min(len(calls) - 1, len(responses) - 1)]

    transport = httpx.MockTransport(handler)
    real_init = httpx.AsyncClient.__init__

    def _patched_init(self, *a, **kw):
        kw["transport"] = transport
        real_init(self, *a, **kw)

    monkeypatch.setattr(httpx.AsyncClient, "__init__", _patched_init)
    return calls


# ── flattening / normalisation ────────────────────────────────────────────────


def test_flatten_handles_nested_category_groups():
    svc = ZohoService()
    nested = {
        "account_types": [
            {
                "name": "Assets",
                "accounts": [
                    {"account_id": "1001", "account_name": "Cash", "account_type": "cash", "debit": 500, "credit": 0},
                    {"account_id": "1002", "account_name": "Bank", "account_type": "bank", "debit_total": 200, "credit_total": 0},
                ],
            },
            {
                "name": "Liabilities",
                "accounts": [
                    {"account_id": "2001", "account_name": "Creditors", "account_type": "accounts_payable", "closing_balance": -300},
                ],
            },
        ]
    }
    rows = svc._flatten_trial_balance(nested)
    ids = {r["account_id"] for r in rows}
    assert ids == {"1001", "1002", "2001"}


def test_format_trial_balance_handles_all_three_balance_shapes():
    svc = ZohoService()
    rows = [
        {"account_id": "1001", "account_name": "Cash", "account_type": "cash", "debit": 500, "credit": 0},
        {"account_id": "1002", "account_name": "Bank", "account_type": "bank", "debit_total": 200, "credit_total": 0},
        {"account_id": "2001", "account_name": "Creditors", "account_type": "accounts_payable", "closing_balance": -300},
    ]
    df = svc.format_trial_balance_for_ifrs(rows)
    by_code = {r["gl_code"]: r for _, r in df.iterrows()}
    assert by_code["1001"]["net_amount"] == 500
    assert by_code["1002"]["net_amount"] == 200
    assert by_code["2001"]["debit"] == 0
    assert by_code["2001"]["credit"] == 300


def test_format_trial_balance_raises_on_empty_result():
    svc = ZohoService()
    with pytest.raises(RuntimeError):
        svc.format_trial_balance_for_ifrs([])


def test_auto_map_known_and_unknown_account_types():
    svc = ZohoService()
    df = svc.format_trial_balance_for_ifrs([
        {"account_id": "1001", "account_name": "Cash", "account_type": "cash", "debit": 500, "credit": 0},
        {"account_id": "9999", "account_name": "Mystery GL", "account_type": "something_unmapped", "debit": 50, "credit": 0},
    ])
    mapped = svc.auto_map_from_zoho_accounts(df)
    by_code = {r["gl_code"]: r for _, r in mapped.iterrows()}
    assert by_code["1001"]["ifrs_line_item"] == "Cash and cash equivalents"
    assert by_code["1001"]["mapping_source"] == "zoho_account_type"
    assert by_code["9999"]["mapping_source"] == "needs_ai"
    assert by_code["9999"]["ifrs_line_item"] == ""


# ── pagination, rate limit, auth error ────────────────────────────────────────


@pytest.mark.anyio
async def test_get_trial_balance_follows_pagination(monkeypatch):
    page1 = {
        "trial_balance": [{"account_id": "1", "account_name": "A", "debit": 10, "credit": 0}],
        "page_context": {"has_more_page": True},
    }
    page2 = {
        "trial_balance": [{"account_id": "2", "account_name": "B", "debit": 20, "credit": 0}],
        "page_context": {"has_more_page": False},
    }
    calls = _patched_async_client(monkeypatch, [
        httpx.Response(200, json=page1),
        httpx.Response(200, json=page2),
    ])
    svc = ZohoService()
    rows = await svc.get_trial_balance("org-1", "tok", date(2025, 1, 1), date(2025, 12, 31))
    assert len(calls) == 2
    assert {r["account_id"] for r in rows} == {"1", "2"}


@pytest.mark.anyio
async def test_get_trial_balance_retries_once_on_429_then_succeeds(monkeypatch):
    ok = {"trial_balance": [{"account_id": "1", "account_name": "A", "debit": 10, "credit": 0}], "page_context": {}}
    _patched_async_client(monkeypatch, [
        httpx.Response(429, headers={"Retry-After": "0"}, json={"message": "rate limited"}),
        httpx.Response(200, json=ok),
    ])
    svc = ZohoService()
    rows = await svc.get_trial_balance("org-1", "tok", date(2025, 1, 1), date(2025, 12, 31))
    assert len(rows) == 1


@pytest.mark.anyio
async def test_get_trial_balance_raises_rate_limit_error_after_second_429(monkeypatch):
    _patched_async_client(monkeypatch, [
        httpx.Response(429, headers={"Retry-After": "0"}, json={}),
        httpx.Response(429, headers={"Retry-After": "0"}, json={}),
    ])
    svc = ZohoService()
    with pytest.raises(ZohoRateLimitError):
        await svc.get_trial_balance("org-1", "tok", date(2025, 1, 1), date(2025, 12, 31))


@pytest.mark.anyio
async def test_get_trial_balance_raises_auth_error_on_401(monkeypatch):
    _patched_async_client(monkeypatch, [httpx.Response(401, json={"message": "invalid token"})])
    svc = ZohoService()
    with pytest.raises(ZohoAuthError):
        await svc.get_trial_balance("org-1", "tok", date(2025, 1, 1), date(2025, 12, 31))


# ── revision pipeline reuse (same path Tally uses) ────────────────────────────


def test_zoho_pull_reuses_revision_pipeline_with_stable_account_ids():
    """Zoho's account_id (used as gl_code) is stable across pulls, unlike
    Tally's synthesised counter codes -- confirms the shared
    _persist_trial_balance_from_df revision-linking logic works for it."""
    db = _session()
    svc = ZohoService()

    df1 = svc.format_trial_balance_for_ifrs([
        {"account_id": "1001", "account_name": "Cash", "account_type": "cash", "debit": 500, "credit": 0},
        {"account_id": "2001", "account_name": "Creditors", "account_type": "accounts_payable", "debit": 0, "credit": 200},
    ])
    mapped1 = svc.auto_map_from_zoho_accounts(df1)
    tb1, rev1 = _persist_trial_balance_from_df(
        db, "co-1", "Acme (Zoho)", date(2025, 1, 1), date(2025, 12, 31), "AED", mapped1, "zoho_v1.json",
    )
    assert rev1 is None
    lines1 = db.query(TrialBalanceLine).filter(TrialBalanceLine.trial_balance_id == tb1.id).all()
    _apply_tally_prefill(db, "co-1", tb1, lines1, mapped1)
    for m in db.query(GLMapping).filter(GLMapping.trial_balance_id == tb1.id):
        m.is_confirmed = True
        m.locked = True
    db.commit()

    # Re-pull: balance changed, one new account appeared.
    df2 = svc.format_trial_balance_for_ifrs([
        {"account_id": "1001", "account_name": "Cash", "account_type": "cash", "debit": 650, "credit": 0},
        {"account_id": "2001", "account_name": "Creditors", "account_type": "accounts_payable", "debit": 0, "credit": 200},
        {"account_id": "3001", "account_name": "New fee income", "account_type": "other_income", "debit": 0, "credit": 40},
    ])
    mapped2 = svc.auto_map_from_zoho_accounts(df2)
    tb2, rev2 = _persist_trial_balance_from_df(
        db, "co-1", "Acme (Zoho)", date(2025, 1, 1), date(2025, 12, 31), "AED", mapped2, "zoho_v2.json",
    )
    assert rev2 is not None
    assert rev2["revises_trial_balance_id"] == tb1.id
    assert rev2["new_accounts"] == ["3001"]
    assert set(rev2["mappings_carried_forward"]) == {"1001", "2001"}

    readiness = revision_readiness(tb2.id, "co-1", db)
    assert not readiness["ready"]
    assert any("3001" in r for r in readiness["blocking_reasons"])


def test_identical_zoho_pull_same_period_still_links_but_no_changes():
    """An identical re-pull (nothing changed) still links as a revision (it
    is a separate TB row) but the diff reports no new/removed/changed
    accounts, and every account's mapping is carried forward -- so once
    linked it is immediately ready (no manual review needed for an
    unchanged source)."""
    db = _session()
    svc = ZohoService()
    df1 = svc.format_trial_balance_for_ifrs([
        {"account_id": "1001", "account_name": "Cash", "account_type": "cash", "debit": 500, "credit": 0},
    ])
    mapped1 = svc.auto_map_from_zoho_accounts(df1)
    tb1, _ = _persist_trial_balance_from_df(
        db, "co-1", "Acme (Zoho)", date(2025, 1, 1), date(2025, 12, 31), "AED", mapped1, "zoho_v1.json",
    )
    lines1 = db.query(TrialBalanceLine).filter(TrialBalanceLine.trial_balance_id == tb1.id).all()
    _apply_tally_prefill(db, "co-1", tb1, lines1, mapped1)
    for m in db.query(GLMapping).filter(GLMapping.trial_balance_id == tb1.id):
        m.is_confirmed = True
        m.locked = True
    db.commit()

    df2 = svc.format_trial_balance_for_ifrs([
        {"account_id": "1001", "account_name": "Cash", "account_type": "cash", "debit": 500, "credit": 0},
    ])
    mapped2 = svc.auto_map_from_zoho_accounts(df2)
    tb2, rev2 = _persist_trial_balance_from_df(
        db, "co-1", "Acme (Zoho)", date(2025, 1, 1), date(2025, 12, 31), "AED", mapped2, "zoho_v2.json",
    )
    assert rev2["new_accounts"] == []
    assert rev2["removed_accounts"] == []
    assert rev2["changed_accounts"] == []
    assert rev2["mappings_carried_forward"] == ["1001"]

    readiness = revision_readiness(tb2.id, "co-1", db)
    assert readiness["ready"]
