"""
Multi-turn conversation evaluator — PRD Section 8.5
=====================================================
Evaluates conversation coherence, topic consistency, and response quality
across multiple turns. Uses LLM-as-judge for subjective assessment.

Scores returned:
  multi_turn_coherence   (0–1)  Does each assistant turn follow naturally?
  multi_turn_consistency (0–1)  Is the conversation topic-consistent?
  turn_count             (int)  Number of conversation turns processed
"""

from __future__ import annotations
import asyncio
import re
import structlog
from app.config import get_settings

log = structlog.get_logger()
settings = get_settings()


async def _judge(prompt: str) -> float:
    """
    Provider-agnostic multi-turn judge → 0–1 score.

    Uses the SAME configured provider as every other judge (Groq free tier by
    default) via the shared dispatch — previously this hardcoded Anthropic, so on
    a Groq-only setup both multi-turn metrics silently returned 0.5. Score parsing
    reuses the single canonical _extract_score. Returns 0.5 on mock/failure
    (lazy imports avoid the registry↔multi_turn circular import).
    """
    from app.evaluators.registry import call_judge_provider, _extract_score
    import os
    provider = getattr(settings, "llm_judge_provider", "groq")
    system = ("You are evaluating a multi-turn conversation. Respond with a score "
              "from 0.0 to 1.0 and end your reply with 'Score: X.X'.")
    try:
        text = await call_judge_provider(
            provider, system, prompt, settings, os, settings.llm_judge_model,
            metric_name="multi_turn")
    except Exception as e:
        log.warning("multi_turn_judge_error", error=str(e))
        return 0.5
    if text is None:                 # mock / missing key
        return 0.5
    score = _extract_score(text)
    return 0.5 if score is None else score


async def evaluate_multi_turn(eval_context: dict) -> dict[str, float]:
    """
    PRD Section 8.5 — Multi-turn conversation evaluation.

    eval_context must contain either:
      - conversation_turns: list of {role, content} dicts (preferred)
      - output: the assistant's final response (single-turn fallback)

    Returns dict of metric_name → score (0–1).
    """
    turns: list[dict] = eval_context.get("conversation_turns") or []

    # Fall back to single-turn format
    if not turns:
        user_input = eval_context.get("input", "")
        assistant_output = eval_context.get("output", "")
        if not user_input or not assistant_output:
            return {"multi_turn_coherence": 0.0, "multi_turn_consistency": 0.0, "turn_count": 0.0}
        turns = [
            {"role": "user",      "content": user_input},
            {"role": "assistant", "content": assistant_output},
        ]

    turn_count = len(turns)
    if turn_count < 2:
        return {"multi_turn_coherence": 0.5, "multi_turn_consistency": 0.5, "turn_count": float(turn_count)}

    # Format conversation for judge
    conv_text = "\n".join(
        f"[{t.get('role','?').upper()}]: {t.get('content','')[:300]}"
        for t in turns
    )

    # --- Coherence judge ---
    coherence_prompt = f"""You are evaluating a multi-turn conversation for coherence.

Conversation:
{conv_text}

Rate how naturally and logically each assistant response follows from the previous user message.
Score from 0.0 (incoherent, off-topic) to 1.0 (perfectly coherent, natural flow).
Reply with: "score: <number>" and one sentence of explanation."""

    coherence = await _judge(coherence_prompt)

    # --- Consistency judge ---
    consistency_prompt = f"""You are evaluating a multi-turn conversation for topical consistency.

Conversation:
{conv_text}

Rate how consistently the conversation stays on topic and maintains context across turns.
Score from 0.0 (highly inconsistent, loses context) to 1.0 (perfectly consistent throughout).
Reply with: "score: <number>" and one sentence of explanation."""

    consistency = await _judge(consistency_prompt)

    return {
        "multi_turn_coherence":    round(coherence, 4),
        "multi_turn_consistency":  round(consistency, 4),
        "turn_count":              float(turn_count),
    }
