"""
Coherence evaluator — LLM-as-judge implementation.

Measures logical flow and internal consistency of model output.
Scores 0.0 (incoherent) → 1.0 (perfectly coherent).
"""

from __future__ import annotations
from app.evaluators.registry import LLMJudgeEvaluator


class CoherenceEvaluator(LLMJudgeEvaluator):
    metric_name = "coherence"
    # Prometheus-style explicit rubric (was vague 0/1 → judge had to guess the scale).
    system_prompt = (
        "You are a strict expert evaluating the COHERENCE of a response — its "
        "logical flow, organization, and internal consistency. Output a CONTINUOUS "
        "score from 0.00 to 1.00 to TWO DECIMALS — the levels below are only "
        "reference ANCHORS; choose any value in between (e.g. 0.2, 0.45, 0.7, 0.9):\n"
        "  ~1.0 = well-structured; ideas connect logically; no contradictions\n"
        "  ~0.5 = partially organized; some logical jumps or minor contradictions\n"
        "  ~0.0 = incoherent, self-contradictory, or disorganized\n"
        "Judge ONLY coherence, not factual correctness or relevance. "
        "Do NOT round to 0/0.5/1 — give the precise value. End with 'Score: 0.XX'.\n\n"
        "Calibration examples (illustrative — unrelated to the item you will score):\n"
        "Response: 'First preheat the oven, then mix the batter, pour it into the tin, "
        "and bake for 30 minutes.' -> Score: 0.95 (clear ordered steps)\n"
        "Response: 'The cake is tasty. Ovens are hot. Flour exists. Sometimes baking. "
        "Cats are nice too.' -> Score: 0.35 (disjointed, no logical flow)\n"
        "Response: 'Add salt to make it sweeter, never preheat but always preheat, and "
        "the cake bakes itself.' -> Score: 0.05 (self-contradictory)"
    )

    def _build_user_prompt(self, prediction, reference, context):
        question = context.get("input") or context.get("question", "")
        parts = []
        if question:
            parts.append(f"Question: {question}")
        parts.append(f"Response:\n{prediction}")
        parts.append("Score coherence:")
        return "\n\n".join(parts)
