"""Unit tests for contamination-detection analysis (PRD §13)."""
from app.services.contamination import contamination_report


def test_large_drop_flags_contamination():
    # high on original, collapses on paraphrase → memorization suspected
    rep = contamination_report([1.0, 1.0, 0.9, 1.0], [0.2, 0.1, 0.3, 0.2])
    assert rep["contamination_suspected"] is True
    assert rep["drop"] > 0.5

def test_robust_model_not_flagged():
    # similar on both → capability, not memorization
    rep = contamination_report([0.8, 0.7, 0.9], [0.78, 0.72, 0.85])
    assert rep["contamination_suspected"] is False

def test_relative_drop_and_worst_items():
    rep = contamination_report([1.0, 1.0], [0.5, 0.0])
    assert rep["relative_drop_pct"] == 75.0     # mean 1.0 → 0.25
    assert rep["worst_item_drops"][0] == 1.0    # the item that dropped most

def test_empty_returns_none():
    assert contamination_report([], []) is None
