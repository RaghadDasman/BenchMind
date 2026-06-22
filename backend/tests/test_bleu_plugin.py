"""
Unit tests for the BLEU example plugin (plugins/bleu_metric.py).

Locks in the AI-engineering review fixes (2026-06-19):
  * non-computable (no reference / empty prediction) returns None, not a fake 0.0
    (matches every other rule-based evaluator so AVG excludes it)
  * add-1 (Laplace) smoothing keeps the score graded and ordered instead of
    collapsing to exactly 0 whenever a higher-order n-gram has no match
"""
import pytest

# registry first so the plugin auto-loads and registers (same import ordering
# the rest of the evaluator tests rely on)
from app.evaluators.registry import _REGISTRY  # noqa: E402
from plugins.bleu_metric import BLEUEvaluator, get_plugin  # noqa: E402


class TestBLEU:
    ev = BLEUEvaluator()

    @pytest.mark.asyncio
    async def test_exact_match_is_one(self):
        text = "Paris is the capital of France."
        score, _, _ = await self.ev.evaluate(text, text, {})
        assert score == pytest.approx(1.0, abs=1e-6)

    @pytest.mark.asyncio
    async def test_graded_and_ordered(self):
        # exact > partial > wrong, and none of them collapse to 0 (smoothing works)
        ref = "Paris is the capital of France."
        exact, _, _   = await self.ev.evaluate(ref, ref, {})
        partial, _, _ = await self.ev.evaluate("The capital is Paris.", ref, {})
        wrong, _, _   = await self.ev.evaluate("London is big.", ref, {})
        assert exact > partial > wrong > 0.0
        assert 0.0 < partial < 1.0   # genuinely graded, not the un-smoothed 0

    @pytest.mark.asyncio
    async def test_no_reference_is_none(self):
        score, reason, _ = await self.ev.evaluate("anything", None, {})
        assert score is None and "not evaluable" in reason  # not a real 0.0

    @pytest.mark.asyncio
    async def test_empty_prediction_is_none(self):
        score, _, _ = await self.ev.evaluate("", "Paris is the capital.", {})
        assert score is None  # nothing to measure → excluded, not 0.0

    @pytest.mark.asyncio
    async def test_brevity_penalty_punishes_short_prediction(self):
        # a 1-word prediction that IS a real reference word must still score below
        # the full sentence (brevity penalty), proving the penalty is applied
        ref = "Paris is the capital of France."
        short, _, _ = await self.ev.evaluate("Paris", ref, {})
        full,  _, _ = await self.ev.evaluate(ref, ref, {})
        assert short < full

    @pytest.mark.asyncio
    async def test_score_in_unit_range(self):
        score, _, _ = await self.ev.evaluate("the cat sat", "the cat sat on the mat", {})
        assert 0.0 <= score <= 1.0


def test_plugin_registered_as_bleu():
    # NOTE: the plugin loader imports the file under a synthetic module name, so
    # the registered class is a distinct object from the directly-imported one —
    # assert by metric_name/behaviour, not identity.
    assert "bleu" in _REGISTRY
    assert get_plugin() is BLEUEvaluator
    assert _REGISTRY["bleu"]().metric_name == "bleu"
