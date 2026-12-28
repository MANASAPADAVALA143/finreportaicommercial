"""Agent Management Centre API.

Same scoping as the other finance APIs: the caller's verified workspace plus a company they can access.
Read = view; write = run agents and triage findings; manage = configure, schedule and decide approvals.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, inspect
from sqlalchemy.orm import Session

from app.core.database import SessionLocal, get_db
from app.middleware.workspace import WorkspaceContext, validate_workspace
from app.models.agent_framework import AgentApproval, AgentConfig, AgentExecution, AgentExecutionTool, AgentFinding, AgentTrigger
from app.models.workspace_audit import WorkspaceAuditLog
from app.routers.internal_audit import Scope, _manage, _read, _row, _write
from app.core.tenant_scope import is_super_admin, platform_admin
from app.services.agent_framework import approvals, engine, kill_switch, pricing, providers, triggers
from app.services.agent_framework.actions import ACTIONS
from app.services.agent_framework.registry import AGENTS, instructions

session_factory = SessionLocal


def _installed(db: Session = Depends(get_db)) -> None:
    if not inspect(db.get_bind()).has_table(AgentConfig.__tablename__):
        raise HTTPException(503, "The agent tables are not installed yet (migration 039)")


router = APIRouter(prefix="/api/agent-center", tags=["agent-center"], dependencies=[Depends(_installed)])


def _get(db: Session, model: Any, obj_id: int, s: Scope) -> Any:
    row = db.query(model).filter(model.id == obj_id, *s.filter(model)).first()
    if row is None:
        raise HTTPException(404, "Not found")
    return row


def _agent(key: str):
    if key not in AGENTS:
        raise HTTPException(404, "Unknown agent")
    return AGENTS[key]


def _out(row: Any, drop: tuple[str, ...] = ()) -> dict[str, Any]:
    d = _row(row)
    for k, v in d.items():
        if k in ("amount", "cost_usd", "max_cost_usd", "daily_cost_limit_usd") and v is not None:
            d[k] = float(v)
    return {k: v for k, v in d.items() if k not in ("workspace_id", "requested_by_user_id", "created_by_user_id", *drop)}


def _config(row: AgentConfig | None) -> dict[str, Any]:
    if row is None:
        return {"assigned": False, "enabled": False, "model": None, "disabled_tools": [], "max_steps": 14, "max_cost_usd": 0.5,
                "daily_cost_limit_usd": 5.0, "daily_run_limit": 20, "updated_by": None, "updated_at": None}
    d = _out(row, ("id", "company_id", "agent_key"))
    return {**d, "assigned": True, "disabled_tools": d["disabled_tools"] or []}


# ── Overview and catalogue ───────────────────────────────────────────────────

@router.get("/overview")
def overview(s: Scope = Depends(_read), ctx: WorkspaceContext = Depends(validate_workspace), db: Session = Depends(get_db)):
    approvals.expire_old(db, s.workspace_id, s.company_id)
    count = lambda m, *f: db.query(func.count(m.id)).filter(*s.filter(m), *f).scalar()  # noqa: E731
    since = datetime.now(timezone.utc) - timedelta(days=30)
    recent = AgentExecution.created_at >= since
    return {
        "provider": providers.provider_status(),
        "kill_switch": {**kill_switch.status(db), "can_change": is_super_admin(ctx)},
        "agents_enabled": count(AgentConfig, AgentConfig.enabled.is_(True)), "agents_total": len(AGENTS),
        "running": count(AgentExecution, AgentExecution.status.in_(engine.ACTIVE)),
        "runs_30d": count(AgentExecution, recent), "failed_30d": count(AgentExecution, recent, AgentExecution.status == "failed"),
        "pending_approvals": count(AgentApproval, AgentApproval.status == "pending"),
        "open_findings": count(AgentFinding, AgentFinding.status == "open"),
        "high_findings": count(AgentFinding, AgentFinding.status == "open", AgentFinding.severity == "high"),
        "cost_30d_usd": float(db.query(func.coalesce(func.sum(AgentExecution.cost_usd), 0)).filter(*s.filter(AgentExecution), recent).scalar()),
        "events": triggers.EVENTS, "models": sorted(pricing.PRICES),
        "action_types": {k: {"label": a.label, "effect": a.effect} for k, a in ACTIONS.items()},
    }


class KillSwitchIn(BaseModel):
    halted: bool
    note: str | None = Field(default=None, max_length=500)


@router.put("/kill-switch")
def set_kill_switch(body: KillSwitchIn, ctx: WorkspaceContext = Depends(platform_admin), db: Session = Depends(get_db)):
    """Stops or restarts every agent in every workspace. Platform admins only."""
    email = getattr(ctx.user, "email", None)
    kill_switch.set_halted(db, body.halted, email)
    engine.audit(db, ctx.workspace_id, None, "agent.kill_switch.on" if body.halted else "agent.kill_switch.off", "agent", "*",
                 email, {"note": body.note})
    db.commit()
    return kill_switch.status(db)


@router.get("/agents")
def agents(s: Scope = Depends(_read), db: Session = Depends(get_db)):
    cfg = {c.agent_key: c for c in db.query(AgentConfig).filter(*s.filter(AgentConfig))}
    last: dict[str, AgentExecution] = {}
    ids = db.query(func.max(AgentExecution.id)).filter(*s.filter(AgentExecution)).group_by(AgentExecution.agent_key)
    for e in db.query(AgentExecution).filter(AgentExecution.id.in_(ids)):
        last[e.agent_key] = e
    out = []
    for a in AGENTS.values():
        text, version, sha = instructions(a.key)
        runs, cost = engine.usage_today(db, s.workspace_id, s.company_id, a.key)
        e = last.get(a.key)
        out.append({
            "key": a.key, "name": a.name, "area": a.area, "description": a.description, "default_request": a.default_request,
            "instructions": text, "instructions_version": version, "instructions_sha": sha,
            "tools": [{"name": t.name, "description": t.description, "action_class": t.action_class} for t in a.all_tools()],
            "config": _config(cfg.get(a.key)), "runs_today": runs, "cost_today_usd": float(cost),
            "last_run": e and {"id": e.id, "status": e.status, "created_at": e.created_at.isoformat()}})
    return out


class ConfigIn(BaseModel):
    enabled: bool
    model: str | None = Field(default=None, max_length=64)
    disabled_tools: list[str] = Field(default_factory=list, max_length=50)
    max_steps: int = Field(default=14, ge=3, le=30)
    max_cost_usd: float = Field(default=0.5, ge=0.01, le=10)
    daily_cost_limit_usd: float = Field(default=5, ge=0.01, le=100)
    daily_run_limit: int = Field(default=20, ge=1, le=200)


@router.put("/agents/{key}/config")
def set_config(key: str, body: ConfigIn, s: Scope = Depends(_manage), db: Session = Depends(get_db)):
    agent = _agent(key)
    if body.model and body.model not in pricing.PRICES:
        raise HTTPException(422, "Choose a model from the list")
    names = {t.name for t in agent.all_tools()} - {"submit_result"}
    if unknown := set(body.disabled_tools) - names:
        raise HTTPException(422, f"Not a tool this agent has: {', '.join(sorted(unknown))}")
    row = db.query(AgentConfig).filter(*s.filter(AgentConfig), AgentConfig.agent_key == key).first()
    before = _config(row)
    if row is None:
        row = AgentConfig(workspace_id=s.workspace_id, company_id=s.company_id, agent_key=key)
        db.add(row)
    for k, v in body.model_dump().items():
        setattr(row, k, v)
    row.updated_by, row.updated_at = s.user_email, datetime.now(timezone.utc)
    db.flush()
    changed = {k: [before[k], v] for k, v in body.model_dump().items() if before[k] != v}
    engine.audit(db, s.workspace_id, s.company_id, "agent.config.changed", "agent", key, s.user_email, {"changed": changed})
    db.commit()
    return _config(row)


# ── Runs ─────────────────────────────────────────────────────────────────────

class RunIn(BaseModel):
    request: str | None = Field(default=None, max_length=4000)
    idempotency_key: str | None = Field(default=None, max_length=100)


@router.post("/agents/{key}/run", status_code=202)
def run(key: str, body: RunIn, s: Scope = Depends(_write), db: Session = Depends(get_db)):
    _agent(key)
    engine.recover_stale(db)
    try:
        ex, created = engine.create_execution(
            db, workspace_id=s.workspace_id, company_id=s.company_id, agent_key=key, request=(body.request or "").strip() or None,
            idempotency_key=f"manual:{body.idempotency_key}" if body.idempotency_key else None,
            user_email=s.user_email, user_id=s.user_id)
    except engine.RunRefused as exc:
        raise HTTPException(409, str(exc), headers={"X-Agent-Refusal": exc.code}) from exc
    out = {"id": ex.id, "status": ex.status, "created": created}
    if created:
        engine.dispatch(out["id"], session_factory)
    return out


@router.get("/executions")
def executions(agent: str | None = None, status: str | None = None, limit: int = Query(50, ge=1, le=200),
               s: Scope = Depends(_read), db: Session = Depends(get_db)):
    q = db.query(AgentExecution).filter(*s.filter(AgentExecution))
    if agent:
        q = q.filter(AgentExecution.agent_key == agent)
    if status:
        q = q.filter(AgentExecution.status == status)
    return [_out(e, ("output_json", "verification_json")) for e in q.order_by(AgentExecution.id.desc()).limit(limit)]


@router.get("/executions/{eid}")
def execution(eid: int, s: Scope = Depends(_read), db: Session = Depends(get_db)):
    ex = _get(db, AgentExecution, eid, s)
    of = lambda m: db.query(m).filter(*s.filter(m), m.execution_id == eid).order_by(m.id)  # noqa: E731
    kids = db.query(AgentExecution).filter(*s.filter(AgentExecution), AgentExecution.parent_id == eid).order_by(AgentExecution.id)
    return {**_out(ex), "tool_calls": [_out(t) for t in of(AgentExecutionTool)], "findings": [_out(f) for f in of(AgentFinding)],
            "approvals": [_out(a, ("payload_sha",)) for a in of(AgentApproval)],
            "children": [{"id": c.id, "agent_key": c.agent_key, "status": c.status, "cost_usd": float(c.cost_usd)} for c in kids]}


@router.post("/executions/{eid}/cancel")
def cancel(eid: int, s: Scope = Depends(_write), db: Session = Depends(get_db)):
    ex = _get(db, AgentExecution, eid, s)
    if ex.status not in engine.ACTIVE:
        raise HTTPException(409, "This run has already finished")
    ex.cancel_requested = True
    engine.audit(db, s.workspace_id, s.company_id, "agent.run.cancel_requested", "agent_execution", eid, s.user_email, {})
    db.commit()
    return {"ok": True}


# ── Findings ─────────────────────────────────────────────────────────────────

@router.get("/findings")
def findings(status: str = "open", limit: int = Query(100, ge=1, le=300), s: Scope = Depends(_read), db: Session = Depends(get_db)):
    q = db.query(AgentFinding).filter(*s.filter(AgentFinding))
    if status != "all":
        q = q.filter(AgentFinding.status == status)
    rank = {"high": 0, "medium": 1, "low": 2}
    return sorted((_out(f) for f in q.order_by(AgentFinding.id.desc()).limit(limit)), key=lambda f: rank.get(f["severity"], 3))


class FindingIn(BaseModel):
    status: Literal["open", "accepted", "dismissed"]
    note: str | None = Field(default=None, max_length=1000)


@router.patch("/findings/{fid}")
def triage(fid: int, body: FindingIn, s: Scope = Depends(_write), db: Session = Depends(get_db)):
    f = _get(db, AgentFinding, fid, s)
    f.status, f.status_note, f.status_by = body.status, body.note, s.user_email
    engine.audit(db, s.workspace_id, s.company_id, f"agent.finding.{body.status}", "agent_finding", fid, s.user_email, {"note": body.note})
    db.commit()
    return _out(f)


# ── Approvals ────────────────────────────────────────────────────────────────

@router.get("/approvals")
def list_approvals(status: str = "pending", limit: int = Query(100, ge=1, le=300), s: Scope = Depends(_read), db: Session = Depends(get_db)):
    approvals.expire_old(db, s.workspace_id, s.company_id)
    q = db.query(AgentApproval).filter(*s.filter(AgentApproval))
    if status != "all":
        q = q.filter(AgentApproval.status == status)
    return [{**_out(a, ("payload_sha",)), "own_request": approvals.is_own_request(a, user_email=s.user_email, user_id=s.user_id)} for a in q.order_by(AgentApproval.id.desc()).limit(limit)]


class DecisionIn(BaseModel):
    decision: Literal["approve", "reject"]
    note: str | None = Field(default=None, max_length=1000)


@router.post("/approvals/{aid}/decision")
def decide(aid: int, body: DecisionIn, s: Scope = Depends(_manage), ctx: WorkspaceContext = Depends(validate_workspace),
           db: Session = Depends(get_db)):
    if not (s.user_id or s.user_email):
        raise HTTPException(403, "Sign in to decide approvals")
    row = _get(db, AgentApproval, aid, s)
    role = getattr(ctx.role, "value", ctx.role)
    try:
        out = approvals.decide(db, row, approve=body.decision == "approve", note=body.note, user_email=s.user_email, user_id=s.user_id,
                               role=str(role) if role else None)
    except approvals.DecisionError as exc:
        raise HTTPException(409, str(exc)) from exc
    engine.audit(db, s.workspace_id, s.company_id, f"agent.approval.{out['status']}", "agent_approval", aid, s.user_email,
                 {"action": row.action_type, "decision": body.decision, "note": body.note, "result": out.get("result")})
    db.commit()
    return out


# ── Schedules and events ─────────────────────────────────────────────────────

class TriggerIn(BaseModel):
    agent_key: str
    kind: Literal["schedule", "event"]
    event_type: str | None = None
    cadence: Literal["daily", "weekly", "monthly"] | None = None
    run_day: int | None = Field(default=None, ge=0, le=28)
    run_hour: int | None = Field(default=None, ge=0, le=23)
    timezone: str = "Asia/Dubai"
    request_text: str | None = Field(default=None, max_length=4000)
    enabled: bool = True

    @field_validator("timezone")
    @classmethod
    def _tz(cls, v: str) -> str:
        try:
            ZoneInfo(v)
        except Exception as exc:
            raise ValueError("Unknown time zone") from exc
        return v


def _apply(row: AgentTrigger, b: TriggerIn) -> None:
    agent = _agent(b.agent_key)
    if b.kind == "event":
        if b.event_type not in triggers.EVENTS:
            raise HTTPException(422, "Choose an event")
        b.cadence = b.run_day = b.run_hour = None
    else:
        b.event_type = None
        if b.cadence is None or b.run_hour is None:
            raise HTTPException(422, "Choose how often and at what hour")
        if b.cadence == "weekly" and (b.run_day is None or b.run_day > 6) or b.cadence == "monthly" and not b.run_day:
            raise HTTPException(422, "Choose a day")
        if b.cadence == "daily":
            b.run_day = None
    for k, v in b.model_dump().items():
        setattr(row, k, v)
    row.request_text = (b.request_text or "").strip() or agent.default_request
    row.next_run_at = triggers.next_run(b.cadence, b.run_hour, b.run_day, b.timezone, datetime.now(timezone.utc)) if b.kind == "schedule" else None


@router.get("/triggers")
def list_triggers(s: Scope = Depends(_read), db: Session = Depends(get_db)):
    return [_out(t) for t in db.query(AgentTrigger).filter(*s.filter(AgentTrigger)).order_by(AgentTrigger.id)]


@router.post("/triggers", status_code=201)
def add_trigger(body: TriggerIn, s: Scope = Depends(_manage), db: Session = Depends(get_db)):
    row = AgentTrigger(workspace_id=s.workspace_id, company_id=s.company_id, created_by=s.user_email, created_by_user_id=s.user_id)
    _apply(row, body)
    db.add(row)
    db.flush()
    engine.audit(db, s.workspace_id, s.company_id, "agent.trigger.created", "agent_trigger", row.id, s.user_email, body.model_dump())
    db.commit()
    return _out(row)


@router.put("/triggers/{tid}")
def edit_trigger(tid: int, body: TriggerIn, s: Scope = Depends(_manage), db: Session = Depends(get_db)):
    row = _get(db, AgentTrigger, tid, s)
    _apply(row, body)
    row.created_by, row.created_by_user_id = s.user_email, s.user_id  # whoever set the current wording is the requester
    engine.audit(db, s.workspace_id, s.company_id, "agent.trigger.changed", "agent_trigger", tid, s.user_email, body.model_dump())
    db.commit()
    return _out(row)


@router.delete("/triggers/{tid}", status_code=204)
def delete_trigger(tid: int, s: Scope = Depends(_manage), db: Session = Depends(get_db)):
    row = _get(db, AgentTrigger, tid, s)
    engine.audit(db, s.workspace_id, s.company_id, "agent.trigger.deleted", "agent_trigger", tid, s.user_email, {"agent": row.agent_key})
    db.delete(row)
    db.commit()


# ── Usage and audit ──────────────────────────────────────────────────────────

@router.get("/usage")
def usage(days: int = Query(30, ge=1, le=365), s: Scope = Depends(_read), db: Session = Depends(get_db)):
    since = datetime.now(timezone.utc) - timedelta(days=days)
    E = AgentExecution
    base = db.query(E).filter(*s.filter(E), E.created_at >= since)
    cols = (func.count(E.id), func.coalesce(func.sum(E.input_tokens + E.cache_read_tokens + E.cache_write_tokens), 0),
            func.coalesce(func.sum(E.output_tokens), 0), func.coalesce(func.sum(E.cost_usd), 0))
    pack = lambda r: {"runs": r[0], "input_tokens": int(r[1]), "output_tokens": int(r[2]), "cost_usd": float(r[3])}  # noqa: E731
    day = func.date(E.created_at)
    return {"days": days, "total": pack(base.with_entities(*cols).one()),
            "by_agent": [{"agent_key": r[4], **pack(r)} for r in base.with_entities(*cols, E.agent_key).group_by(E.agent_key)],
            "by_model": [{"model": r[4], **pack(r)} for r in base.with_entities(*cols, E.model).group_by(E.model)],
            "by_day": [{"day": str(r[4]), **pack(r)} for r in base.with_entities(*cols, day).group_by(day).order_by(day)],
            "has_estimates": base.filter(E.cost_estimated.is_(True)).first() is not None,
            "prices_note": "Anthropic list prices per token. Your invoice may differ."}


@router.get("/audit")
def audit_log(limit: int = Query(100, ge=1, le=300), s: Scope = Depends(_read), db: Session = Depends(get_db)):
    L = WorkspaceAuditLog
    return [_row(r) for r in db.query(L).filter(L.workspace_id == s.workspace_id, L.company_id == s.company_id, L.action.like("agent.%"))
            .order_by(L.created_at.desc()).limit(limit)]
