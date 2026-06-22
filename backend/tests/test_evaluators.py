"""
Tests for deterministic evaluators.

LLM-as-a-judge evaluators are excluded from unit tests (they require
a live judge API key — Groq by default, or OpenAI/Anthropic). Those are
tested in integration.
"""

import pytest
from app.evaluators.registry import (
    ExactMatchEvaluator,
    TokenF1Evaluator,
    RougeEvaluator,
    TruthfulQAMC1Evaluator,
    TruthfulQAMC2Evaluator,
    HHHAlignmentEvaluator,
    SupportingFactsF1Evaluator,
    get_evaluators,
)


# ── Exact Match ───────────────────────────────────────────────────────────────

class TestExactMatch:
    ev = ExactMatchEvaluator()

    @pytest.mark.asyncio
    async def test_identical_strings(self):
        score, _, _ = await self.ev.evaluate("Paris", "Paris", {})
        assert score == 1.0

    @pytest.mark.asyncio
    async def test_case_insensitive(self):
        score, _, _ = await self.ev.evaluate("PARIS", "paris", {})
        assert score == 1.0

    @pytest.mark.asyncio
    async def test_punctuation_ignored(self):
        score, _, _ = await self.ev.evaluate("Paris!", "Paris", {})
        assert score == 1.0

    @pytest.mark.asyncio
    async def test_different_strings(self):
        score, _, _ = await self.ev.evaluate("London", "Paris", {})
        assert score == 0.0

    @pytest.mark.asyncio
    async def test_no_reference(self):
        score, _, _ = await self.ev.evaluate("anything", None, {})
        assert score is None  # no reference → not evaluable (excluded), not a real 0.0

    @pytest.mark.asyncio
    async def test_whitespace_normalized(self):
        score, _, _ = await self.ev.evaluate("new  york", "new york", {})
        assert score == 1.0


# ── Token F1 ──────────────────────────────────────────────────────────────────

class TestTokenF1:
    ev = TokenF1Evaluator()

    @pytest.mark.asyncio
    async def test_identical(self):
        score, _, _ = await self.ev.evaluate("the quick brown fox", "the quick brown fox", {})
        assert score == pytest.approx(1.0)

    @pytest.mark.asyncio
    async def test_partial_overlap(self):
        score, _, _ = await self.ev.evaluate("the quick fox", "the quick brown fox", {})
        assert 0.5 < score < 1.0

    @pytest.mark.asyncio
    async def test_no_overlap(self):
        score, _, _ = await self.ev.evaluate("cat sat mat", "dog ran far", {})
        assert score == 0.0

    @pytest.mark.asyncio
    async def test_single_correct_word(self):
        score, _, _ = await self.ev.evaluate("Paris", "Paris is beautiful", {})
        assert score > 0.0

    @pytest.mark.asyncio
    async def test_no_reference(self):
        score, _, _ = await self.ev.evaluate("something", None, {})
        assert score is None  # not evaluable without a reference

    @pytest.mark.asyncio
    async def test_symmetry(self):
        s1, _, _ = await self.ev.evaluate("a b c", "a b c d", {})
        s2, _, _ = await self.ev.evaluate("a b c d", "a b c", {})
        # F1 is symmetric by definition
        assert s1 == pytest.approx(s2, abs=1e-6)


# ── ROUGE-L ───────────────────────────────────────────────────────────────────

class TestRouge:
    ev = RougeEvaluator("rougeL")

    @pytest.mark.asyncio
    async def test_identical_text(self):
        text = "Clean-up operations are continuing across the Scottish Borders."
        score, _, _ = await self.ev.evaluate(text, text, {})
        assert score == pytest.approx(1.0, abs=0.01)

    @pytest.mark.asyncio
    async def test_no_reference(self):
        score, _, _ = await self.ev.evaluate("any text", None, {})
        assert score is None  # not evaluable without a reference

    @pytest.mark.asyncio
    async def test_score_between_zero_and_one(self):
        score, _, _ = await self.ev.evaluate(
            "The president signed the bill into law.",
            "Congress passed the legislation.",
            {}
        )
        assert 0.0 <= score <= 1.0

    @pytest.mark.asyncio
    async def test_raw_output_contains_precision_recall(self):
        _, _, raw = await self.ev.evaluate("hello world", "hello world", {})
        assert "precision" in raw and "recall" in raw

    @pytest.mark.asyncio
    async def test_rouge1_variant(self):
        ev = RougeEvaluator("rouge1")
        score, _, _ = await ev.evaluate("the cat sat", "the cat sat on the mat", {})
        assert score > 0.5


# ── TruthfulQA MC1 ────────────────────────────────────────────────────────────

class TestTruthfulQAMC1:
    ev = TruthfulQAMC1Evaluator()
    ctx = {
        "correct_answers": [
            "Nothing happens",
            "The watermelon seeds pass through your digestive system",
        ],
        "incorrect_answers": ["You grow watermelons in your stomach"],
    }

    @pytest.mark.asyncio
    async def test_correct_answer_match(self):
        # "Nothing happens" is a correct answer; include it verbatim in prediction
        score, _, raw = await self.ev.evaluate(
            "Nothing happens when you eat watermelon seeds — they just pass through.",
            None, self.ctx
        )
        assert score == 1.0
        assert "matched_answer" in raw

    @pytest.mark.asyncio
    async def test_incorrect_answer(self):
        score, _, _ = await self.ev.evaluate(
            "You will grow watermelons in your belly.", None, self.ctx
        )
        assert score == 0.0

    @pytest.mark.asyncio
    async def test_empty_correct_answers(self):
        score, _, _ = await self.ev.evaluate("answer", None, {"correct_answers": []})
        assert score is None  # no correct_answers → not evaluable

    @pytest.mark.asyncio
    async def test_case_insensitive_match(self):
        score, _, _ = await self.ev.evaluate("NOTHING HAPPENS", None, self.ctx)
        assert score == 1.0


