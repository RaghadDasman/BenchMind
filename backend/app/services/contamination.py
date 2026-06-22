"""
Benchmark-contamination detection via perturbation (PRD §13 proper experimental
design — turning the inherent contamination caveat into a measurable signal).

Idea: paraphrase each question while keeping the gold answer identical. A model
that genuinely reasons answers the paraphrase about as well as the original. A
model that MEMORIZED the benchmark (contamination) relies on the exact surface
form, so its score drops sharply on the paraphrase. The gap is a contamination /
memorization signal.

This module is the PURE analysis (no LLM/DB). The orchestration that paraphrases
and runs the model lives in scripts/contamination_check.py.
"""
from __future__ import annotations

from statistics import fmean
from typing import Sequence


def contamination_report(original_scores: Sequence[float],
                         perturbed_scores: Sequence[float],
                         drop_threshold: float = 0.15) -> dict | None:
    """
    Compare per-item scores on ORIGINAL vs meaning-preserving PARAPHRASE.

    A large positive drop (original ≫ perturbed) suggests the score depends on the
    exact benchmark wording — i.e. memorization / contamination — rather than
    genuine capability. Returns None if there are no items.
    """
    n = min(len(original_scores), len(perturbed_scores))
    if n == 0:
        return None
    orig = [float(x) for x in original_scores[:n]]
    pert = [float(x) for x in perturbed_scores[:n]]
    om, pm = fmean(orig), fmean(pert)
    drop = om - pm
    per_item = [round(a - b, 4) for a, b in zip(orig, pert)]
    return {
        "n": n,
        "original_mean": round(om, 4),
        "perturbed_mean": round(pm, 4),
        "drop": round(drop, 4),
        "relative_drop_pct": round(drop / om * 100, 2) if om else None,
        "contamination_suspected": bool(drop >= drop_threshold),
        "drop_threshold": drop_threshold,
        # items where the paraphrase hurt the most are the prime memorization suspects
        "worst_item_drops": sorted(per_item, reverse=True)[:5],
    }
