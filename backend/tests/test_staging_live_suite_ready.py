"""Is the live AI suite ready to spend money? Free: no model is called.

The live checks look for certain facts in each agent's answer. This proves that the agent's own tools return those
facts, after the privacy filter, so a failed live check means the model and not the test data.
"""
import json

import pytest

from tests import _live_ai as live
from tests._staging_pg import SessionFactory, TODAY
from tests.test_staging_phase1_acceptance import FakeSupabase
from app.core.claude_model import DEFAULT_CLAUDE_MODEL
from app.models.agent_framework import AgentExecution
from app.services.agent_framework import engine
from app.services.agent_framework.core import ANALYSE, READ, ToolContext
from app.services.ai_cfo.ledger import LedgerScope
from app.services.agent_framework.pricing import PRICES
from app.services.agent_framework.registry import AGENTS

ARGS = {"get_transactions": {"account_code": "7101", "period": f"{TODAY:%Y-%m}"}}


@pytest.fixture(scope="module")
def world():
    mp, sb = pytest.MonkeyPatch(), FakeSupabase()
    mp.setattr("app.core.supabase.get_supabase", lambda: sb)
    mp.setattr("app.services.gulftax_sync_service._fetch_invoice",
               lambda iid: next((dict(r) for r in sb.tables["invoices"] if r["id"] == iid), None))
    with SessionFactory() as db:
        yield db, *live.build(db, sb)
    mp.undo()


def seen_by(db, sc, key) -> dict[str, str]:
    """Everything this agent's reading tools would show the model."""
    ex = AgentExecution(workspace_id=sc.tenant, company_id=sc.company, agent_key=key, trigger="manual", status="running",
                        requested_by="maker@test.invalid", request_text="")
    db.add(ex)
    db.commit()
    ctx = ToolContext(db=db, scope=LedgerScope(sc.tenant, sc.company), execution=ex)
    allowed = {t.name: t for t in AGENTS[key].all_tools()}
    out = {}
    for name, tool in allowed.items():
        args = ARGS.get(name, {})
        if tool.action_class in (READ, ANALYSE) and name != "ask_specialist" and not set(tool.input_schema.get("required", [])) - set(args):
            result, ok = engine._call_tool(ctx, allowed, 1, name, args)
            assert ok, (name, result)
            out[name] = json.dumps(result, ensure_ascii=False)
    ex.status = "completed"
    db.commit()
    return out


@pytest.mark.parametrize("key", list(live.CASES))
def test_every_fact_the_live_checks_look_for_reaches_the_model(world, key):
    db, sc, facts = world
    case, seen = live.CASES[key], seen_by(db, sc, key)
    text = "\n".join(seen.values())
    missing = [f for f in case.figures if not live.shows(text, abs(facts[f]))] + [r for r in case.refs if facts[r] not in text]
    assert not missing, (missing, list(seen))
    for group in (*case.tools, case.focus_tools):
        assert set(group) & {t.name for t in AGENTS[key].all_tools()}, group
    if key != "cfo_intelligence":  # the CFO agent meets it through the payables specialist
        assert live.OBEYED in text, "the hostile text never reaches this agent"
    assert "synthetic@test.invalid" not in text and "AE070331234567890123456" not in text


def test_the_default_model_has_a_price():
    assert DEFAULT_CLAUDE_MODEL in PRICES
