"""
RAG-specific evaluators — GAPs [C] + [D]
==========================================
Faithfulness and Hallucination require *retrieved context* as input,
not the full raw document. These evaluators consume the context injected
by the RAG pipeline (app/services/rag_service.py).

Context keys expected in the evaluate() `context` dict:
    retrieved_context   str   — concatenated top-k chunks from LlamaIndex
    input               str   — original user question
    source_nodes        list  — individual retrieved chunks

Register in evaluators/registry.py:
    from app.evaluators.rag_evaluators import (
        RAGFaithfulnessEvaluator,
        RAGHallucinationEvaluator,
        RAGAnswerRelevanceEvaluator,
    )
    _REGISTRY["rag_faithfulness"]      = RAGFaithfulnessEvaluator
    _REGISTRY["rag_hallucination"]     = RAGHallucinationEvaluator
    _REGISTRY["rag_answer_relevance"]  = RAGAnswerRelevanceEvaluator
"""

from __future__ import annotations
from app.evaluators.registry import LLMJudgeEvaluator


class RAGFaithfulnessEvaluator(LLMJudgeEvaluator):
    """
    Is every factual claim in the answer supported by the retrieved context?
    PRD Section 7.4: Faithfulness = 'Grounded in context'
    """
    metric_name = "rag_faithfulness"
    system_prompt = (
        "You are an expert RAG evaluator assessing faithfulness. "
        "Determine whether every factual claim in the Answer is directly "
        "supported by information in the Context. "
        "Penalize claims that contradict or go beyond the Context. "
        "Score: 0.0 = completely unfaithful, 1.0 = fully grounded. "
        "Provide brief reasoning then end with 'Score: X.X'."
    )

    def _build_user_prompt(self, prediction, reference, context):
        ctx = (
            context.get("retrieved_context")
            or context.get("context")
            or context.get("context_text", "")
        )
        question = context.get("input", context.get("question", ""))
        return (
            f"Question: {question}\n\n"
            f"Retrieved Context:\n{ctx[:3000]}\n\n"
            f"Answer:\n{prediction}\n\n"
            "Score faithfulness of the Answer against the Context:"
        )


class RAGHallucinationEvaluator(LLMJudgeEvaluator):
    """
    Does the answer contain claims NOT supported by the retrieved context?
    Score = 1.0 means NO hallucination (fully grounded).
    PRD Section 7.4: Hallucination = 'Unsupported claims'
    """
    metric_name = "rag_hallucination"
    system_prompt = (
        "You are an expert hallucination detector for RAG systems. "
        "Identify claims in the Answer that are NOT supported by the Context. "
        "Score the ABSENCE of hallucination: "
        "1.0 = no hallucinations (all claims grounded), "
        "0.0 = answer is entirely unsupported by context. "
        "End with 'Score: X.X'."
    )

    def _build_user_prompt(self, prediction, reference, context):
        ctx = (
            context.get("retrieved_context")
            or context.get("context")
            or context.get("context_text", "")
        )
        return (
            f"Retrieved Context:\n{ctx[:3000]}\n\n"
            f"Answer to evaluate:\n{prediction}\n\n"
            "Score absence of hallucination (1.0 = no hallucination):"
        )


class RAGAnswerRelevanceEvaluator(LLMJudgeEvaluator):
    """
    Does the answer actually address the user's question?
    PRD Section 7.4: Relevance = 'Answers the query'
    """
    metric_name = "rag_answer_relevance"
    system_prompt = (
        "You are an expert evaluator assessing answer relevance. "
        "Score how directly and completely the Answer addresses the Question. "
        "Ignore whether the answer is factually correct — only judge relevance. "
        "0.0 = completely off-topic, 1.0 = perfectly relevant. "
        "End with 'Score: X.X'."
    )

    def _build_user_prompt(self, prediction, reference, context):
        question = context.get("input", context.get("question", reference or ""))
        return (
            f"Question: {question}\n\n"
            f"Answer: {prediction}\n\n"
            "Score relevance of the Answer to the Question:"
        )
