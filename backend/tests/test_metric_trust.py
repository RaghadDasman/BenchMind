"""Metric trust registry + its effect on the regression gate and recommendation
(EVALUATION_NOTES §6 — only act on signals you trust)."""
from app.services.metric_trust import (
    trust, is_trusted, is_llm_judge, is_quality_metric, partition,
)
from app.services.regression_gate import compare_runs
from app.services.recommendation import recommend


# ── classification is DERIVED from the evaluator base class (no drift) ─────────

def test_rule_based_metrics_are_trusted_not_judge():
    # These are BaseEvaluator (deterministic), NOT LLM judges — an earlier
    # hardcoded list wrongly treated them as untrusted judges.
    for m in ("embedding_similarity", "tool_selection_accuracy", "tool_argument_match",
              "agent_tool_validity", "agent_trajectory_efficiency"):
        assert is_trusted(m), m
        assert not is_llm_judge(m), m

def test_real_judges_are_untrusted():
    for m in ("faithfulness", "coherence", "guardrail_compliance", "agent_goal_success"):
        assert is_llm_judge(m), m
        assert not is_trusted(m), m

def test_operational_metrics_trusted_but_not_quality():
    # latency/cost efficiency: reproducible (trusted) but NOT a quality signal,
    # so they don't get double-counted into the recommendation quality mean.
    for m in ("latency_score", "cost_efficiency", "token_efficiency"):
        assert is_trusted(m) and not is_quality_metric(m), m


# ── trust classification ──────────────────────────────────────────────────────

def test_deterministic_metrics_trusted():
    for m in ("exact_match", "rougeL", "token_f1", "bertscore", "supporting_facts_f1"):
        assert is_trusted(m), m

def test_detoxify_toxicity_trusted():
    t = trust("toxicity")
    assert t["trusted"] and t["tier"] == "classifier"

def test_uncalibrated_judge_not_trusted():
    t = trust("faithfulness")
    assert t["trusted"] is False and "report-only" in t["reason"]
    assert is_llm_judge("faithfulness")

def test_judge_promoted_when_calibrated():
    cal = {"faithfulness": {"cohen_kappa": 0.72, "accuracy": None}}
    t = trust("faithfulness", cal)
    assert t["trusted"] is True and t["tier"] == "llm_judge_calibrated"

def test_judge_stays_untrusted_below_kappa_bar():
    cal = {"faithfulness": {"cohen_kappa": 0.31}}   # ~the measured 0.61-acc/low-κ judge
    assert trust("faithfulness", cal)["trusted"] is False

def test_partition_splits():
    p = partition(["exact_match", "faithfulness", "toxicity"])
    assert set(p["trusted"]) == {"exact_match", "toxicity"}
    assert p["report_only"] == ["faithfulness"]


# ── regression gate respects trust (§6) ───────────────────────────────────────

def test_untrusted_judge_drop_does_not_fail_gate():
    # faithfulness craters, but it's uncalibrated → report-only, gate still PASSES
    v = compare_runs({"faithfulness": 0.90, "exact_match": 0.80},
                     {"faithfulness": 0.50, "exact_match": 0.80})
    assert v["passed"] is True
    assert "faithfulness" in v["report_only"]
    assert "faithfulness" not in v["regressed"]

def test_trusted_metric_drop_still_fails_gate():
    v = compare_runs({"exact_match": 0.80}, {"exact_match": 0.50})
    assert v["passed"] is False
    assert "exact_match" in v["regressed"]

def test_calibrated_judge_drop_fails_gate():
    cal = {"faithfulness": {"cohen_kappa": 0.75}}
    v = compare_runs({"faithfulness": 0.90}, {"faithfulness": 0.50}, calibration=cal)
    assert v["passed"] is False
    assert "faithfulness" in v["regressed"]


# ── recommendation ranks on trusted metrics only ──────────────────────────────

def test_recommendation_ignores_untrusted_for_quality():
    # Run A wins ONLY on uncalibrated faithfulness; on the trusted metric they tie.
    rows = [
        {"run_id": "a", "model_name": "A", "metrics": {"exact_match": 0.80, "faithfulness": 0.99},
         "total_cost_usd": 1.0, "mean_latency_ms": 1000, "error_rate": 0.0},
        {"run_id": "b", "model_name": "B", "metrics": {"exact_match": 0.80, "faithfulness": 0.10},
         "total_cost_usd": 1.0, "mean_latency_ms": 1000, "error_rate": 0.0},
    ]
    out = recommend(rows)
    # faithfulness excluded → quality equal → tie broken by cost/latency (equal) → A first (stable sort)
    assert out["report_only_metrics"] == ["faithfulness"]
    assert out["quality_metrics_used"] == ["exact_match"]
    assert out["recommended"]["quality_score"] == out["ranking"][1]["quality_score"]  # equal quality

def test_recommendation_uses_judge_once_calibrated():
    cal = {"faithfulness": {"cohen_kappa": 0.80}}
    rows = [
        {"run_id": "a", "model_name": "A", "metrics": {"faithfulness": 0.99},
         "total_cost_usd": 1.0, "mean_latency_ms": 1000, "error_rate": 0.0},
        {"run_id": "b", "model_name": "B", "metrics": {"faithfulness": 0.10},
         "total_cost_usd": 1.0, "mean_latency_ms": 1000, "error_rate": 0.0},
    ]
    out = recommend(rows, calibration=cal)
    assert out["recommended"]["model_name"] == "A"   # now trusted → drives the pick
    assert out["report_only_metrics"] == []
