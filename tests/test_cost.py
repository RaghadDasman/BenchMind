"""Unit tests for cost & token accounting (pure, no DB)."""
import math

from app.services.cost import (
    compute_cost, lookup_rate, is_estimated, rollup, STATIC_PRICING,
)


# ── pricing lookup ───────────────────────────────────────────────────────────

def test_known_model_rate():
    assert lookup_rate("openai", "gpt-4o") == (0.005, 0.015)

def test_provider_wildcard_for_local():
    # exact (ollama, qwenX) unknown → falls back to (ollama, '*') reference rate
    assert lookup_rate("ollama", "qwen-custom-7b") == (0.0002, 0.0002)

def test_unknown_returns_none():
    assert lookup_rate("nopenai", "ghost") is None


# ── cost from tokens (the usage object) ──────────────────────────────────────

def test_compute_cost_openai():
    # 120 prompt + 45 completion on gpt-4o
    c = compute_cost("openai", "gpt-4o", 120, 45)
    assert math.isclose(c, 120/1000*0.005 + 45/1000*0.015, rel_tol=1e-9)

def test_local_model_not_zero():
    # the gap we fixed: local/self-hosted qwen now gets a reference cost, not $0
    c = compute_cost("ollama", "qwen2.5", 1000, 1000)
    assert c > 0

def test_unknown_model_is_zero():
    assert compute_cost("nopenai", "ghost", 1000, 1000) == 0.0

def test_db_pricing_override():
    override = {("openai", "gpt-4o"): (1.0, 2.0)}
    assert compute_cost("openai", "gpt-4o", 1000, 1000, pricing=override) == 3.0

def test_estimated_flag():
    assert is_estimated("ollama") is True
    assert is_estimated("openai") is False


# ── time-window rollup (7/30-day dashboard) ──────────────────────────────────

def test_rollup_totals_and_breakdowns():
    records = [
        {"day": "2026-06-10", "provider": "openai", "model": "gpt-4o",
         "input_tokens": 100, "output_tokens": 50, "cost_usd": 0.05},
        {"day": "2026-06-10", "provider": "openai", "model": "gpt-4o",
         "input_tokens": 200, "output_tokens": 60, "cost_usd": 0.10},
        {"day": "2026-06-11", "provider": "ollama", "model": "qwen2.5",
         "input_tokens": 1000, "output_tokens": 1000, "cost_usd": 0.40},
    ]
    out = rollup(records)
    assert out["total_calls"] == 3
    assert math.isclose(out["total_cost_usd"], 0.55, rel_tol=1e-9)
    assert out["total_tokens"] == 100+50+200+60+1000+1000
    assert out["per_model"]["openai/gpt-4o"]["calls"] == 2
    assert out["per_model"]["ollama/qwen2.5"]["estimated"] is True
    assert out["per_model"]["openai/gpt-4o"]["estimated"] is False
    # per-day series sorted
    assert list(out["per_day"]) == ["2026-06-10", "2026-06-11"]
    assert math.isclose(out["per_day"]["2026-06-10"]["cost_usd"], 0.15, rel_tol=1e-9)

def test_rollup_empty():
    out = rollup([])
    assert out["total_cost_usd"] == 0.0 and out["total_calls"] == 0
