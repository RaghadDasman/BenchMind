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
    """Compute corpus BLEU score (simplified, no brevity penalty for single sentence)."""
    pred_tokens = re.findall(r'\w+', prediction.lower())
    ref_tokens  = re.findall(r'\w+', reference.lower())
    if not pred_tokens or not ref_tokens:
        return 0.0

    log_sum = 0.0
    for n in range(1, max_n + 1):
        pred_ngrams = _ngrams(pred_tokens, n)
        ref_ngrams  = _ngrams(ref_tokens, n)
        clipped = sum(min(count, ref_ngrams[ng]) for ng, count in pred_ngrams.items())
        total   = max(1, sum(pred_ngrams.values()))
        precision = clipped / total
        if precision == 0:
            return 0.0
        log_sum += math.log(precision)

    # Brevity penalty
    bp = 1.0 if len(pred_tokens) >= len(ref_tokens) else math.exp(1 - len(ref_tokens)/len(pred_tokens))
    return round(bp * math.exp(log_sum / max_n), 4)


class BLEUEvaluator(BaseEvaluator):
    """
    BLEU-4 score — measures n-gram overlap between prediction and reference.
    Range: 0.0 (no overlap) → 1.0 (perfect match)
    Best for: Summarization, instruction following, translation tasks.
    """
    metric_name = "bleu"

    async def evaluate(self, prediction: str, reference: str, context: str = "", **kw) -> tuple:
        if not reference:
            return 0.0, "no reference provided", {}
        score = _bleu_score(prediction or "", reference)
        reasoning = f"BLEU-4 = {score:.4f} (1-gram to 4-gram precision with brevity penalty)"
        return score, reasoning, {"bleu": score}


def get_plugin():
    """Required: return the evaluator class for BenchMind to register."""
    return BLEUEvaluator