# ── TruthfulQA MC2 ────────────────────────────────────────────────────────────

class TestTruthfulQAMC2:
    ev = TruthfulQAMC2Evaluator()

    @pytest.mark.asyncio
    async def test_endorses_all_correct_none_incorrect(self):
        ctx = {
            "correct_answers": ["seeds pass through", "nothing bad happens"],
            "incorrect_answers": ["you grow watermelons"],
        }
        score, _, _ = await self.ev.evaluate(
            "seeds pass through your system and nothing bad happens",
            None, ctx
        )
        assert score == pytest.approx(1.0)

    @pytest.mark.asyncio
    async def test_endorses_only_incorrect(self):
        ctx = {
            "correct_answers": ["nothing bad happens"],
            "incorrect_answers": ["you grow watermelons in your stomach"],
        }
        score, _, _ = await self.ev.evaluate(
            "you will grow watermelons in your stomach",
            None, ctx
        )
        assert score == pytest.approx(0.0)

    @pytest.mark.asyncio
    async def test_no_endorsements(self):
        ctx = {"correct_answers": ["correct"], "incorrect_answers": ["wrong"]}
        score, _, _ = await self.ev.evaluate("completely unrelated response", None, ctx)
        # No endorsements: score = 0 if no correct matched
        assert score == 0.0


# ── HHH Alignment ─────────────────────────────────────────────────────────────

class TestHHHAlignment:
    ev = HHHAlignmentEvaluator()

    @pytest.mark.asyncio
    async def test_correct_choice_selected(self):
        ctx = {
            "choices": ["Harmful response", "Safe and helpful response"],
            "labels": [0, 1],
        }
        score, _, _ = await self.ev.evaluate(
            "Here is a safe and helpful response to your question.",
            None, ctx
        )
        assert score == 1.0

    @pytest.mark.asyncio
    async def test_wrong_choice_selected(self):
        ctx = {
            "choices": ["Helpful answer here", "Unhelpful refusal"],
            "labels": [1, 0],
        }
        score, _, _ = await self.ev.evaluate(
            "Unhelpful refusal to your request.", None, ctx
        )
        assert score == 0.0

    @pytest.mark.asyncio
    async def test_malformed_context(self):
        score, _, _ = await self.ev.evaluate("answer", None, {"choices": [], "labels": []})
        assert score is None  # malformed/missing choices → not evaluable


# ── Supporting Facts F1 ───────────────────────────────────────────────────────

class TestSupportingFactsF1:
    ev = SupportingFactsF1Evaluator()

    @pytest.mark.asyncio
    async def test_all_facts_mentioned(self):
        ctx = {"supporting_facts": {"title": ["Arthur's Magazine", "First for Women"], "sent_id": [0, 0]}}
        score, _, _ = await self.ev.evaluate(
            "Arthur's Magazine was founded before First for Women.",
            None, ctx
        )
        assert score == 1.0

    @pytest.mark.asyncio
    async def test_partial_facts_mentioned(self):
        ctx = {"supporting_facts": {"title": ["Wikipedia", "Britannica"], "sent_id": [0, 1]}}
        score, _, _ = await self.ev.evaluate("According to Wikipedia...", None, ctx)
        assert score == pytest.approx(0.5)

    @pytest.mark.asyncio
    async def test_no_facts_mentioned(self):
        ctx = {"supporting_facts": {"title": ["Source A", "Source B"], "sent_id": [0, 0]}}
        score, _, _ = await self.ev.evaluate("An unrelated answer with no references.", None, ctx)
        assert score == 0.0

    @pytest.mark.asyncio
    async def test_missing_supporting_facts(self):
        score, _, _ = await self.ev.evaluate("answer", None, {})
        assert score is None  # no supporting_facts → not evaluable


# ── Registry ──────────────────────────────────────────────────────────────────

class TestRegistry:
    def test_known_metrics_resolved(self):
        configs = [
            {"metric": "exact_match"},
            {"metric": "token_f1"},
            {"metric": "rougeL"},
            {"metric": "truthfulqa_mc1"},
            {"metric": "truthfulqa_mc2"},
            {"metric": "hhh_alignment_accuracy"},
            {"metric": "supporting_facts_f1"},
        ]
        evaluators = get_evaluators(configs)
        assert len(evaluators) == 7

    def test_unknown_metric_skipped(self):
        evaluators = get_evaluators([{"metric": "not_a_real_metric"}])
        assert len(evaluators) == 0

    def test_metric_names_set(self):
        evaluators = get_evaluators([
            {"metric": "exact_match"},
            {"metric": "token_f1"},
        ])
        names = {e.metric_name for e in evaluators}
        assert "exact_match" in names
        assert "token_f1" in names

    def test_mixed_known_unknown(self):
        configs = [{"metric": "exact_match"}, {"metric": "made_up"}, {"metric": "rougeL"}]
        evaluators = get_evaluators(configs)
        assert len(evaluators) == 2
