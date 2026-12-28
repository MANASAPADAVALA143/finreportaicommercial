"""Agent execution engine: admission limits, the tool loop, evidence checks, cost and history."""
from __future__ import annotations

import json
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Callable

from anthropic import APIConnectionError, APIStatusError, APITimeoutError
from sqlalchemy import func, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.models.agent_framework import AgentConfig, AgentExecution, AgentExecutionTool, AgentFinding
from app.models.company_setup import UaeCompanyProfile
from app.services.agent_framework import kill_switch, pricing, privacy, providers
from app.services.agent_framework.core import (
    ANALYSE, DATA_NOTICE, READ, Tool, ToolContext, ToolInputError, collect_evidence, fit, number_supported,
    unsupported_figures, validate,
)
from app.services.agent_framework.registry import AGENTS, TOOLS, AgentSpec, instructions, system_prompt
from app.services.ai_cfo.ledger import LedgerScope
from app.services.audit_log_service import log_audit
from app.services.llm_service import LLMNotConfiguredError, LLMRateLimitError

logger = logging.getLogger(__name__)

MAX_TOKENS = 4000
THINKING_MAX_TOKENS = 8000
MAX_SECONDS = 420
MAX_TOOL_CALLS_PER_TURN = 8
MAX_DELEGATIONS = 4
STALE_AFTER = timedelta(minutes=30)
ACTIVE = ("queued", "running")
_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="agent-run")


def output_limit(model: str) -> int:
    """Models from Claude 5 think by default, and thinking counts towards the output limit."""
    return MAX_TOKENS if "-4-" in model or model == "mock" else THINKING_MAX_TOKENS


