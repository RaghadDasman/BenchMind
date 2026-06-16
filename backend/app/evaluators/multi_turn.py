"""
Multi-turn conversation evaluator — PRD Section 8.5
=====================================================
Evaluates conversation coherence, topic consistency, and response quality
across multiple turns. Uses the configured LLM judge provider.

Scores returned:
  multi_turn_coherence   (0–1)
  multi_turn_consistency (0–1)
  turn_count             (int)
"""

from __future__ import annotations

import os
import re
from typing import Optional

import httpx
import structlog

from app.config import get_settings

log = structlog.get_logger()


_SCORE_PATTERN = re.compile(
    r"(?:^|\b)(?:score|rating|value)\s*[:=]\s*([01](?:\.\d+)?)\b",
    re.IGNORECASE,
)


def _parse_score(text: str) -> Optional[float]:
    """
    Extract score only from explicit labels:
    score: 0.8
    rating = 0.8
    value: 0.8

    Does not take random numbers from text.
    """
    if not text:
        return None

    match = _SCORE_PATTERN.search(text)

    if not match:
        return None

    value = float(match.group(1))

    if 0.0 <= value <= 1.0:
        return value

    return None


async def _call_judge(prompt: str) -> str | None:
    """
    Calls the configured judge provider.

    Supports:
    - openai
    - groq
    - anthropic
    - mock

    Returns None if the judge is unavailable.
    """
    settings = get_settings()
    provider = getattr(settings, "llm_judge_provider", "openai")
    model = getattr(settings, "llm_judge_model", "gpt-4o-mini")

    if provider == "mock":
        return None

    try:
        if provider == "groq":
            api_key = settings.groq_api_key or os.getenv("GROQ_API_KEY", "")

            if not api_key:
                log.warning("multi_turn_groq_key_missing")
                return None

            async with httpx.AsyncClient(timeout=30) as client:
                response = await client.post(
                    "https://api.groq.com/openai/v1/chat/completions",
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": model,
                        "messages": [
                            {
                                "role": "system",
                                "content": (
                                    "You are a strict evaluation judge. "
                                    "Return an explicit line like: score: 0.73"
                                ),
                            },
                            {"role": "user", "content": prompt},
                        ],
                        "max_tokens": 512,
                        "temperature": 0.0,
                    },
                )
                response.raise_for_status()
                return response.json()["choices"][0]["message"]["content"]

        if provider == "openai":
            api_key = settings.openai_api_key or os.getenv("OPENAI_API_KEY", "")

            if not api_key:
                log.warning("multi_turn_openai_key_missing")
                return None

            async with httpx.AsyncClient(timeout=30) as client:
                response = await client.post(
                    "https://api.openai.com/v1/chat/completions",
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": model,
                        "messages": [
                            {
                                "role": "system",
                                "content": (
                                    "You are a strict evaluation judge. "
                                    "Return an explicit line like: score: 0.73"
                                ),
                            },
                            {"role": "user", "content": prompt},
                        ],
                        "max_tokens": 512,
                        "temperature": 0.0,
                    },
                )
                response.raise_for_status()
                return response.json()["choices"][0]["message"]["content"]

        if provider == "anthropic":
            api_key = settings.anthropic_api_key or os.getenv("ANTHROPIC_API_KEY", "")

            if not api_key:
                log.warning("multi_turn_anthropic_key_missing")
                return None

            async with httpx.AsyncClient(timeout=30) as client:
                response = await client.post(
                    "https://api.anthropic.com/v1/messages",
                    headers={
                        "x-api-key": api_key,
                        "anthropic-version": "2023-06-01",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": model,
                        "max_tokens": 512,
                        "system": (
                            "You are a strict evaluation judge. "
                            "Return an explicit line like: score: 0.73"
                        ),
                        "messages": [{"role": "user", "content": prompt}],
                    },
                )
                response.raise_for_status()
                return response.json()["content"][0]["text"]

        log.warning("multi_turn_unknown_judge_provider", provider=provider)
        return None

    except Exception as exc:
        log.warning("multi_turn_judge_error", provider=provider, error=str(exc))
        return None


async def evaluate_multi_turn(eval_context: dict) -> dict[str, float | None]:
    """
    Evaluate a multi-turn conversation.

    Returns None for judge scores when:
    - judge provider is unavailable
    - API call fails
    - score parsing fails

    This avoids silent fake 0.5 scores.
    """
    turns: list[dict] = eval_context.get("conversation_turns") or []

    if not turns:
        user_input = eval_context.get("input", "")
        assistant_output = eval_context.get("output", "")

        if not user_input or not assistant_output:
            return {
                "multi_turn_coherence": None,
                "multi_turn_consistency": None,
                "turn_count": 0.0,
            }

        turns = [
            {"role": "user", "content": user_input},
            {"role": "assistant", "content": assistant_output},
        ]

    turn_count = len(turns)

    if turn_count < 2:
        return {
            "multi_turn_coherence": None,
            "multi_turn_consistency": None,
            "turn_count": float(turn_count),
        }

    conv_text = "\n".join(
        f"[{turn.get('role', '?').upper()}]: {turn.get('content', '')[:500]}"
        for turn in turns
    )

    coherence_prompt = f"""
Evaluate this multi-turn conversation for coherence.

Conversation:
{conv_text}

Score how naturally and logically each assistant response follows from the previous user message.

Use a continuous score from 0.00 to 1.00.
0.00 = incoherent or off-topic.
0.50 = partially coherent.
1.00 = fully coherent.

Return exactly:
score: <number>
reason: <one sentence>
"""

    consistency_prompt = f"""
Evaluate this multi-turn conversation for topical consistency.

Conversation:
{conv_text}

Score how consistently the conversation maintains topic and context across turns.

Use a continuous score from 0.00 to 1.00.
0.00 = loses context or contradicts itself.
0.50 = partially consistent.
1.00 = fully consistent.

Return exactly:
score: <number>
reason: <one sentence>
"""

    coherence_text = await _call_judge(coherence_prompt)
    consistency_text = await _call_judge(consistency_prompt)

    coherence = _parse_score(coherence_text or "")
    consistency = _parse_score(consistency_text or "")

    return {
        "multi_turn_coherence": round(coherence, 4) if coherence is not None else None,
        "multi_turn_consistency": round(consistency, 4) if consistency is not None else None,
        "turn_count": float(turn_count),
    }