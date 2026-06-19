"""Unit tests for the prompt-optimization ranking logic (pure, no API/DB)."""
from app.services.optimization import rank_candidates


def _cand(label, score, cost=None, latency=None, metric="faithfulness"):
    return {"label": label, "metrics": {metric: score}, "cost_usd": cost, "latency_ms": latency}


def test_ranks_higher_first_by_default():
    out = rank_candidates([_cand("a", 0.7), _cand("b", 0.9), _cand("c", 0.5)], "faithfulness")
    assert [c["label"] for c in out["ranked"]] == ["b", "a", "c"]
    assert out["best"]["label"] == "b"


def test_lower_is_better_direction():
    # e.g. hallucination/toxicity: lower is better
    out = rank_candidates(
        [_cand("a", 0.3, metric="toxicity"), _cand("b", 0.1, metric="toxicity")],
        "toxicity", higher_is_better=False)
    assert out["best"]["label"] == "b"


def test_tie_broken_by_cost_then_latency():
    a = _cand("a", 0.9, cost=0.05, latency=900)
    b = _cand("b", 0.9, cost=0.01, latency=500)   # same score, cheaper -> wins
    c = _cand("c", 0.9, cost=0.01, latency=300)   # same score+cost, faster -> beats b
    out = rank_candidates([a, b, c], "faithfulness")
    assert [x["label"] for x in out["ranked"]] == ["c", "b", "a"]


def test_missing_primary_metric_is_skipped():
    good = _cand("good", 0.8)
    bad = {"label": "no_metric", "metrics": {}, "cost_usd": None, "latency_ms": None}
    out = rank_candidates([good, bad], "faithfulness")
    assert out["best"]["label"] == "good"
    assert out["skipped"] == ["no_metric"]


def test_improvement_summary():
    out = rank_candidates([_cand("a", 0.5), _cand("b", 1.0)], "faithfulness")
    imp = out["improvement"]
    assert imp["best_label"] == "b" and imp["worst_label"] == "a"
    assert abs(imp["absolute"] - 0.5) < 1e-9
    assert abs(imp["relative_pct"] - 100.0) < 1e-9


def test_empty_input():
    out = rank_candidates([], "faithfulness")
    assert out["best"] is None and out["ranked"] == [] and out["improvement"] is None
