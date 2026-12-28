import os
import re
from pathlib import Path

from anthropic import Anthropic, AuthenticationError, RateLimitError

from app.core.claude_model import DEFAULT_CLAUDE_MODEL

# ── Read the API key directly from backend/.env — works regardless of cwd ─────
def _read_key_from_file() -> str:
    """Parse ANTHROPIC_API_KEY directly from backend/.env — no dotenv dependency."""
    candidates = [
        Path(__file__).resolve().parents[2] / ".env",   # backend/app/services/../../.env
        Path(__file__).resolve().parents[3] / "backend" / ".env",  # fallback
        Path(os.getcwd()) / ".env",
        Path(os.getcwd()).parent / ".env",
    ]
    for env_file in candidates:
        try:
            if env_file.exists():
                for line in env_file.read_text(encoding="utf-8").splitlines():
                    m = re.match(r"^\s*ANTHROPIC_API_KEY\s*=\s*(.+)$", line.strip())
                    if m:
                        return m.group(1).strip().strip('"').strip("'")
        except Exception:
            continue
    return ""

# Load once at import time — sets os.environ so all other code works too
_found_key = _read_key_from_file()
if _found_key:
    os.environ["ANTHROPIC_API_KEY"] = _found_key

# ── Lazy client — created on first call so load_dotenv() has already run ──────
_client: Anthropic | None = None


def _get_client() -> Anthropic:
    global _client
    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    # Re-create if key changed (e.g. hot-reload) or first call
    if _client is None or not key:
        _client = Anthropic(api_key=key)
    return _client


class LLMNotConfiguredError(Exception):
    """Raised when ANTHROPIC_API_KEY is missing — Nova and other AI routes cannot run."""


class LLMRateLimitError(Exception):
    """Anthropic TPM/RPM exceeded — caller should return 429 and suggest retry after delay."""


def _key() -> str:
    """Return the API key — checks env first, then reads directly from .env file."""
    k = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if not k:
        k = _read_key_from_file()
        if k:
            os.environ["ANTHROPIC_API_KEY"] = k  # cache for subsequent calls
    return k


def is_configured() -> bool:
    return bool(_key())


def _is_thinking_model(model: str) -> bool:
    return any(x in model for x in ("sonnet-4", "opus-4", "haiku-4"))


def safe_create(client: Anthropic, **kwargs) -> object:
    """Wrapper around messages.create() that strips temperature for thinking models."""
    model = kwargs.get("model", DEFAULT_CLAUDE_MODEL)
    if _is_thinking_model(model):
        kwargs.pop("temperature", None)
    return client.messages.create(**kwargs)


def provider_label() -> str:
    return "Anthropic Claude"


def invoke(
    prompt: str,
    max_tokens: int = 1000,
    temperature: float = 0.3,
    system: str | None = None,
    model_id: str | None = None,
) -> str:
    key = _key()
    if not key:
        raise LLMNotConfiguredError(
            "ANTHROPIC_API_KEY is not set. Add it to backend/.env and restart the API server."
        )
    _model = model_id or DEFAULT_CLAUDE_MODEL
    # Extended thinking models (claude-sonnet-4-x, claude-opus-4-x) do not accept temperature
    _thinking_model = any(x in _model for x in ("sonnet-4", "opus-4", "haiku-4"))
    kwargs = {
        "model": _model,
        "max_tokens": max_tokens,
        "messages": [{"role": "user", "content": prompt}],
    }
    if not _thinking_model:
        kwargs["temperature"] = temperature
    if system:
        kwargs["system"] = system

    try:
        response = Anthropic(api_key=key).messages.create(**kwargs)
    except RateLimitError as e:
        raise LLMRateLimitError(
            "AI provider rate limit reached (too many tokens or requests per minute). "
            "Wait about one minute, then try again."
        ) from e
    except AuthenticationError as e:
        raise LLMNotConfiguredError(
            f"ANTHROPIC_API_KEY is invalid or expired: {e}"
        ) from e
    return response.content[0].text


