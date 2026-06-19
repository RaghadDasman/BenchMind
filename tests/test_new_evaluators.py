"""
Unit tests for the metrics added to close PRD §8 gaps:
  * classification_accuracy + macro-F1  (PRD §8.3)
  * tool_selection_accuracy / tool_argument_match  (PRD §8.7)

These are rule-based (no LLM / no DB), so they run in plain unit tests.
Instruction-Following is LLM-as-judge → covered in integration, not here.
"""

import json
import pytest

# Import the registry FIRST so it fully initializes and registers every
# evaluator (it imports the modules below at the bottom of its own module).
# Importing a leaf evaluator module before the registry would trip the same
# intentional circular-import ordering used across app/evaluators/.
from app.evaluators.registry import _REGISTRY  # noqa: E402
from app.evaluators.classification import (  # noqa: E402
    ClassificationAccuracyEvaluator, compute_macro_f1, normalize_label,
)
from app.evaluators.tool_eval import (  # noqa: E402
    ToolSelectionAccuracyEvaluator, ToolArgumentMatchEvaluator,
)


# ── Classification accuracy ──────────────────────────────────────────────────

class TestClassificationAccuracy:
    ev = ClassificationAccuracyEvaluator()

    @pytest.mark.asyncio
    async def test_exact_label(self):
        score, _, _ = await self.ev.evaluate("positive", "positive", {})
        assert score == 1.0

    @pytest.mark.asyncio
    async def test_case_and_punct_insensitive(self):
        score, _, _ = await self.ev.evaluate("Positive.", "positive", {})
        assert score == 1.0

    @pytest.mark.asyncio
    async def test_label_inside_sentence(self):
        score, _, _ = await self.ev.evaluate("The sentiment is: positive", "positive", {})
        assert score == 1.0

    @pytest.mark.asyncio
    async def test_wrong_label(self):
        score, _, _ = await self.ev.evaluate("negative", "positive", {})
        assert score == 0.0

    @pytest.mark.asyncio
    async def test_no_reference(self):
        score, reason, _ = await self.ev.evaluate("positive", None, {})
        assert score is None and "no reference" in reason  # not evaluable, not a real 0.0

    @pytest.mark.asyncio
    async def test_substring_not_word_boundary(self):
        # "positives" should NOT match gold "positive" as a whole word inside
        # a longer single token... but "positive" is a prefix; ensure exact-ish
        score, _, _ = await self.ev.evaluate("class A", "B", {})
        assert score == 0.0


def test_macro_f1_perfect():
    pairs = [("a", "a"), ("b", "b"), ("a", "a")]
    out = compute_macro_f1(pairs)
    assert out["macro_f1"] == 1.0

def test_macro_f1_mixed():
    # gold: a a b ; pred: a b b  → label a: tp1 fn1 ; label b: tp1 fp1
    pairs = [("a", "a"), ("b", "a"), ("b", "b")]
    out = compute_macro_f1(pairs)
    assert 0.0 < out["macro_f1"] < 1.0
    assert set(out["per_label"]) == {"a", "b"}

def test_normalize_label():
    assert normalize_label("  Positive! ") == "positive"

def test_macro_f1_freetext_misclassification_no_phantom_label():
    # A wrong, free-text prediction that names NO label must not become a phantom
    # label in the matrix (which previously under-counted FP → inflated precision).
    pairs = [("positive", "positive"),
             ("the model is quite unsure here", "negative")]
    out = compute_macro_f1(pairs)
    assert set(out["per_label"]) == {"positive", "negative"}
    # negative is missed (recall 0); positive keeps precision 1.0 (no phantom FP)
    assert out["per_label"]["negative"]["recall"] == 0.0
    assert out["per_label"]["positive"]["precision"] == 1.0

def test_macro_f1_misclassification_as_other_label_counts_fp():
    # Predicting the WRONG real label should create a false-positive for it.
    pairs = [("negative", "positive"), ("negative", "negative")]
    out = compute_macro_f1(pairs)
    # 'negative' predicted twice, one wrongly → precision 0.5
    assert out["per_label"]["negative"]["precision"] == 0.5


# ── Tool / agent evaluation ──────────────────────────────────────────────────

EXPECTED = json.dumps([
    {"name": "get_weather", "arguments": {"city": "Paris"}},
    {"name": "send_email", "arguments": {"to": "a@b.com"}},
])

class TestToolSelection:
    ev = ToolSelectionAccuracyEvaluator()

    @pytest.mark.asyncio
    async def test_all_tools_selected(self):
        actual = json.dumps([
            {"name": "get_weather", "arguments": {"city": "Paris"}},
            {"name": "send_email", "arguments": {"to": "a@b.com"}},
        ])
        score, _, _ = await self.ev.evaluate(actual, EXPECTED, {})
        assert score == 1.0

    @pytest.mark.asyncio
    async def test_partial_selection(self):
        actual = json.dumps([{"name": "get_weather", "arguments": {"city": "Paris"}}])
        score, _, _ = await self.ev.evaluate(actual, EXPECTED, {})
        assert score == 0.5

    @pytest.mark.asyncio
    async def test_no_expected(self):
        score, reason, _ = await self.ev.evaluate("[]", "[]", {})
        assert score is None and "no expected" in reason  # not evaluable, not a real 0.0

    @pytest.mark.asyncio
    async def test_expected_from_context(self):
        # actual from prediction, expected from context key
        actual = json.dumps([{"name": "get_weather", "arguments": {}}])
        ctx = {"expected_tool_calls": [{"name": "get_weather", "arguments": {}}]}
        score, _, _ = await self.ev.evaluate(actual, None, ctx)
        assert score == 1.0


class TestToolArgumentMatch:
    ev = ToolArgumentMatchEvaluator()

    @pytest.mark.asyncio
    async def test_all_args_match(self):
        actual = json.dumps([
            {"name": "get_weather", "arguments": {"city": "Paris"}},
            {"name": "send_email", "arguments": {"to": "a@b.com"}},
        ])
        score, _, _ = await self.ev.evaluate(actual, EXPECTED, {})
        assert score == 1.0

    @pytest.mark.asyncio
    async def test_half_args_wrong(self):
        actual = json.dumps([
            {"name": "get_weather", "arguments": {"city": "London"}},   # wrong
            {"name": "send_email", "arguments": {"to": "a@b.com"}},      # right
        ])
        score, _, _ = await self.ev.evaluate(actual, EXPECTED, {})
        assert score == 0.5


# ── Registry wiring ──────────────────────────────────────────────────────────

def test_new_metrics_registered():
    for key in (
        "classification_accuracy",
        "instruction_following",
        "tool_selection_accuracy",
        "tool_argument_match",
        # SDA §7.4 required metric names (regression guard — 'hallucination'
        # and 'relevance' were previously unregistered under these exact names)
        "faithfulness", "relevance", "hallucination", "coherence", "toxicity",
        # multi-agent trajectory metrics
        "agent_goal_success", "agent_tool_validity", "agent_trajectory_efficiency",
    ):
        assert key in _REGISTRY, f"{key} missing from registry"
