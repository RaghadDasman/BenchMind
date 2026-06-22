"""Unit tests for the best-config recommendation service (PRD §2 + §13)."""
from app.services.recommendation import recommend, _inverted_ratio, _normalise_weights


def _run(rid, name, metrics, cost, latency, err=0.0):
    return {
        "run_id": rid, "model_name": name, "provider": "groq",
        "metrics": metrics, "total_cost_usd": cost,
        "mean_latency_ms": latency, "error_rate": err,
    }


# ── normalisation helpers ─────────────────────────────────────────────────────

def test_inverted_ratio_smallest_wins():
    # cheapest (1.0) → 1.0; 3x cost → 0.333; 5x cost → 0.2 (proportional)
    assert _inverted_ratio([1.0, 3.0, 5.0]) == [1.0, 0.3333, 0.2]

def test_inverted_ratio_all_equal_no_penalty():
    assert _inverted_ratio([2.0, 2.0]) == [1.0, 1.0]

def test_inverted_ratio_missing_excluded():
    assert _inverted_ratio([1.0, None, 2.0]) == [1.0, None, 0.5]

def test_inverted_ratio_near_tie_stays_proportional():
    # the old min-max bug: a $0.01 gap must NOT become a full 0->1 swing
    scores = _inverted_ratio([0.10, 0.09])
    assert scores[0] > 0.85 and scores[1] == 1.0

def test_weights_renormalise_to_one():
    w = _normalise_weights({"quality": 3, "cost": 1, "latency": 1})
    assert abs(sum(w.values()) - 1.0) < 1e-6
    assert w["quality"] > w["cost"]

def test_zero_weights_fall_back_to_default():
    assert _normalise_weights({"quality": 0, "cost": 0, "latency": 0})["quality"] == 0.6


# ── core ranking ──────────────────────────────────────────────────────────────

def test_quality_first_picks_best_quality_when_costs_close():
    rows = [
        _run("a", "gpt-4",  {"faithfulness": 0.92, "coherence": 0.90}, cost=0.10, latency=1000),
        _run("b", "llama",  {"faithfulness": 0.80, "coherence": 0.78}, cost=0.09, latency=900),
    ]
    out = recommend(rows)  # default quality-first
    assert out["recommended"]["model_name"] == "gpt-4"

def test_cost_weighting_flips_winner():
    # A is slightly better quality but 100x more expensive; weight cost heavily.
    rows = [
        _run("a", "gpt-4", {"faithfulness": 0.92}, cost=10.0, latency=1000),
        _run("b", "llama", {"faithfulness": 0.85}, cost=0.10, latency=1000),
    ]
    out = recommend(rows, {"quality": 0.1, "cost": 0.9, "latency": 0.0})
    assert out["recommended"]["model_name"] == "llama"

def test_dimension_winners_identified():
    rows = [
        _run("a", "gpt-4",  {"faithfulness": 0.95}, cost=5.0, latency=3000),
        _run("b", "llama",  {"faithfulness": 0.70}, cost=0.5, latency=500),
    ]
    out = recommend(rows)
    dw = out["dimension_winners"]
    assert dw["best_quality"]["model_name"] == "gpt-4"
    assert dw["cheapest"]["model_name"]     == "llama"
    assert dw["fastest"]["model_name"]      == "llama"

def test_rationale_flags_tradeoff_when_winner_isnt_top_quality():
    rows = [
        _run("a", "gpt-4", {"faithfulness": 0.92}, cost=10.0, latency=1000),
        _run("b", "llama", {"faithfulness": 0.85}, cost=0.10, latency=800),
    ]
    out = recommend(rows, {"quality": 0.2, "cost": 0.8, "latency": 0.0})
    assert out["recommended"]["model_name"] == "llama"
    assert "NOT the highest-quality" in out["rationale"]

def test_no_metrics_yields_no_recommendation():
    rows = [_run("a", "gpt-4", {}, cost=1.0, latency=1000)]
    out = recommend(rows)
    assert out["recommended"] is None
    assert "no scored quality" in out["rationale"].lower()

def test_empty_rows_safe():
    out = recommend([])
    assert out["recommended"] is None and out["ranking"] == []

def test_ranking_is_sorted_desc():
    rows = [
        _run("a", "m1", {"faithfulness": 0.5}, cost=1.0, latency=1000),
        _run("b", "m2", {"faithfulness": 0.9}, cost=1.0, latency=1000),
        _run("c", "m3", {"faithfulness": 0.7}, cost=1.0, latency=1000),
    ]
    out = recommend(rows)
    scores = [r["overall_score"] for r in out["ranking"]]
    assert scores == sorted(scores, reverse=True)
    assert out["ranking"][0]["model_name"] == "m2"