class RunRefused(ValueError):
    """The run was not started. `code` is stable for the API and tests."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class RunStopped(Exception):
    def __init__(self, code: str, message: str, status: str = "failed"):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


def _now() -> datetime:
    return datetime.now(timezone.utc)


def audit(db: Session, ws: str, company: str, action: str, entity: str, entity_id: Any, user: str | None, details: dict) -> None:
    """Audit entries are part of the same transaction as the change they describe."""
    log_audit(db, workspace_id=ws, company_id=company, action=action, entity_type=entity, entity_id=str(entity_id),
              user_email=user, details=details)


# ── Admission ────────────────────────────────────────────────────────────────

def recover_stale(db: Session) -> int:
    """Runs cut off by a restart are closed, never resumed: a second attempt must be a new, visible run."""
    res = db.execute(update(AgentExecution).where(
        AgentExecution.status.in_(ACTIVE), func.coalesce(AgentExecution.started_at, AgentExecution.created_at) < _now() - STALE_AFTER)
        .values(status="failed", error_code="interrupted", error="The run was interrupted and did not finish.", finished_at=_now())
        .execution_options(synchronize_session=False))
    db.commit()
    return res.rowcount


def usage_today(db: Session, ws: str, company: str, agent_key: str) -> tuple[int, Decimal]:
    start = _now().replace(hour=0, minute=0, second=0, microsecond=0)
    runs, cost = db.query(func.count(AgentExecution.id), func.coalesce(func.sum(AgentExecution.cost_usd), 0)).filter(
        AgentExecution.workspace_id == ws, AgentExecution.company_id == company, AgentExecution.agent_key == agent_key,
        AgentExecution.created_at >= start).one()
    return runs, Decimal(str(cost))


def create_execution(db: Session, *, workspace_id: str, company_id: str, agent_key: str, request: str | None = None,
                     trigger: str = "manual", trigger_id: int | None = None, parent_id: int | None = None,
                     idempotency_key: str | None = None, user_email: str | None = None,
                     user_id: str | None = None) -> tuple[AgentExecution, bool]:
    """(execution, created). A repeated idempotency key returns the first run instead of starting another."""
    agent = AGENTS.get(agent_key)
    if agent is None:
        raise RunRefused("unknown_agent", "Unknown agent")

    def existing() -> AgentExecution | None:
        if not idempotency_key:
            return None
        return db.query(AgentExecution).filter(
            AgentExecution.workspace_id == workspace_id, AgentExecution.company_id == company_id,
            AgentExecution.idempotency_key == idempotency_key).first()

    # Locking the configuration row makes the checks below and the insert one step per agent and company.
    cfg = db.query(AgentConfig).filter(
        AgentConfig.workspace_id == workspace_id, AgentConfig.company_id == company_id,
        AgentConfig.agent_key == agent_key).with_for_update().first()
    try:
        prior = existing()
        if prior:
            if prior.agent_key != agent_key:
                raise RunRefused("idempotency_conflict", "This request key was already used for another agent")
            return prior, False
        if kill_switch.halted(db):
            raise RunRefused("agents_halted", kill_switch.MESSAGE)
        if cfg is None or not cfg.enabled:
            raise RunRefused("agent_disabled", f"{agent.name} is not enabled for this company")
        if not providers.provider_status()["configured"]:
            raise RunRefused("ai_not_configured", "No AI provider is configured on the server")
        if db.query(AgentExecution.id).filter(
                AgentExecution.workspace_id == workspace_id, AgentExecution.company_id == company_id,
                AgentExecution.agent_key == agent_key, AgentExecution.status.in_(ACTIVE)).first():
            raise RunRefused("already_running", f"{agent.name} is already running for this company")
        runs, cost = usage_today(db, workspace_id, company_id, agent_key)
        if runs >= cfg.daily_run_limit:
            raise RunRefused("daily_run_limit", f"The daily limit of {cfg.daily_run_limit} runs is reached")
        if cost >= cfg.daily_cost_limit_usd:
            raise RunRefused("daily_cost_limit", f"The daily limit of ${cfg.daily_cost_limit_usd:.2f} is reached")
        ex = AgentExecution(
            workspace_id=workspace_id, company_id=company_id, agent_key=agent_key, parent_id=parent_id, trigger=trigger,
            trigger_id=trigger_id, idempotency_key=idempotency_key, request_text=(request or agent.default_request).strip()[:4000],
            requested_by=user_email, requested_by_user_id=user_id, created_at=_now())
        db.add(ex)
        db.flush()
        audit(db, workspace_id, company_id, "agent.run.requested", "agent_execution", ex.id, user_email,
              {"agent": agent_key, "trigger": trigger})
        db.commit()
        return ex, True
    except IntegrityError:
        db.rollback()
        prior = existing()
        if prior is None:
            raise
        return prior, False
    finally:
        db.rollback()  # releases the lock when nothing was created


def dispatch(execution_id: int, session_factory: Callable[[], Session] = SessionLocal) -> None:
    _pool.submit(run_execution, execution_id, session_factory)


# ── Tool calls ───────────────────────────────────────────────────────────────

def _call_tool(ctx: ToolContext, allowed: dict[str, Tool], step: int, name: str, args: Any) -> tuple[dict, bool]:
    started, refs, outcome = time.monotonic(), set(), "ok"
    tool = allowed.get(name)
    known = TOOLS.get(name)
    # Values used after a rollback, when ORM attributes would be reloaded.
    ids = dict(execution_id=ctx.execution.id, workspace_id=ctx.ws, company_id=ctx.company)
    if tool is None:
        outcome, result = "denied", {"error": f"{name} is not available to this agent"}
    else:
        reading = tool.action_class in (READ, ANALYSE)
        try:
            validate(tool.input_schema, args)
            if reading:
                ctx.db.commit()
                if ctx.db.get_bind().dialect.name == "postgresql":
                    ctx.db.execute(text("SET TRANSACTION READ ONLY"))
            data = privacy.minimise(fit(tool.handler(ctx, args)))
            numbers: set = set()
            for s in data.get("signals") or []:
                s["ref"] = s.get("ref") or name  # a total has no single record: it cites the tool that computed it
            collect_evidence(data, refs, numbers)
            refs.add(name)
            ctx.seen_refs |= refs
            ctx.seen_numbers |= numbers
            result = {"data": data, "notice": DATA_NOTICE}
        except ToolInputError as exc:
            outcome, result = "error", {"error": str(exc)}
        except Exception as exc:  # noqa: BLE001 - the model gets a neutral message; the log gets the type
            logger.exception("agent tool %s failed", name)
            outcome, result = "error", {"error": f"{name} could not read the data ({type(exc).__name__})."}
        if reading or outcome == "error":
            ctx.db.rollback()
    ctx.db.add(AgentExecutionTool(
        **ids, step=step, tool_name=str(name)[:64], action_class=known.action_class if known else "unknown",
        input_json=args if isinstance(args, dict) else {"value": str(args)[:500]}, output_summary=json.dumps(result)[:4000],
        refs=sorted(refs)[:100], outcome=outcome, duration_ms=int((time.monotonic() - started) * 1000)))
    ctx.db.commit()
    return result, outcome == "ok"


def check_result(final: dict, ctx: ToolContext) -> dict[str, Any]:
    """Which references and figures in the result do not come from this run's tool results."""
    request_numbers: set = set()
    collect_evidence(ctx.execution.request_text, set(), request_numbers)
    numbers = ctx.seen_numbers | request_numbers
    refs = {str(r) for r in ctx.seen_refs}
    numbers |= {Decimal(r) for r in refs if r.isascii() and r.isdigit()}  # account codes may be quoted in the text
    problems: dict[str, Any] = {"figures": unsupported_figures(
        "\n".join([final["summary"], *final["limitations"]]), numbers), "refs": [], "items": []}
    for kind in ("findings", "recommendations"):
        for i, item in enumerate(final[kind]):
            bad_refs = [r for r in item["refs"] if r not in refs]
            bad = unsupported_figures(f"{item['title']}\n{item['detail']}", numbers)
            if item.get("amount") is not None and not number_supported(item["amount"], numbers):
                bad.append(str(item["amount"]))
            no_evidence = kind == "findings" and not item["refs"]
            if bad_refs or bad or no_evidence:
                problems["items"].append({"kind": kind, "index": i, "figures": bad, "refs": bad_refs, "no_evidence": no_evidence})
                problems["figures"] += bad
                problems["refs"] += bad_refs
    problems["ok"] = not (problems["figures"] or problems["refs"] or problems["items"])
    return problems


