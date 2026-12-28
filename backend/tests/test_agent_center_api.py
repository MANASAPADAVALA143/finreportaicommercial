"""Agent Management Centre API: roles, company isolation, configuration limits, secrets (SQLite, mocked model)."""
from __future__ import annotations

import json
import os
from types import SimpleNamespace

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core import company_access
from app.core.database import get_db
from app.middleware.product_role_middleware import _path_allowed
from app.middleware.workspace import WorkspaceContext, validate_workspace
from app.models.agent_framework import FRAMEWORK_MODELS, AgentApproval, AgentExecution, AgentFinding
from app.models.ai_cfo import AiCfoApprovalRequest, AiCfoFinding, AiCfoInvestigation, AiCfoToolCall
from app.models.ai_close import AiCloseControls, AiCloseException, AiCloseJournalProposal, AiCloseRun, AiCloseTask
from app.models.company_setup import AccountingPeriod, UaeCompanyProfile
from app.models.uae_accounting_full import (
    UAEAccount, UAEBankAccount, UAEBankStatement, UAEBankStatementLine, UAECustomer, UAEJournalEntry, UAEJournalLine, UAESalesInvoice,
)
from app.models.workspace import WorkspaceRole
from app.models.workspace_audit import WorkspaceAuditLog
from app.routers import agent_center
from app.services import llm_service
from app.services.agent_framework import engine, providers
from app.services.ai_cfo.demo import seed_demo_company
from app.models.client_data import ApCompany
from app.models.fpa_master import FpaMasterRow

WS = {"A": "aaaaaaaa-0000-4000-8000-000000000001", "B": "bbbbbbbb-0000-4000-8000-000000000002"}
BASE = "/api/agent-center"
CONFIG = {"enabled": True}


@pytest.fixture()
def factory():
    eng = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    for m in (*FRAMEWORK_MODELS, WorkspaceAuditLog, UaeCompanyProfile, ApCompany, FpaMasterRow, UAEAccount, UAEJournalEntry, UAEJournalLine, AiCloseControls,
              AiCfoFinding, AiCfoInvestigation, AiCfoToolCall, AiCfoApprovalRequest, AccountingPeriod, UAEBankAccount, UAEBankStatement,
              UAEBankStatementLine, UAECustomer, UAESalesInvoice, AiCloseRun, AiCloseTask, AiCloseException, AiCloseJournalProposal):
        m.__table__.create(eng)
    return sessionmaker(bind=eng)


@pytest.fixture()
def api(factory, monkeypatch):
    db = factory()
    company = {k: seed_demo_company(db, w)["company_id"] for k, w in WS.items()}
    db.close()
    state = SimpleNamespace(role="owner", ws="A", company=company, user=SimpleNamespace(id="u1", email="u1@test.invalid", role="accountant"))
    monkeypatch.setattr(company_access, "_company_workspace_ids",
                        lambda d, cid: iter([p.workspace_id] if (p := d.get(UaeCompanyProfile, cid)) else []))
    monkeypatch.setattr(company_access, "_workspace_role", lambda _d, _c, ws: state.role if ws == WS[state.ws] else None)
    monkeypatch.setenv("AGENT_PROVIDER", "mock")
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.delenv("RENDER", raising=False)
    monkeypatch.setattr(engine, "dispatch", lambda eid, sf: engine.run_execution(eid, sf))
    monkeypatch.setattr(agent_center, "session_factory", factory)
    app = FastAPI()
    app.include_router(agent_center.router)

    def _db():
        d = factory()
        try:
            yield d
        finally:
            d.close()

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[validate_workspace] = lambda: WorkspaceContext(
        workspace_id=WS[state.ws], workspace=SimpleNamespace(id=WS[state.ws]), user=state.user,
        role=WorkspaceRole(state.role) if state.role else None)
    c = TestClient(app)

    def call(method, path, body=None, company="A", **params):
        r = c.request(method, BASE + path, json=body, params={"company_id": state.company[company], **params})
        return r.status_code, (r.json() if r.content else None)

    state.call, state.factory = call, factory
    return state


def test_agents_are_off_until_a_manager_enables_them(api):
    code, agents = api.call("GET", "/agents")
    assert code == 200 and len(agents) == 6 and not any(a["config"]["enabled"] for a in agents)
    assert api.call("POST", "/agents/financial_reporting/run", {})[1]["detail"].endswith("is not enabled for this company")
    assert api.call("PUT", "/agents/financial_reporting/config", CONFIG)[0] == 200
    code, run = api.call("POST", "/agents/financial_reporting/run", {})
    assert code == 202
    ex = api.call("GET", f"/executions/{run['id']}")[1]
    assert ex["status"] == "completed" and ex["provider"] == "mock" and len(ex["tool_calls"]) > 3
    assert all(t["outcome"] == "ok" for t in ex["tool_calls"]), [t for t in ex["tool_calls"] if t["outcome"] != "ok"]


