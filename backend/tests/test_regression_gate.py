"""Unit tests for the regression gate (PRD §7.6 / §13)."""
from app.services.regression_gate import (
    compare_runs, is_judge_metric, DEFAULT_EPSILON, DEFAULT_JUDGE_EPSILON,
)


# ── classification ────────────────────────────────────────────────────────────

def test_judge_metric_classification():
    assert is_judge_metric("faithfulness")
    assert is_judge_metric("rag_hallucination")     # rag_* prefix
    assert not is_judge_metric("exact_match")
    assert not is_judge_metric("rougeL")


# ── core gate ─────────────────────────────────────────────────────────────────

def test_no_change_passes():
    v = compare_runs({"exact_match": 0.8}, {"exact_match": 0.8})
    assert v["passed"] is True
    assert v["per_metric"][0]["status"] == "stable"

def test_small_dip_within_epsilon_passes():
    # deterministic metric, drop < 0.02 → stable, not a regression
    v = compare_runs({"rougeL": 0.800}, {"rougeL": 0.790})
    assert v["passed"] is True

def test_real_drop_fails():
    v = compare_runs({"exact_match": 0.80}, {"exact_match": 0.60})
    assert v["passed"] is False
    assert "exact_match" in v["regressed"]
    assert v["per_metric"][0]["status"] == "regressed"

def test_improvement_passes_and_flagged():
    v = compare_runs({"token_f1": 0.50}, {"token_f1": 0.70})
    assert v["passed"] is True
    assert v["per_metric"][0]["status"] == "improved"

def test_judge_metric_gets_wider_epsilon():
    # a 0.03 drop: would FAIL a deterministic metric (ε=0.02) but PASS a judge
    # metric (ε=0.05) — noise tolerance.
    det = compare_runs({"exact_match": 0.80}, {"exact_match": 0.77})
    jud = compare_runs({"faithfulness": 0.80}, {"faithfulness": 0.77})
    assert det["passed"] is False        # deterministic: regressed
    assert jud["passed"] is True         # judge: within noise band

def test_dropped_trusted_metric_is_regression():
    # baseline measured rougeL (TRUSTED), candidate didn't → lost coverage = fail
    v = compare_runs({"rougeL": 0.7, "exact_match": 0.8}, {"exact_match": 0.8})
    assert v["passed"] is False
    assert "rougeL" in v["regressed"]
    assert any(r["status"] == "dropped" for r in v["per_metric"])

def test_new_metric_is_informational_not_regression():
    v = compare_runs({"exact_match": 0.8}, {"exact_match": 0.8, "toxicity": 0.95})
    assert v["passed"] is True
    assert any(r["status"] == "new" and r["metric"] == "toxicity" for r in v["per_metric"])

def test_multiple_regressions_all_listed():
    v = compare_runs(
        {"exact_match": 0.8, "rougeL": 0.6, "token_f1": 0.5},
        {"exact_match": 0.5, "rougeL": 0.3, "token_f1": 0.5},
    )
    assert v["passed"] is False
    assert set(v["regressed"]) == {"exact_match", "rougeL"}

def test_custom_epsilon_respected():
    # widen tolerance → the same drop now passes
    v = compare_runs({"exact_match": 0.80}, {"exact_match": 0.75}, epsilon=0.10)
    assert v["passed"] is True

def test_defaults_sane():
    assert DEFAULT_JUDGE_EPSILON > DEFAULT_EPSILON
