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


def _call_judge_sync(prompt: str, model: str = "claude-haiku-4-5-20251001") -> str:
    """Synchronous judge call — run in a thread pool via asyncio.to_thread."""
    try:
        import anthropic
        client = anthropic.Anthropic(api_key=settings.anthropic_api_key or "")
        msg = client.messages.create(
            model=model, max_tokens=256,
            messages=[{"role": "user", "content": prompt}],
        )
        return msg.content[0].text.strip()
    except Exception as e:
        log.warning("multi_turn_judge_error", error=str(e))
        return "0.5"


async def _call_judge(prompt: str, model: str = "claude-haiku-4-5-20251001") -> str:
    """Async wrapper — runs the blocking Anthropic SDK call in a thread pool."""
    return await asyncio.to_thread(_call_judge_sync, prompt, model)


def _parse_score(text: str) -> float:
    """Extract a 0–1 score from LLM judge output."""
    m = re.search(r"(?:score|rating|value)[:\s]*([0-9]*\.?[0-9]+)", text, re.IGNORECASE)
    if m:
        return max(0.0, min(1.0, float(m.group(1))))
    m = re.search(r"\b([0-9]*\.?[0-9]+)\b", text)
    if m:
        val = float(m.group(1))
        return val if val <= 1.0 else val / 10.0
    return 0.5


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

    coherence_text = await _call_judge(coherence_prompt)
    coherence = _parse_score(coherence_text)

    # --- Consistency judge ---
    consistency_prompt = f"""You are evaluating a multi-turn conversation for topical consistency.

Conversation:
{conv_text}

Rate how consistently the conversation stays on topic and maintains context across turns.
Score from 0.0 (highly inconsistent, loses context) to 1.0 (perfectly consistent throughout).
Reply with: "score: <number>" and one sentence of explanation."""

    consistency_text = await _call_judge(consistency_prompt)
    consistency = _parse_score(consistency_text)

    return {
        "multi_turn_coherence":    round(coherence, 4),
        "multi_turn_consistency":  round(consistency, 4),
        "turn_count":              float(turn_count),
    }