@pytest.mark.parametrize("role,run,manage", [("viewer", 403, 403), ("accountant", 409, 403), ("finance_manager", 409, 200), ("owner", 409, 200)])
def test_roles(api, role, run, manage):
    api.role = role
    assert api.call("GET", "/overview")[0] == 200
    assert api.call("POST", "/agents/working_capital/run", {})[0] == run
    assert api.call("PUT", "/agents/working_capital/config", {"enabled": False})[0] == manage
    t = {"agent_key": "working_capital", "kind": "schedule", "cadence": "daily", "run_hour": 6}
    assert api.call("POST", "/triggers", t)[0] == (201 if manage == 200 else 403)
    assert api.call("POST", "/approvals/1/decision", {"decision": "approve"})[0] == (404 if manage == 200 else 403)


def seed_rows(api, company="A"):
    d = api.factory()
    ids = dict(workspace_id=WS[company], company_id=api.company[company])
    ex = AgentExecution(**ids, agent_key="ar_intelligence", request_text="x", status="completed")
    d.add(ex)
    d.flush()
    from datetime import datetime, timedelta, timezone
    f = AgentFinding(**ids, execution_id=ex.id, agent_key="ar_intelligence", kind="exception", severity="high", title="t", detail="d")
    a = AgentApproval(**ids, execution_id=ex.id, agent_key="ar_intelligence", action_type="send_collection_email", title="t", rationale="r",
                      payload_json={}, payload_sha="x", expires_at=datetime.now(timezone.utc) + timedelta(days=1))
    d.add_all([f, a])
    d.commit()
    out = (ex.id, f.id, a.id)
    d.close()
    return out


def test_other_workspace_cannot_see_or_act_on_anything(api):
    ex, f, a = seed_rows(api, "B")
    for method, path, body in (
        ("GET", "/overview", None), ("GET", "/agents", None), ("GET", "/executions", None), ("GET", "/findings", None),
        ("GET", "/approvals", None), ("GET", "/usage", None), ("GET", "/audit", None), ("GET", "/triggers", None),
        ("PUT", "/agents/working_capital/config", CONFIG), ("POST", "/agents/working_capital/run", {}),
    ):
        assert api.call(method, path, body, company="B")[0] == 403, path
    # Their ids through my own company
    assert api.call("GET", f"/executions/{ex}")[0] == 404
    assert api.call("PATCH", f"/findings/{f}", {"status": "accepted"})[0] == 404
    assert api.call("POST", f"/approvals/{a}/decision", {"decision": "approve"})[0] == 404
    assert api.call("GET", "/executions")[1] == [] and api.call("GET", "/findings")[1] == []


def test_guest_cannot_decide_and_tampered_request_fails_closed(api):
    _e, _f, a = seed_rows(api)
    user, api.user = api.user, SimpleNamespace(id=None, email=None, role="accountant")
    assert api.call("POST", f"/approvals/{a}/decision", {"decision": "approve"})[0] == 403
    api.user = user
    assert api.call("POST", f"/approvals/{a}/decision", {"decision": "approve"})[1]["status"] == "failed"  # sha does not match
    assert api.call("POST", f"/approvals/{a}/decision", {"decision": "approve"})[0] == 409


def test_configuration_limits(api):
    put = lambda **b: api.call("PUT", "/agents/working_capital/config", {"enabled": True, **b})[0]  # noqa: E731
    assert put(max_cost_usd=1000) == put(max_steps=999) == put(daily_run_limit=0) == 422
    assert put(model="some-other-model") == put(disabled_tools=["submit_result"]) == put(disabled_tools=["propose_payment_run"]) == 422
    assert put(model="claude-sonnet-4-6", disabled_tools=["simulate_cash_action"]) == 200
    log = api.call("GET", "/audit")[1]
    assert log[0]["action"] == "agent.config.changed" and log[0]["user_email"] == "u1@test.invalid"


def test_same_request_key_returns_the_same_run(api):
    api.call("PUT", "/agents/working_capital/config", CONFIG)
    api.call("PUT", "/agents/financial_reporting/config", CONFIG)
    a = api.call("POST", "/agents/financial_reporting/run", {"idempotency_key": "k1"})[1]
    b = api.call("POST", "/agents/financial_reporting/run", {"idempotency_key": "k1"})[1]
    assert a["id"] == b["id"] and a["created"] and not b["created"]
    assert api.call("POST", "/agents/working_capital/run", {"idempotency_key": "k1"})[0] == 409


