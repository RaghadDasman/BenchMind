"""Unit tests for judge self-consistency aggregation (PRD §15)."""
from app.evaluators.registry import aggregate_judge_samples


def test_median_aggregation():
    out = aggregate_judge_samples([0.2, 0.8, 0.9])
    assert out["score"] == 0.8        # median, not mean
    assert out["n_samples"] == 3
    assert out["std"] > 0

def test_single_sample_zero_std():
    out = aggregate_judge_samples([0.7])
    assert out["score"] == 0.7 and out["std"] == 0.0 and out["n_samples"] == 1

def test_median_is_outlier_robust():
    # one wild sample should not move the aggregate (the point of self-consistency)
    out = aggregate_judge_samples([0.8, 0.8, 0.05])
    assert out["score"] == 0.8

def test_empty_returns_none():
    assert aggregate_judge_samples([]) is None