# ── The run ──────────────────────────────────────────────────────────────────

def _claim(db: Session, execution_id: int) -> bool:
    res = db.execute(update(AgentExecution).where(AgentExecution.id == execution_id, AgentExecution.status == "queued")
                     .values(status="running", started_at=_now()).execution_options(synchronize_session=False))
    db.commit()
    return res.rowcount == 1


def _provider_turn(provider, **kw):
    try:
        return provider.turn(**kw)
    except LLMNotConfiguredError as exc:
        raise RunStopped("ai_not_configured", "The AI provider rejected the server's key, or none is set") from exc
    except LLMRateLimitError as exc:
        raise RunStopped("ai_rate_limited", "The AI provider is busy. Try again in a minute") from exc
    except APITimeoutError as exc:
        raise RunStopped("ai_timeout", "The AI provider did not answer in time") from exc
    except APIConnectionError as exc:
        raise RunStopped("ai_unavailable", "The AI provider could not be reached") from exc
    except APIStatusError as exc:
        raise RunStopped("ai_error", f"The AI provider returned an error (HTTP {exc.status_code})") from exc


def _delegate(ctx: ToolContext, remaining: Callable[[], Decimal], deadline: float) -> Callable[[str, str], dict]:
    count = 0

    def ask(agent_key: str, question: str) -> dict:
        nonlocal count
        if count >= MAX_DELEGATIONS:
            raise ToolInputError(f"At most {MAX_DELEGATIONS} specialist requests per run")
        count += 1
        ex = ctx.execution
        db = ctx.session_factory()
        try:
            try:
                child, created = create_execution(
                    db, workspace_id=ctx.ws, company_id=ctx.company, agent_key=agent_key, request=question, trigger="agent",
                    parent_id=ex.id, idempotency_key=f"agent:{ex.id}:{count}", user_email=ex.requested_by,
                    user_id=ex.requested_by_user_id)
            except RunRefused as exc:
                raise ToolInputError(str(exc)) from exc
            child_id = child.id
        finally:
            db.close()
        run_execution(child_id, ctx.session_factory, budget=remaining(), deadline=deadline)
        ctx.db.expire_all()
        done = ctx.db.get(AgentExecution, child_id)
        return {"execution_id": done.id, "agent": agent_key, "status": done.status, "error": done.error, "report": done.output_json,
                "evidence_verified": bool((done.verification_json or {}).get("ok")), "_cost": str(done.cost_usd)}

    return ask


