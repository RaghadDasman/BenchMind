"""
Answer Relevance evaluator — LLM-as-judge implementation.

Measures whether the model's answer actually addresses the user's query.
Distinct from context_relevance (RAG triad) — this measures query↔answer.
Scores 0.0 (irrelevant) → 1.0 (perfectly relevant).
"""

from __future__ import annotations
from app.evaluators.registry import LLMJudgeEvaluator


class AnswerRelevanceEvaluator(LLMJudgeEvaluator):
    metric_name = "answer_relevance"
    system_prompt = (
        "You are an expert evaluator. Score how directly and completely "
        "the response answers the given question. "
        "0.0 = completely irrelevant, 1.0 = perfectly relevant. "
        "End with \'Score: X.X\'."
    )

    def _build_user_prompt(self, prediction, reference, context):
        # The question is the model\'s input; retrieve from context
        question = context.get("question") or context.get("input", "")
        return (
            f"Question: {question}\n\n"
            f"Response: {prediction}\n\n"
            "Score relevance:"
        )
