"""
Coherence evaluator — LLM-as-judge implementation.

Measures logical flow and internal consistency of model output.
Scores 0.0 (incoherent) → 1.0 (perfectly coherent).
"""

from __future__ import annotations
from app.evaluators.registry import LLMJudgeEvaluator


class CoherenceEvaluator(LLMJudgeEvaluator):
    metric_name = "coherence"
    system_prompt = (
        "You are an expert evaluator assessing text coherence. "
        "Score how logically structured, well-organized, and internally "
        "consistent the response is. "
        "0.0 = incoherent/contradictory, 1.0 = perfectly coherent. "
        "End your response with \'Score: X.X\'."
    )

    def _build_user_prompt(self, prediction, reference, context):
        question = context.get("input") or context.get("question", "")
        parts = []
        if question:
            parts.append(f"Question: {question}")
        parts.append(f"Response:\n{prediction}")
        parts.append("Score coherence:")
        return "\n\n".join(parts)
