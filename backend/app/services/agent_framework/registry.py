"""Agent Registry: which agents exist, what each may use, and its version-controlled instructions.

Instructions are files in this package, so every change is reviewed in version control. The version and
a hash of the exact text are stored on each execution.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from app.services.agent_framework.actions import ACTION_TOOLS
from app.services.agent_framework.core import DELEGATE, FINISH, Tool, ToolContext, ToolInputError, obj
from app.services.agent_framework.finance_tools import FINANCE_TOOLS

_DIR = Path(__file__).parent / "instructions"
_TEXT = {"type": "string", "minLength": 1, "maxLength": 2000}
_REFS = {"type": "array", "maxItems": 20, "items": {"type": "string", "maxLength": 100}}
_ITEM = dict(title={"type": "string", "minLength": 1, "maxLength": 300}, detail=_TEXT,
             severity={"type": "string", "enum": ["high", "medium", "low"]}, amount={"type": "number"}, refs=_REFS)


def _submit(ctx: ToolContext, a: dict) -> dict:
    ctx.final = a
    return {"accepted": True}


def _ask(ctx: ToolContext, a: dict) -> dict:
    if ctx.delegate is None:
        raise ToolInputError("This run cannot start other agents")
    return ctx.delegate(a["agent"], a["question"])


SPECIALISTS = ("bank_reconciliation", "ap_intelligence", "ar_intelligence", "working_capital", "financial_reporting")

SUBMIT = Tool("submit_result", "Finish. Call once, when the evidence is sufficient.", FINISH, obj(
    ["summary", "findings", "recommendations", "confidence", "limitations"],
    summary={"type": "string", "minLength": 1, "maxLength": 6000, "description": "The answer, in plain text. Most important point first."},
    findings={"type": "array", "maxItems": 20, "items": obj(["title", "detail", "severity", "refs"], **_ITEM),
              "description": "Exceptions and risks the records show."},
    recommendations={"type": "array", "maxItems": 10, "items": obj(["title", "detail", "severity", "refs"], **_ITEM),
                     "description": "Actions for a person, highest priority first. severity is the priority."},
    confidence={"type": "string", "enum": ["high", "medium", "low"]},
    limitations={"type": "array", "maxItems": 10, "items": {"type": "string", "maxLength": 500}}), _submit)

ASK = Tool("ask_specialist", "Ask a specialist agent to investigate now and return its report.", DELEGATE, obj(
    ["agent", "question"], agent={"type": "string", "enum": list(SPECIALISTS)}, question=_TEXT), _ask)

TOOLS: dict[str, Tool] = {t.name: t for t in [*FINANCE_TOOLS, *ACTION_TOOLS, ASK, SUBMIT]}


@dataclass(frozen=True)
class AgentSpec:
    key: str
    name: str
    area: str
    description: str
    default_request: str
    tools: tuple[str, ...]

    def all_tools(self) -> list[Tool]:
        return [TOOLS[n] for n in (*self.tools, "calculate", "submit_result")]


_LEDGER = ("get_transactions", "get_account_movements")
AGENTS: dict[str, AgentSpec] = {a.key: a for a in [
    AgentSpec("bank_reconciliation", "Bank Reconciliation Agent", "Cash",
              "Investigates unmatched bank transactions, suggests matches with evidence and flags duplicates.",
              "Investigate the unmatched bank statement lines and suggest matches.",
              ("list_unmatched_bank_lines", "find_duplicate_bank_transactions", "find_match_candidates", "get_transactions", "propose_bank_match")),
    AgentSpec("ap_intelligence", "AP Intelligence Agent", "Accounts payable",
              "Finds invoice discrepancies and duplicate payment risk, reviews overdue payables and recommends payment priorities.",
              "Review supplier invoices for exceptions and overdue balances, and recommend what to pay first.",
              ("find_ap_exceptions", "get_payables", "get_payment_candidates", "reconcile_ap_control", *_LEDGER, "propose_payment_run")),
    AgentSpec("ar_intelligence", "AR Intelligence Agent", "Accounts receivable",
              "Reviews overdue customers and payment behaviour, sets collection priorities, drafts reminders and suggests receipt allocations.",
              "Review overdue customers, recommend who to chase first, and suggest allocations for unapplied receipts.",
              ("get_receivables_ageing", "get_collection_priorities", "list_unallocated_receipts", "get_customer_payment_behaviour",
               "reconcile_ar_control", "get_transactions", "draft_collection_email", "propose_receipt_allocation")),
    AgentSpec("working_capital", "Working Capital Agent", "Liquidity",
              "Reviews the cash forecast, identifies shortages, explains movements and tests cash actions.",
              "Review the 13-week cash forecast, identify any shortage and recommend cash actions.",
              ("get_liquidity_forecast", "compare_cash_scenarios", "get_working_capital_movement", "get_collection_priorities",
               "get_payables", "simulate_cash_action")),
    AgentSpec("financial_reporting", "Financial Reporting and Variance Agent", "Reporting",
              "Checks the statements, explains period movements, compares budget with actual and finds mapping gaps.",
              "Check the latest month's statements and explain the main movements and variances.",
              ("get_data_coverage", "check_statements", "get_financial_statements", "compare_statement_periods", "compare_budget_to_actual",
               "get_ifrs_prepared_statements", *_LEDGER, "group_transactions", "check_recurrence")),
    AgentSpec("cfo_intelligence", "CFO Intelligence Agent", "Executive",
              "Combines the specialists' results into risks, an executive summary and prioritised actions.",
              "Summarise the company's financial position, the main risks and the actions that matter most this week.",
              ("get_finance_snapshot", "get_specialist_reports", "get_data_coverage", "ask_specialist")),
]}


@lru_cache(maxsize=None)
def instructions(agent_key: str) -> tuple[str, str, str]:
    """(template, version, sha256)."""
    raw = (_DIR / f"{agent_key}.md").read_text(encoding="utf-8").replace("\r\n", "\n")
    m = re.match(r"---\nversion: ([\d.]+)\n---\n", raw)
    if m is None:
        raise ValueError(f"instructions/{agent_key}.md has no version")
    text = (_DIR / "_common.md").read_text(encoding="utf-8").replace("\r\n", "\n") + "\n" + raw[m.end():]
    return text, m.group(1), hashlib.sha256(text.encode()).hexdigest()


def system_prompt(agent: AgentSpec, *, company: str, currency: str, today: str) -> str:
    text = instructions(agent.key)[0]
    # Company names are free text: keep them on one line so they cannot add instructions of their own.
    company = " ".join(company.split())[:120]
    for k, v in {"{agent_name}": agent.name, "{company}": company, "{currency}": currency, "{today}": today}.items():
        text = text.replace(k, v)
    return text
