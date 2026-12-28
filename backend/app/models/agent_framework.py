"""Agent framework: configuration, executions, tool calls, findings, approvals and triggers.

Every row is scoped to a workspace and company. Nothing here is a financial record: agents read the
general ledger, and only an approved AgentApproval calls an existing business service.
"""
from sqlalchemy import (
    Boolean, Column, DateTime, ForeignKey, Index, Integer, JSON, Numeric, String, Text, UniqueConstraint,
)
from sqlalchemy.sql import func

from app.core.database import Base



class AgentConfig(Base):
    """An agent assigned to a company. No row (or enabled = false) means the agent cannot run there."""

    __tablename__ = "agent_configs"
    __table_args__ = (UniqueConstraint("workspace_id", "company_id", "agent_key", name="uq_agent_config"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    workspace_id = Column(String(50), nullable=False)
    company_id = Column(String(50), nullable=False)
    agent_key = Column(String(40), nullable=False)
    enabled = Column(Boolean, nullable=False, default=False)
    model = Column(String(64), nullable=True)
    disabled_tools = Column(JSON, nullable=True)
    max_steps = Column(Integer, nullable=False, default=14)
    max_cost_usd = Column(Numeric(10, 4), nullable=False, default=0.5)
    daily_cost_limit_usd = Column(Numeric(10, 4), nullable=False, default=5)
    daily_run_limit = Column(Integer, nullable=False, default=20)
    updated_by = Column(String(255), nullable=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class AgentExecution(Base):
    __tablename__ = "agent_executions"
    __table_args__ = (
        UniqueConstraint("workspace_id", "company_id", "idempotency_key", name="uq_agent_execution_idem"),
        Index("ix_agent_exec_scope", "workspace_id", "company_id", "agent_key", "created_at"),
        Index("ix_agent_exec_status", "status"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    workspace_id = Column(String(50), nullable=False)
    company_id = Column(String(50), nullable=False)
    agent_key = Column(String(40), nullable=False)
    parent_id = Column(Integer, ForeignKey("agent_executions.id", ondelete="SET NULL"), nullable=True, index=True)
    trigger = Column(String(16), nullable=False, default="manual")  # manual | schedule | event | agent
    trigger_id = Column(Integer, nullable=True)
    idempotency_key = Column(String(200), nullable=True)
    request_text = Column(Text, nullable=False)
    status = Column(String(16), nullable=False, default="queued")  # queued | running | completed | failed | cancelled
    cancel_requested = Column(Boolean, nullable=False, default=False)
    attempt = Column(Integer, nullable=False, default=1)
    output_json = Column(JSON, nullable=True)
    verification_json = Column(JSON, nullable=True)
    error_code = Column(String(40), nullable=True)
    error = Column(Text, nullable=True)
    instructions_version = Column(String(20), nullable=True)
    instructions_sha = Column(String(64), nullable=True)
    model = Column(String(64), nullable=True)
    provider = Column(String(16), nullable=True)  # anthropic | mock
    steps = Column(Integer, nullable=False, default=0)
    turns = Column(Integer, nullable=False, default=0)
    input_tokens = Column(Integer, nullable=False, default=0)
    output_tokens = Column(Integer, nullable=False, default=0)
    cache_read_tokens = Column(Integer, nullable=False, default=0)
    cache_write_tokens = Column(Integer, nullable=False, default=0)
    cost_usd = Column(Numeric(12, 6), nullable=False, default=0)
    cost_estimated = Column(Boolean, nullable=False, default=False)  # model missing from the price table
    requested_by = Column(String(255), nullable=True)
    requested_by_user_id = Column(String(50), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    started_at = Column(DateTime(timezone=True), nullable=True)
    finished_at = Column(DateTime(timezone=True), nullable=True)


class AgentExecutionTool(Base):
    """Every tool call an agent attempted, including refused ones."""

    __tablename__ = "agent_execution_tools"

    id = Column(Integer, primary_key=True, autoincrement=True)
    execution_id = Column(Integer, ForeignKey("agent_executions.id", ondelete="CASCADE"), nullable=False, index=True)
    workspace_id = Column(String(50), nullable=False)
    company_id = Column(String(50), nullable=False)
    step = Column(Integer, nullable=False)
    tool_name = Column(String(64), nullable=False)
    action_class = Column(String(16), nullable=False)
    input_json = Column(JSON, nullable=True)
    output_summary = Column(Text, nullable=True)
    refs = Column(JSON, nullable=True)
    outcome = Column(String(16), nullable=False, default="ok")  # ok | error | denied
    duration_ms = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class AgentFinding(Base):
    """An exception or recommendation an agent reported, for a person to accept or dismiss."""

    __tablename__ = "agent_findings"
    __table_args__ = (Index("ix_agent_finding_scope", "workspace_id", "company_id", "status"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    execution_id = Column(Integer, ForeignKey("agent_executions.id", ondelete="CASCADE"), nullable=False, index=True)
    workspace_id = Column(String(50), nullable=False)
    company_id = Column(String(50), nullable=False)
    agent_key = Column(String(40), nullable=False)
    kind = Column(String(16), nullable=False)  # exception | recommendation
    severity = Column(String(16), nullable=False)
    title = Column(String(300), nullable=False)
    detail = Column(Text, nullable=False)
    amount = Column(Numeric(18, 2), nullable=True)
    refs = Column(JSON, nullable=True)
    verified = Column(Boolean, nullable=False, default=True)
    status = Column(String(16), nullable=False, default="open")  # open | accepted | dismissed
    status_note = Column(Text, nullable=True)
    status_by = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class AgentApproval(Base):
    """An action an agent prepared. Only a person's approval lets the named business service run."""

    __tablename__ = "agent_approvals"
    __table_args__ = (Index("ix_agent_approval_scope", "workspace_id", "company_id", "status"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    execution_id = Column(Integer, ForeignKey("agent_executions.id", ondelete="SET NULL"), nullable=True, index=True)
    workspace_id = Column(String(50), nullable=False)
    company_id = Column(String(50), nullable=False)
    agent_key = Column(String(40), nullable=False)
    action_type = Column(String(40), nullable=False)
    title = Column(String(300), nullable=False)
    rationale = Column(Text, nullable=False)
    amount = Column(Numeric(18, 2), nullable=True)
    payload_json = Column(JSON, nullable=False)
    payload_sha = Column(String(64), nullable=False, index=True)
    # pending | approved | rejected | executing | executed | failed | expired
    status = Column(String(16), nullable=False, default="pending")
    requested_by = Column(String(255), nullable=True)
    requested_by_user_id = Column(String(50), nullable=True)
    decided_by = Column(String(255), nullable=True)
    decision_note = Column(Text, nullable=True)
    result_json = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    expires_at = Column(DateTime(timezone=True), nullable=False)
    decided_at = Column(DateTime(timezone=True), nullable=True)


class AgentTrigger(Base):
    """Runs an agent on a schedule or when a named business event happens."""

    __tablename__ = "agent_triggers"
    __table_args__ = (Index("ix_agent_trigger_due", "enabled", "kind", "next_run_at"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    workspace_id = Column(String(50), nullable=False, index=True)
    company_id = Column(String(50), nullable=False)
    agent_key = Column(String(40), nullable=False)
    kind = Column(String(16), nullable=False)  # schedule | event
    event_type = Column(String(40), nullable=True)
    cadence = Column(String(16), nullable=True)  # daily | weekly | monthly
    run_day = Column(Integer, nullable=True)  # weekday 0-6 (weekly) or day of month 1-28 (monthly)
    run_hour = Column(Integer, nullable=True)
    timezone = Column(String(64), nullable=False, default="Asia/Dubai")
    request_text = Column(Text, nullable=False)
    enabled = Column(Boolean, nullable=False, default=True)
    next_run_at = Column(DateTime(timezone=True), nullable=True)
    last_run_at = Column(DateTime(timezone=True), nullable=True)
    last_error = Column(Text, nullable=True)
    created_by = Column(String(255), nullable=True)
    created_by_user_id = Column(String(50), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


FRAMEWORK_MODELS = (AgentConfig, AgentExecution, AgentExecutionTool, AgentFinding, AgentApproval, AgentTrigger)
