"""Model providers. The engine only knows `turn()`, so another provider can be added here.

MockProvider exists to exercise the framework without an AI provider. It never calls a model, labels
every output as mocked, must be switched on explicitly and is refused in production.
"""
from __future__ import annotations

import json
import os
import uuid
from dataclasses import dataclass, field
from typing import Any, Protocol

from app.core.claude_model import DEFAULT_CLAUDE_MODEL
from app.services import llm_service

REQUEST_TIMEOUT_SECONDS = 90.0
MAX_RETRIES = 2
MOCK_LABEL = "[MOCKED RESPONSE - no AI model was called]"


@dataclass
class ModelTurn:
    stop_reason: str
    content: list[dict[str, Any]]
    model: str
    usage: dict[str, int] = field(default_factory=dict)


class ModelProvider(Protocol):
    name: str

    def default_model(self) -> str: ...

    def turn(self, *, messages: list[dict], tools: list[dict], system: str, max_tokens: int, model: str,
             timeout: float) -> ModelTurn: ...


class AnthropicProvider:
    name = "anthropic"

    def default_model(self) -> str:
        return DEFAULT_CLAUDE_MODEL

    def turn(self, *, messages, tools, system, max_tokens, model, timeout) -> ModelTurn:
        r = llm_service.chat_with_tools(
            messages, tools, system=system, max_tokens=max_tokens, model_id=model,
            timeout=min(timeout, REQUEST_TIMEOUT_SECONDS), max_retries=MAX_RETRIES, cache_prompt=True,
        )
        return ModelTurn(r["stop_reason"], r["content"], r["model"], r.get("usage") or {})


class MockProvider:
    """Calls each tool that needs no input, takes up to two actions those tools suggested, then reports
    the tools' own deterministic signals. Figures therefore still come from the ledger."""

    name = "mock"

    def default_model(self) -> str:
        return "mock"

    def turn(self, *, messages, tools, system, max_tokens, model, timeout) -> ModelTurn:
        called, signals, actions = [], [], []
        for m in messages:
            for b in m["content"] if isinstance(m["content"], list) else []:
                if b.get("type") == "tool_use":
                    called.append((b["name"], json.dumps(b["input"], sort_keys=True)))
                elif b.get("type") == "tool_result" and not b.get("is_error"):
                    try:
                        data = json.loads(b["content"]).get("data") or {}
                    except (ValueError, AttributeError):
                        continue
                    signals += data.get("signals") or []
                    actions += data.get("suggested_actions") or []
        names = {t["name"] for t in tools}
        done = {n for n, _ in called}
        plain = [t["name"] for t in tools if not t["input_schema"].get("required") and t["name"] not in done]
        if plain:
            return self._calls([(n, {}) for n in plain[:4]])
        todo = [(a["tool"], a["input"]) for a in actions
                if a["tool"] in names and (a["tool"], json.dumps(a["input"], sort_keys=True)) not in called]
        if todo and sum(1 for n, _ in called if n.startswith(("propose_", "draft_"))) < 2:
            return self._calls(todo[:1])
        findings = [{"title": s["title"], "severity": s.get("severity", "medium"), "detail": f"{MOCK_LABEL} {s['title']}",
                     **({"amount": s["amount"]} if s.get("amount") is not None else {}),
                     "refs": [s["ref"]] if s.get("ref") else []} for s in signals[:10]]
        return self._calls([("submit_result", {
            "summary": f"{MOCK_LABEL} {len(done)} tools read the company's records and raised {len(signals)} signals. "
                       "The figures below come from those tools; no analysis was written by a model.",
            "findings": findings, "recommendations": [], "confidence": "low",
            "limitations": ["Mocked provider: this run tests the framework, not AI quality."]})])

    @staticmethod
    def _calls(calls) -> ModelTurn:
        return ModelTurn("tool_use", [{"type": "tool_use", "id": f"mock_{uuid.uuid4().hex[:12]}", "name": n, "input": i}
                                      for n, i in calls], "mock")


def is_production() -> bool:
    return os.getenv("ENVIRONMENT", "").strip().lower() in ("production", "prod") or bool(os.getenv("RENDER"))


def get_provider() -> ModelProvider:
    if os.getenv("AGENT_PROVIDER", "").strip().lower() == "mock" and not is_production():
        return MockProvider()
    return AnthropicProvider()


def provider_status() -> dict[str, Any]:
    p = get_provider()
    return {"provider": p.name, "configured": p.name == "mock" or llm_service.is_configured(),
            "mocked": p.name == "mock", "default_model": p.default_model()}
