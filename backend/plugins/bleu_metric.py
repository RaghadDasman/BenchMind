"""
Example BenchMind plugin: BLEU score metric
===========================================
Copy this file to backend/plugins/ and it will be auto-loaded at startup.

This example implements BLEU (Bilingual Evaluation Understudy) — a classic
NLP metric for evaluating generated text against a reference translation.
Useful for: Summarization, Machine Translation, Instruction Following.
"""

from __future__ import annotations
import math
import re
from collections import Counter
from app.evaluators.registry import BaseEvaluator


def _ngrams(tokens: list[str], n: int) -> Counter:
    return Counter(tuple(tokens[i:i+n]) for i in range(len(tokens)-n+1))


def _bleu_score(prediction: str, reference: str, max_n: int = 4) -> float:
    """Sentence-level BLEU-4 with brevity penalty and epsilon smoothing.

    Un-smoothed BLEU returns exactly 0 the moment ANY n-gram order has no match,
    which is the common case for a single short sentence (a missing 4-gram zeroes
    the whole score). That collapses a graded signal into a useless 0, making every
    model look equally bad. We apply add-1 (Laplace) smoothing — NLTK's "method 2"
    (Lin & Och, 2004): precision = (clipped + 1) / (total + 1) per order — so the
    score stays graded and ordered (exact > partial > wrong) while remaining a real
    number computed from the actual n-gram precisions. Nothing is faked; the brevity
    penalty still punishes predictions shorter than the reference.
    """
    pred_tokens = re.findall(r'\w+', prediction.lower())
    ref_tokens  = re.findall(r'\w+', reference.lower())
    if not pred_tokens or not ref_tokens:
        return 0.0

    log_sum = 0.0
    for n in range(1, max_n + 1):
        pred_ngrams = _ngrams(pred_tokens, n)
        ref_ngrams  = _ngrams(ref_tokens, n)
        clipped = sum(min(count, ref_ngrams[ng]) for ng, count in pred_ngrams.items())
        total   = sum(pred_ngrams.values())
        precision = (clipped + 1) / (total + 1)   # add-1 smoothing (graded, never 0)
        log_sum += math.log(precision)

    # Brevity penalty (penalize predictions shorter than the reference)
    bp = 1.0 if len(pred_tokens) >= len(ref_tokens) else math.exp(1 - len(ref_tokens)/len(pred_tokens))
    return round(bp * math.exp(log_sum / max_n), 4)


class BLEUEvaluator(BaseEvaluator):
    """
    BLEU-4 score — measures n-gram overlap between prediction and reference.
    Range: 0.0 (no overlap) → 1.0 (perfect match)
    Best for: Summarization, instruction following, translation tasks.
    """
    metric_name = "bleu"

    async def evaluate(self, prediction, reference, context) -> tuple:
        # Non-computable (no reference or empty prediction) is NOT a score of 0 —
        # it's "couldn't measure" → return None so it becomes NULL and is excluded
        # from aggregates, matching every other rule-based evaluator in BenchMind.
        if not reference or not prediction:
            return None, "not evaluable (missing reference/prediction)", {}
        score = _bleu_score(prediction, reference)
        reasoning = f"BLEU-4 = {score:.4f} (1–4-gram precision, brevity penalty, method-1 smoothing)"
        return score, reasoning, {"bleu": score}


def get_plugin():
    """Required: return the evaluator class for BenchMind to register."""
    return BLEUEvaluator
