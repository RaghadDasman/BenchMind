"""
Local reward model for preference scoring (PRD §15 — the right tool for preference,
empirically motivated: general LLM judges scored ~chance on real HH-RLHF).

A reward model is TRAINED on human preference data to output a scalar "how good is
this response" per (prompt, response). Advantages over an LLM-as-judge for
preference:
  * deterministic scalar per response → NO position bias, NO ties
  * purpose-built for preference, not a general chat model

Runs locally & free (HuggingFace transformers). Model weights download once on
first use (~1.4GB). Degrades gracefully (returns None) if transformers/the model
is unavailable, so it never crashes a run.
"""
from __future__ import annotations

import structlog

log = structlog.get_logger()

# Classic, CPU-friendly reward model trained on human preference data.
_MODEL_ID = "OpenAssistant/reward-model-deberta-v3-large-v2"


class _RewardModel:
    def __init__(self):
        self._tok = None
        self._model = None
        self._failed = False

    def _ensure(self) -> bool:
        if self._model is not None:
            return True
        if self._failed:
            return False
        try:
            from transformers import AutoModelForSequenceClassification, AutoTokenizer
            self._tok = AutoTokenizer.from_pretrained(_MODEL_ID)
            self._model = AutoModelForSequenceClassification.from_pretrained(_MODEL_ID)
            self._model.eval()
            return True
        except Exception as exc:                       # download/import/arch failure
            log.warning("reward_model_unavailable", error=str(exc))
            self._failed = True
            return False

    def score(self, question: str, answer: str) -> float | None:
        """Scalar reward for one (question, answer). None if model unavailable."""
        if not self._ensure():
            return None
        import torch
        inputs = self._tok(question or "", answer or "", return_tensors="pt",
                           truncation=True, max_length=512)
        with torch.no_grad():
            return float(self._model(**inputs).logits[0].item())


_rm = _RewardModel()


def reward_score(question: str, answer: str) -> float | None:
    return _rm.score(question, answer)


def prefer(question: str, answer_a: str, answer_b: str) -> dict:
    """Score both answers and pick the higher-reward one (no order bias / ties)."""
    sa = reward_score(question, answer_a)
    sb = reward_score(question, answer_b)
    if sa is None or sb is None:
        return {"winner": None, "score_a": sa, "score_b": sb, "available": False}
    return {"winner": "A" if sa >= sb else "B", "score_a": round(sa, 4),
            "score_b": round(sb, 4), "available": True}
