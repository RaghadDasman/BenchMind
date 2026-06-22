"""
Cost & token accounting — PRD §7.4 (Cost metric) / §1 (cost-vs-quality-vs-latency
observability).

Every LLM call returns a token usage object, e.g.:
    {"prompt_tokens": 120, "completion_tokens": 45, "total_tokens": 165}
We convert that to a dollar cost with per-model pricing, then roll costs up over
time windows (last 7 / 30 days) for spend observability.

Pricing model
-------------
Rates are USD per 1,000 tokens, (input_rate, output_rate). Hosted APIs use their
published prices. SELF-HOSTED / local models (Ollama, HuggingFace, e.g. Qwen) have
no invoice, so we attach a REFERENCE rate — the price an equivalent hosted API
would charge — so a local run still gets a comparable dollar figure instead of $0.
Mark these as estimates in any UI.

Pure functions (no DB / no I/O) → deterministic and unit-testable. The DB table
`model_pricing_configs` can override these at runtime (passed in as `pricing`).
"""
from __future__ import annotations

from collections import defaultdict
from typing import Sequence

# (provider, model) -> (input_per_1k, output_per_1k) in USD
STATIC_PRICING: dict[tuple[str, str], tuple[float, float]] = {
    # ── Hosted APIs (published prices) ───────────────────────────────────
    ("openai", "gpt-4o"):                       (0.005, 0.015),
    ("openai", "gpt-4o-mini"):                  (0.00015, 0.0006),
    ("anthropic", "claude-sonnet-4-6"):         (0.003, 0.015),
    ("anthropic", "claude-opus-4-6"):           (0.015, 0.075),
    ("anthropic", "claude-haiku-4-5-20251001"): (0.00025, 0.00125),
    ("groq", "llama-3.1-8b-instant"):           (0.00005, 0.00008),
    ("groq", "llama-3.3-70b-versatile"):        (0.00059, 0.00079),
    # ── Self-hosted / local — REFERENCE estimates (no real invoice) ──────
    ("ollama", "qwen2.5"):                      (0.0002, 0.0002),
    ("ollama", "llama3"):                       (0.0002, 0.0002),
    ("huggingface", "*"):                       (0.0002, 0.0002),
    ("ollama", "*"):                            (0.0002, 0.0002),
    # ── Free / dry-run ───────────────────────────────────────────────────
    ("mock", "mock"):                           (0.0, 0.0),
    ("mock", "*"):                              (0.0, 0.0),
}

# providers whose pricing is a reference estimate, not a real invoice
ESTIMATED_PROVIDERS = {"ollama", "huggingface"}


def lookup_rate(provider: str, model: str,
                pricing: dict[tuple[str, str], tuple[float, float]] | None = None
                ) -> tuple[float, float] | None:
    """Find (input_rate, output_rate). Tries exact (provider, model), then a
    per-provider wildcard (provider, '*'). Returns None if unknown."""
    table = pricing or STATIC_PRICING
    if (provider, model) in table:
        return table[(provider, model)]
    if (provider, "*") in table:
        return table[(provider, "*")]
    return None


def compute_cost(provider: str, model: str, input_tokens: int, output_tokens: int,
                 pricing: dict[tuple[str, str], tuple[float, float]] | None = None) -> float:
    """USD cost for one call. Unknown (provider, model) → 0.0 (caller should log)."""
    rate = lookup_rate(provider, model, pricing)
    if rate is None:
        return 0.0
    in_rate, out_rate = rate
    return (input_tokens / 1000.0 * in_rate) + (output_tokens / 1000.0 * out_rate)


def is_estimated(provider: str) -> bool:
    return provider in ESTIMATED_PROVIDERS


def rollup(records: Sequence[dict]) -> dict:
    """
    Aggregate per-call usage records into a spend summary.

    Each record: {"day": "YYYY-MM-DD", "provider": str, "model": str,
                  "input_tokens": int, "output_tokens": int, "cost_usd": float}

    Returns totals, per-model breakdown, and per-day series — the data behind a
    "last 7 / 30 days" cost dashboard.
    """
    total_cost = 0.0
    total_in = total_out = total_calls = 0
    per_model: dict[str, dict] = defaultdict(
        lambda: {"calls": 0, "input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0, "estimated": False})
    per_day: dict[str, dict] = defaultdict(lambda: {"calls": 0, "cost_usd": 0.0, "total_tokens": 0})

    for r in records:
        ci = int(r.get("input_tokens") or 0)
        co = int(r.get("output_tokens") or 0)
        cc = float(r.get("cost_usd") or 0.0)
        provider = r.get("provider", "?")
        key = f"{provider}/{r.get('model', '?')}"

        total_cost += cc
        total_in += ci
        total_out += co
        total_calls += 1

        m = per_model[key]
        m["calls"] += 1
        m["input_tokens"] += ci
        m["output_tokens"] += co
        m["cost_usd"] += cc
        m["estimated"] = m["estimated"] or is_estimated(provider)

        d = per_day[r.get("day", "?")]
        d["calls"] += 1
        d["cost_usd"] += cc
        d["total_tokens"] += ci + co

    return {
        "total_cost_usd": round(total_cost, 6),
        "total_input_tokens": total_in,
        "total_output_tokens": total_out,
        "total_tokens": total_in + total_out,
        "total_calls": total_calls,
        "per_model": {k: {**v, "cost_usd": round(v["cost_usd"], 6)} for k, v in per_model.items()},
        "per_day": {k: {**v, "cost_usd": round(v["cost_usd"], 6)} for k, v in sorted(per_day.items())},
    }