def chat(
    messages: list[dict[str, str]],
    *,
    system: str | None = None,
    max_tokens: int = 1000,
    model_id: str | None = None,
) -> str:
    """Multi-turn variant of invoke(): `messages` alternate user/assistant and end with a user turn."""
    key = _key()
    if not key:
        raise LLMNotConfiguredError(
            "ANTHROPIC_API_KEY is not set. Add it to backend/.env and restart the API server."
        )
    kwargs: dict = {"model": model_id or DEFAULT_CLAUDE_MODEL, "max_tokens": max_tokens, "messages": messages}
    if system:
        kwargs["system"] = system
    try:
        response = Anthropic(api_key=key).messages.create(**kwargs)
    except RateLimitError as e:
        raise LLMRateLimitError(
            "AI provider rate limit reached (too many tokens or requests per minute). "
            "Wait about one minute, then try again."
        ) from e
    except AuthenticationError as e:
        raise LLMNotConfiguredError(f"ANTHROPIC_API_KEY is invalid or expired: {e}") from e
    return "".join(block.text for block in response.content if getattr(block, "type", "") == "text")


def chat_with_tools(
    messages: list[dict],
    tools: list[dict],
    *,
    system: str | None = None,
    max_tokens: int = 2000,
    model_id: str | None = None,
    timeout: float | None = None,
    max_retries: int = 2,
    cache_prompt: bool = False,
) -> dict:
    """One model turn with tool definitions available.

    Returns plain data so callers need no SDK types:
    {"stop_reason": str, "content": [{"type": "text", "text": ...} |
     {"type": "tool_use", "id": ..., "name": ..., "input": {...}}], "model": str, "usage": {...}}
    The caller runs the tools and appends `tool_result` blocks for the next turn. Thinking blocks are
    returned unchanged and must be sent back with the rest of the content.
    `timeout` is per request (SDK default when None); `cache_prompt` caches the tools and system prompt.
    """
    key = _key()
    if not key:
        raise LLMNotConfiguredError(
            "ANTHROPIC_API_KEY is not set. Add it to backend/.env and restart the API server."
        )
    model = model_id or DEFAULT_CLAUDE_MODEL
    kwargs: dict = {"model": model, "max_tokens": max_tokens, "messages": messages, "tools": tools}
    if system:
        kwargs["system"] = (
            [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}] if cache_prompt else system
        )
    client_args: dict = {"api_key": key, "max_retries": max_retries}
    if timeout is not None:
        client_args["timeout"] = timeout
    try:
        response = Anthropic(**client_args).messages.create(**kwargs)
    except RateLimitError as e:
        raise LLMRateLimitError(
            "AI provider rate limit reached (too many tokens or requests per minute). "
            "Wait about one minute, then try again."
        ) from e
    except AuthenticationError as e:
        raise LLMNotConfiguredError(f"ANTHROPIC_API_KEY is invalid or expired: {e}") from e
    content: list[dict] = []
    for block in response.content:
        kind = getattr(block, "type", "")
        if kind == "text":
            content.append({"type": "text", "text": block.text})
        elif kind == "tool_use":
            content.append({"type": "tool_use", "id": block.id, "name": block.name, "input": dict(block.input or {})})
        elif kind in ("thinking", "redacted_thinking"):
            content.append(block.model_dump(mode="json", exclude_unset=True))
    used = getattr(response, "usage", None)

    def count(field: str) -> int:
        value = getattr(used, field, 0)
        return value if isinstance(value, int) else 0

    usage = {
        "input_tokens": count("input_tokens"), "output_tokens": count("output_tokens"),
        "cache_read_tokens": count("cache_read_input_tokens"), "cache_write_tokens": count("cache_creation_input_tokens"),
    }
    return {"stop_reason": response.stop_reason, "content": content, "model": model, "usage": usage}