def test_api_key_never_appears_in_any_response(api, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-SECRET")
    api.call("PUT", "/agents/financial_reporting/config", CONFIG)
    rid = api.call("POST", "/agents/financial_reporting/run", {})[1]["id"]
    text = json.dumps([api.call("GET", p) for p in ("/overview", "/agents", "/executions", f"/executions/{rid}", "/usage", "/audit")])
    assert "SECRET" not in text and "sk-ant" not in text


def test_mock_provider_is_refused_in_production(monkeypatch):
    monkeypatch.setenv("AGENT_PROVIDER", "mock")
    for k, v in (("ENVIRONMENT", "production"), ("RENDER", "true")):
        monkeypatch.setenv("ENVIRONMENT", "test")
        monkeypatch.delenv("RENDER", raising=False)
        assert providers.get_provider().name == "mock"
        monkeypatch.setenv(k, v)
        assert providers.get_provider().name == "anthropic"


def test_triggers_validate_and_can_be_changed_and_removed(api):
    ok = {"agent_key": "working_capital", "kind": "schedule", "cadence": "weekly", "run_day": 0, "run_hour": 6}
    for bad in ({"run_day": None}, {"run_day": 9}, {"cadence": None}, {"timezone": "Mars/Base"}, {"kind": "event"}, {"kind": "event", "event_type": "x"}):
        assert api.call("POST", "/triggers", {**ok, **bad})[0] == 422, bad
    code, t = api.call("POST", "/triggers", ok)
    assert code == 201 and t["next_run_at"]
    assert api.call("PUT", f"/triggers/{t['id']}", {**ok, "enabled": False})[1]["enabled"] is False
    assert api.call("DELETE", f"/triggers/{t['id']}")[0] == 204 and api.call("GET", "/triggers")[1] == []


def test_missing_tables_give_a_clear_answer(api, factory):
    for m in reversed(FRAMEWORK_MODELS):
        m.__table__.drop(factory.kw["bind"])
    code, body = api.call("GET", "/overview")
    assert code == 503 and "migration 039" in body["detail"]


def test_restricted_product_roles_cannot_reach_the_centre():
    assert _path_allowed("full_access", "", BASE + "/overview")
    for role in ("uae_client", "uae_suite", "india_client", "fpa_client"):
        assert not _path_allowed(role, "", BASE + "/overview"), role


def test_llm_service_reports_usage_caches_prompt_and_keeps_thinking(monkeypatch):
    sent = {}

    class Block(SimpleNamespace):
        def model_dump(self, **_k): return {"type": self.type, "thinking": "", "signature": "sig"}

    class Client:
        def __init__(self, **kw):
            sent["client"] = kw
            self.messages = self

        def create(self, **kw):
            sent["request"] = kw
            return SimpleNamespace(stop_reason="tool_use", content=[Block(type="thinking"), SimpleNamespace(type="tool_use", id="1", name="t", input={})],
                                   usage=SimpleNamespace(input_tokens=5, output_tokens=6, cache_read_input_tokens=7, cache_creation_input_tokens=None))

    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    monkeypatch.setattr(llm_service, "Anthropic", Client)
    r = llm_service.chat_with_tools([], [], system="s", timeout=30, max_retries=1, cache_prompt=True)
    assert r["usage"] == {"input_tokens": 5, "output_tokens": 6, "cache_read_tokens": 7, "cache_write_tokens": 0}
    assert r["content"][0] == {"type": "thinking", "thinking": "", "signature": "sig"}
    assert sent["client"] == {"api_key": "k", "max_retries": 1, "timeout": 30}
    assert sent["request"]["system"][0]["cache_control"] == {"type": "ephemeral"}


def test_only_a_platform_admin_can_stop_or_restart_all_agents(api):
    for role in ("viewer", "accountant", "finance_manager", "owner"):
        api.role = role
        assert api.call("PUT", "/kill-switch", {"halted": True})[0] == 403
        assert api.call("GET", "/overview")[1]["kill_switch"] == {"halted": False, "by_server_setting": False, "changed_by": None, "changed_at": None, "can_change": False}
    assert api.call("PUT", "/agents/working_capital/config", CONFIG)[0] == 200
    api.user.role = "super_admin"
    code, state = api.call("PUT", "/kill-switch", {"halted": True, "note": "Test"})
    assert code == 200 and state["halted"] and state["changed_by"] == "u1@test.invalid"
    api.user.role = "accountant"
    code, refused = api.call("POST", "/agents/working_capital/run", {})
    assert code == 409 and "stopped" in refused["detail"]
    assert api.call("GET", "/overview")[1]["agents_enabled"] == 1  # each company's own settings are kept
    db = api.factory()
    entry = db.query(WorkspaceAuditLog).filter_by(action="agent.kill_switch.on").one()
    assert entry.user_email == "u1@test.invalid"
    db.close()
    api.user.role = "super_admin"
    assert api.call("PUT", "/kill-switch", {"halted": False})[1]["halted"] is False
    assert api.call("POST", "/agents/working_capital/run", {})[0] == 202
