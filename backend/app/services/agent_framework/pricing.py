"""USD list prices per million tokens (platform.claude.com pricing page, checked 28 December 2026).

(input, output, 5-minute cache write, cache read). An unlisted model is charged at the highest listed
rate and the execution is marked as estimated, so a spending limit can never be missed by omission.
"""
from __future__ import annotations

from decimal import Decimal

_P = {
    "claude-fable-5-2": ("8", "40", "10", "0.20"),
    "claude-fable-5-1": ("10", "50", "12.50", "0.25"),
    "claude-fable-5": ("10", "50", "12.50", "1"),
    "claude-opus-5-6": ("4", "20", "5", "0.20"),
    "claude-opus-5-5": ("4", "20", "5", "0.20"),
    "claude-opus-5": ("5", "25", "6.25", "0.50"),
    "claude-opus-4-8": ("5", "25", "6.25", "0.50"),
    "claude-opus-4-7": ("5", "25", "6.25", "0.50"),
    "claude-opus-4-6": ("5", "25", "6.25", "0.50"),
    "claude-sonnet-5-6": ("2", "10", "2.50", "0.10"),
    "claude-sonnet-5-5": ("2", "10", "2.50", "0.10"),
    "claude-sonnet-5": ("2", "10", "2.50", "0.20"),
    "claude-sonnet-4-6": ("3", "15", "3.75", "0.30"),
    # Haiku 5.5 costs more above 100,000 prompt tokens; the higher tier is used so limits stay safe.
    "claude-haiku-5-5": ("0.50", "2.50", "0.625", "0.05"),
    "claude-haiku-4-5": ("1", "5", "1.25", "0.10"),
}
PRICES = {k: tuple(Decimal(x) for x in v) for k, v in _P.items()}
_HIGHEST = tuple(max(p[i] for p in PRICES.values()) for i in range(4))
_MILLION = Decimal(1_000_000)


def cost_usd(model: str, usage: dict[str, int]) -> tuple[Decimal, bool]:
    """(cost, estimated) for one model turn."""
    price = PRICES.get(model)
    p = price or _HIGHEST
    total = (
        p[0] * usage.get("input_tokens", 0) + p[1] * usage.get("output_tokens", 0)
        + p[2] * usage.get("cache_write_tokens", 0) + p[3] * usage.get("cache_read_tokens", 0)
    ) / _MILLION
    return total.quantize(Decimal("0.000001")), price is None


def worst_case_turn_usd(model: str, prompt_chars: int, max_tokens: int) -> Decimal:
    """Upper estimate for the next turn: ~3 characters per token, all cache writes, full output."""
    return cost_usd(model, {"cache_write_tokens": prompt_chars // 3 + 500, "output_tokens": max_tokens})[0]
