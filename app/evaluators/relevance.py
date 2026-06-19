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
    # Prometheus-style: explicit score RUBRIC + a reference answer for comparison.
    system_prompt = (
        "You are a strict expert evaluator scoring how directly and completely a "
        "RESPONSE answers a QUESTION. Output a CONTINUOUS score from 0.00 to 1.00 "
        "to TWO DECIMALS — the levels below are only reference ANCHORS; choose any "
        "value in between (e.g. 0.15, 0.4, 0.65, 0.85) that reflects the exact degree:\n"
        "  ~1.0 = fully and directly answers every part of the question\n"
        "  ~0.5 = partially answers (addresses some parts, or is vague/incomplete)\n"
        "  ~0.0 = off-topic / does not address the question at all\n"
        "Judge ONLY relevance to the question, not factual correctness or style. "
        "If a reference answer is given, use it as an example of a fully-relevant "
        "answer. Do NOT round to 0/0.5/1 — give the precise value. End with 'Score: 0.XX'."
    )

    def _build_user_prompt(self, prediction, reference, context):
        question = context.get("question") or context.get("input", "")
        ref = (reference or "").strip()
        ref_block = f"\nReference answer (example of a fully-relevant answer):\n{ref}\n" if ref else ""
        return (
            f"Question:\n{question}\n{ref_block}\n"
            f"Response to score:\n{prediction}\n\n"
            "Score relevance (end with 'Score: X.X'):"
        )
