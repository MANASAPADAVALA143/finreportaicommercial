"""Phase 5 -- Financial Reporting Agent link.

The Financial Reporting Agent already existed, fully built, but all of its
tools (get_financial_statements, check_statements, ...) read live figures
computed straight from posted GL entries -- a separate pipeline from the
trial-balance -> GL-mapping -> adjustment-journal -> GeneratedStatement
pipeline this project's Phase 1-5 work has built, with its own review/
approval workflow. There was no reliable join key between the two: the
agent framework scopes by (workspace_id, company_id), while TrialBalance
only had tenant_id + a free-text company_name.

This adds an optional TrialBalance.company_id column (same String(36)
convention as every other company-scoped table) and a new
get_ifrs_prepared_statements tool that looks a trial balance up by it --
never by matching company_name strings, which could silently join the
wrong company's data.
"""
from __future__ import annotations

from datetime import date

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import Base
from app.models.agent_framework import AgentExecution
from app.models.ifrs_statement import GeneratedStatement, IFRSStatementKind, TrialBalance
from app.services.agent_framework.core import ToolContext
from app.services.agent_framework.registry import AGENTS, TOOLS
from app.services.ai_cfo.ledger import LedgerScope
from app.services.statement_generator import ensure_company_id_column

TENANT = "tenant-fra-link"


def _session() -> Session:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine, tables=[TrialBalance.__table__, GeneratedStatement.__table__])
    return sessionmaker(bind=engine)()


def _ctx(db: Session, company_id: str | None) -> ToolContext:
    ex = AgentExecution(id=0, agent_key="financial_reporting", workspace_id=TENANT, company_id=company_id or "", request_text="x")
    return ToolContext(db=db, scope=LedgerScope(TENANT, company_id or ""), execution=ex)


def _run(db: Session, company_id: str | None, args: dict | None = None) -> dict:
    ctx = _ctx(db, company_id)
    return TOOLS["get_ifrs_prepared_statements"].handler(ctx, args or {})


def test_tool_is_registered_on_the_financial_reporting_agent():
    assert "get_ifrs_prepared_statements" in AGENTS["financial_reporting"].tools
    assert "get_ifrs_prepared_statements" in TOOLS


def test_no_data_reported_plainly_when_no_trial_balance_is_linked():
    db = _session()
    ensure_company_id_column(db)
    result = _run(db, "co-42")
    assert result["has_data"] is False
    assert "no trial balance" in result["note"].lower() and "company_id" in result["note"]


def test_a_trial_balance_with_a_different_company_id_is_never_matched():
    """The whole point of this column: never fall back to matching by
    company name, which could silently mix another company's figures in."""
    db = _session()
    ensure_company_id_column(db)
    db.add(TrialBalance(
        tenant_id=TENANT, company_name="Acme LLC", company_id="co-OTHER",
        period_end=date(2025, 12, 31), currency="AED", file_name="tb.xlsx",
    ))
    db.commit()
    result = _run(db, "co-42")
    assert result["has_data"] is False


def test_finds_the_linked_trial_balance_and_its_statement_approval_state():
    db = _session()
    ensure_company_id_column(db)
    tb = TrialBalance(
        tenant_id=TENANT, company_name="Acme LLC", company_id="co-42",
        period_end=date(2025, 12, 31), currency="AED", file_name="tb.xlsx",
    )
    db.add(tb)
    db.flush()
    db.add(GeneratedStatement(
        tenant_id=TENANT, trial_balance_id=tb.id, statement_type=IFRSStatementKind.financial_position,
        currency="AED", status="approved", is_locked=True, approved_by="jane@example.com",
    ))
    db.add(GeneratedStatement(
        tenant_id=TENANT, trial_balance_id=tb.id, statement_type=IFRSStatementKind.profit_loss,
        currency="AED", status="draft",
    ))
    db.commit()

    result = _run(db, "co-42")
    assert result["has_data"] is True
    assert result["trial_balance_id"] == tb.id
    assert result["fully_approved"] is False
    assert result["statements"]["financial_position"]["status"] == "approved"
    assert result["statements"]["profit_loss"]["status"] == "draft"
    assert any("not yet approved" in s["title"] for s in result["signals"])


def test_fully_approved_when_every_statement_is_approved():
    db = _session()
    ensure_company_id_column(db)
    tb = TrialBalance(
        tenant_id=TENANT, company_name="Acme LLC", company_id="co-99",
        period_end=date(2025, 6, 30), currency="AED", file_name="tb.xlsx",
    )
    db.add(tb)
    db.flush()
    db.add(GeneratedStatement(
        tenant_id=TENANT, trial_balance_id=tb.id, statement_type=IFRSStatementKind.financial_position,
        currency="AED", status="approved", is_locked=True, approved_by="jane@example.com",
    ))
    db.commit()

    result = _run(db, "co-99")
    assert result["fully_approved"] is True
    assert result["signals"] == []