def run_execution(execution_id: int, session_factory: Callable[[], Session] = SessionLocal, *,
                  budget: Decimal | None = None, deadline: float | None = None) -> None:
    db = session_factory()
    try:
        if not _claim(db, execution_id):
            return  # another worker has it, or it is finished
        ex = db.get(AgentExecution, execution_id)
        status, code, message = "completed", None, None
        try:
            _loop(db, ex, session_factory, budget, deadline or time.monotonic() + MAX_SECONDS)
        except RunStopped as exc:
            status, code, message = exc.status, exc.code, exc.message
        except Exception:  # noqa: BLE001 - recorded on the run; details stay in the server log
            logger.exception("agent execution %s failed", execution_id)
            status, code, message = "failed", "internal_error", "The run failed because of an internal error."
        db.rollback()
        ex = db.get(AgentExecution, execution_id, populate_existing=True)
        ex.status, ex.error_code, ex.error, ex.finished_at = status, code, message, _now()
        audit(db, ex.workspace_id, ex.company_id, f"agent.run.{status}", "agent_execution", ex.id, ex.requested_by,
              {"agent": ex.agent_key, "error_code": code, "cost_usd": str(ex.cost_usd), "tool_calls": ex.steps})
        db.commit()
    finally:
        db.close()


def _loop(db: Session, ex: AgentExecution, session_factory, budget: Decimal | None, deadline: float) -> None:
    agent: AgentSpec = AGENTS[ex.agent_key]
    cfg = db.query(AgentConfig).filter(
        AgentConfig.workspace_id == ex.workspace_id, AgentConfig.company_id == ex.company_id,
        AgentConfig.agent_key == ex.agent_key).first()
    if cfg is None or not cfg.enabled:
        raise RunStopped("agent_disabled", "The agent was disabled before the run started", "cancelled")
    provider = providers.get_provider()
    model = "mock" if provider.name == "mock" else cfg.model or provider.default_model()
    limit = min(Decimal(str(cfg.max_cost_usd)), budget if budget is not None else Decimal("Infinity"))
    blocked, max_steps = set(cfg.disabled_tools or []), cfg.max_steps
    allowed = {t.name: t for t in agent.all_tools() if t.name not in blocked}
    profile = db.get(UaeCompanyProfile, ex.company_id)
    _text, version, sha = instructions(agent.key)
    system = system_prompt(agent, company=profile.company_name if profile else "this company",
                           currency=(profile.base_currency if profile else None) or "AED", today=_now().date().isoformat())
    ex.model, ex.provider, ex.instructions_version, ex.instructions_sha = model, provider.name, version, sha
    db.commit()

    ctx = ToolContext(db=db, scope=LedgerScope(ex.workspace_id, ex.company_id), execution=ex, session_factory=session_factory,
                      fiscal_year_start=(profile.financial_year_start if profile else None) or 1)
    children = Decimal(0)
    ctx.delegate = _delegate(ctx, lambda: limit - Decimal(str(ex.cost_usd)) - children, deadline)
    specs = [t.spec() for t in allowed.values()]
    messages: list[dict] = [{"role": "user", "content": privacy.clean_text(ex.request_text)}]
    corrected = nudged = False

    while True:
        db.refresh(ex)
        if ex.cancel_requested:
            raise RunStopped("cancelled", "Stopped by a user", "cancelled")
        if kill_switch.halted(db):
            raise RunStopped("agents_halted", kill_switch.MESSAGE, "cancelled")
        left = deadline - time.monotonic()
        if left <= 5:
            raise RunStopped("time_limit", "The run reached its time limit before it finished")
        # Always leave one turn for the final answer; a run that ignores that is stopped.
        if ex.turns > max_steps + 1:
            raise RunStopped("step_limit", f"The run reached its limit of {max_steps} steps before it finished")
        if provider.name != "mock":
            size = len(system) + len(json.dumps(specs)) + len(json.dumps(messages))
            if Decimal(str(ex.cost_usd)) + children + pricing.worst_case_turn_usd(model, size, output_limit(model)) > limit:
                raise RunStopped("cost_limit", f"The next step could exceed the run's cost limit of ${limit:.2f}")

        turn = _provider_turn(provider, messages=messages, tools=specs, system=system, max_tokens=output_limit(model), model=model, timeout=left)
        ex.turns += 1
        cost, estimated = (Decimal(0), False) if provider.name == "mock" else pricing.cost_usd(model, turn.usage)
        for col, key in (("input_tokens", "input_tokens"), ("output_tokens", "output_tokens"),
                         ("cache_read_tokens", "cache_read_tokens"), ("cache_write_tokens", "cache_write_tokens")):
            setattr(ex, col, getattr(ex, col) + turn.usage.get(key, 0))
        ex.cost_usd, ex.cost_estimated = Decimal(str(ex.cost_usd)) + cost, ex.cost_estimated or estimated
        db.commit()

        if turn.stop_reason == "refusal":
            raise RunStopped("ai_refused", "The AI model declined this request")
        if turn.stop_reason == "max_tokens":
            raise RunStopped("output_limit", "The answer was too long to finish. Ask a narrower question")
        if turn.stop_reason not in ("tool_use", "end_turn"):
            raise RunStopped("ai_error", f"The AI model stopped unexpectedly ({turn.stop_reason})")
        messages.append({"role": "assistant", "content": turn.content})
        calls = [b for b in turn.content if b.get("type") == "tool_use"] if turn.stop_reason == "tool_use" else []
        if not calls:
            if nudged:
                raise RunStopped("no_result", "The agent did not submit a result")
            nudged = True
            messages.append({"role": "user", "content": "Call submit_result with your answer."})
            continue

        results = []
        for n, call in enumerate(calls):
            if kill_switch.halted(db):
                raise RunStopped("agents_halted", kill_switch.MESSAGE, "cancelled")
            if n >= MAX_TOOL_CALLS_PER_TURN:
                result, ok = {"error": f"At most {MAX_TOOL_CALLS_PER_TURN} tool calls at a time"}, False
            elif ex.turns > max_steps and call["name"] != "submit_result":
                result, ok = {"error": "Step limit reached. Call submit_result now with what you have."}, False
            else:
                step = ex.steps + 1
                result, ok = _call_tool(ctx, allowed, step, call["name"], call.get("input"))
                ex.steps = step
                if ok and call["name"] == "ask_specialist":
                    children += Decimal(result["data"].pop("_cost"))
                db.commit()
            results.append({"type": "tool_result", "tool_use_id": call["id"], "content": json.dumps(result), "is_error": not ok})

        if ctx.final is not None:
            check = check_result(ctx.final, ctx)
            if not check["ok"] and not corrected and ex.turns <= max_steps:
                corrected, ctx.final = True, None
                for r, call in zip(results, calls):
                    if call["name"] == "submit_result":
                        r["is_error"] = True
                        r["content"] = json.dumps({"error": "Not accepted. These figures or references were not returned by any tool in this run, or "
                                                            "a finding has no reference. Correct or remove them, then submit again.",
                                                   "figures": check["figures"][:30], "refs": check["refs"][:30], "items": check["items"][:20]})
            else:
                _save_result(db, ex, ctx, check)
                return
        messages.append({"role": "user", "content": results})


def _save_result(db: Session, ex: AgentExecution, ctx: ToolContext, check: dict) -> None:
    final, bad = ctx.final, {(p["kind"], p["index"]) for p in check["items"]}
    ex.output_json, ex.verification_json = final, check
    for kind, label in (("findings", "exception"), ("recommendations", "recommendation")):
        for i, item in enumerate(final[kind]):
            supported = item.get("amount") is not None and str(item["amount"]) not in check["figures"]
            db.add(AgentFinding(
                execution_id=ex.id, workspace_id=ex.workspace_id, company_id=ex.company_id, agent_key=ex.agent_key, kind=label,
                severity=item["severity"], title=item["title"], detail=item["detail"], amount=item["amount"] if supported else None,
                refs=item["refs"], verified=(kind, i) not in bad))
    db.commit()
