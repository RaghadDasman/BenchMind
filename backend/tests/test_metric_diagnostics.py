"""Unit tests for metric diagnostics + judge bias controls (PRD §13/§15)."""
import pytest

# registry first (leaf-module circular-import ordering)
from app.evaluators.registry import _parse_winner, resolve_pairwise  # noqa: E402
from app.services.metric_analysis import correlation_matrix, redundant_pairs, length_bias


# ── #10 metric correlation / redundancy ──────────────────────────────────────

def test_correlation_detects_redundant_metrics():
    by_metric = {
        "faithfulness":  [0.1, 0.5, 0.9, 0.3],
        "groundedness":  [0.1, 0.5, 0.9, 0.3],   # identical → r=1
        "coherence":     [0.9, 0.2, 0.4, 0.8],   # unrelated
    }
    matrix = correlation_matrix(by_metric)
    red = redundant_pairs(matrix, threshold=0.9)
    assert any(set(p["metrics"]) == {"faithfulness", "groundedness"} for p in red)
    assert all(set(p["metrics"]) != {"coherence", "faithfulness"} for p in red)

def test_correlation_needs_two_points():
    assert correlation_matrix({"a": [0.5], "b": [0.5]}) == {}


# ── #12 length bias ──────────────────────────────────────────────────────────

def test_length_bias_flags_verbosity_reward():
    # score rises monotonically with length → biased
    out = length_bias([0.1, 0.4, 0.7, 1.0], [10, 50, 120, 300])
    assert out["biased"] is True and out["r"] > 0.9

def test_length_bias_clean_when_uncorrelated():
    out = length_bias([0.5, 0.5, 0.5, 0.5], [10, 300, 50, 120])
    assert out["biased"] is False


# ── #12 position-bias-controlled pairwise judge ──────────────────────────────

def test_parse_winner():
    assert _parse_winner("Winner: A") == "A"
    assert _parse_winner("I think Winner: B because...") == "B"
    assert _parse_winner("Winner: tie") == "TIE"
    assert _parse_winner("no verdict here") is None

def test_resolve_pairwise_consistent():
    # order1 says A; order2 (swapped) says B → which means original A again → A wins
    assert resolve_pairwise("A", "B") == "A"
    assert resolve_pairwise("B", "A") == "B"

def test_resolve_pairwise_position_bias_is_tie():
    # judge picked the FIRST answer both times (position bias) → inconsistent → tie
    assert resolve_pairwise("A", "A") == "tie"

def test_resolve_pairwise_unparsed_is_tie():
    assert resolve_pairwise("A", None) == "tie"
    assert resolve_pairwise(None, None) == "tie"


# ── #13 BERTScore guards (no model download) ─────────────────────────────────

@pytest.mark.asyncio
async def test_bertscore_no_reference_is_graceful():
    from app.evaluators.bertscore import BERTScoreEvaluator
    score, reason, _ = await BERTScoreEvaluator().evaluate("some text", None, {})
    assert score is None and "no reference" in reason  # not evaluable, not a real 0.0

def test_bertscore_registered():
    from app.evaluators.registry import _REGISTRY
    assert "bertscore" in _REGISTRY
