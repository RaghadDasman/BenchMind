"""
Judge calibration — measuring whether the LLM-as-judge actually agrees with humans.

The whole platform's validity rests on one assumption: that the LLM judge scores
the way a human expert would. This module *tests that assumption* by comparing
judge scores against a human-labelled golden set and reporting standard
inter-rater agreement statistics.

This is the difference between a software-engineering project ("the metric runs")
and an AI-engineering project ("the metric is trustworthy — here is the evidence").

All functions here are PURE (no LLM, no DB, no I/O) so they are deterministic and
unit-testable. The actual judge calls live in scripts/calibrate_judge.py.

Statistics produced
-------------------
  pearson / spearman   — linear / rank correlation between judge and human (−1..1)
  mae                  — mean absolute error on the 0–1 scale (lower = closer)
  cohen_kappa          — chance-corrected agreement after binning into categories
  agreement_rate       — fraction of items where |judge − human| ≤ tolerance
  confusion_matrix     — human-category × judge-category counts

Kappa is interpreted with the Landis & Koch (1977) scale.
"""
from __future__ import annotations

import math
import random
from typing import Callable, Sequence


# ─────────────────────────────────────────────────────────────────────────────
# Correlation / error
# ─────────────────────────────────────────────────────────────────────────────

def pearson(a: Sequence[float], b: Sequence[float]) -> float | None:
    """Pearson linear correlation. None if undefined (n<2 or zero variance)."""
    n = len(a)
    if n < 2 or n != len(b):
        return None
    mean_a = sum(a) / n
    mean_b = sum(b) / n
    cov = sum((x - mean_a) * (y - mean_b) for x, y in zip(a, b))
    var_a = sum((x - mean_a) ** 2 for x in a)
    var_b = sum((y - mean_b) ** 2 for y in b)
    denom = math.sqrt(var_a * var_b)
    if denom == 0:
        return None
    return cov / denom


def _rank(values: Sequence[float]) -> list[float]:
    """Fractional ranks (ties get the average rank)."""
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        avg_rank = (i + j) / 2 + 1  # 1-based average rank for the tie group
        for k in range(i, j + 1):
            ranks[order[k]] = avg_rank
        i = j + 1
    return ranks


def spearman(a: Sequence[float], b: Sequence[float]) -> float | None:
    """Spearman rank correlation = Pearson on the ranks."""
    if len(a) < 2 or len(a) != len(b):
        return None
    return pearson(_rank(a), _rank(b))


def mae(a: Sequence[float], b: Sequence[float]) -> float | None:
    """Mean absolute error."""
    n = len(a)
    if n == 0 or n != len(b):
        return None
    return sum(abs(x - y) for x, y in zip(a, b)) / n


# ─────────────────────────────────────────────────────────────────────────────
# Binning + categorical agreement
# ─────────────────────────────────────────────────────────────────────────────

DEFAULT_BINS = ("low", "medium", "high")
DEFAULT_EDGES = (0.34, 0.67)  # < .34 low, < .67 medium, else high


def bin_score(score: float, edges: Sequence[float] = DEFAULT_EDGES,
              labels: Sequence[str] = DEFAULT_BINS) -> str:
    """Map a 0–1 score to a category label."""
    for edge, label in zip(edges, labels):
        if score < edge:
            return label
    return labels[-1]


def confusion_matrix(human_cats: Sequence[str], judge_cats: Sequence[str],
                     labels: Sequence[str] = DEFAULT_BINS) -> dict[str, dict[str, int]]:
    """Rows = human category, columns = judge category."""
    matrix = {h: {j: 0 for j in labels} for h in labels}
    for h, j in zip(human_cats, judge_cats):
        if h in matrix and j in matrix[h]:
            matrix[h][j] += 1
    return matrix


def cohen_kappa(human_cats: Sequence[str], judge_cats: Sequence[str],
                labels: Sequence[str] = DEFAULT_BINS) -> float | None:
    """
    Cohen's kappa: agreement corrected for chance.
        kappa = (po − pe) / (1 − pe)
    Returns None if undefined. Returns 1.0 for perfect agreement, and can be
    negative when agreement is worse than chance.
    """
    n = len(human_cats)
    if n == 0 or n != len(judge_cats):
        return None
    matrix = confusion_matrix(human_cats, judge_cats, labels)
    po = sum(matrix[c][c] for c in labels) / n
    row_tot = {c: sum(matrix[c].values()) for c in labels}
    col_tot = {c: sum(matrix[r][c] for r in labels) for c in labels}
    pe = sum((row_tot[c] / n) * (col_tot[c] / n) for c in labels)
    if pe == 1:
        return 1.0 if po == 1 else None
    return (po - pe) / (1 - pe)


def interpret_kappa(kappa: float | None) -> str:
    """Landis & Koch (1977) qualitative scale."""
    if kappa is None:
        return "undefined"
    if kappa < 0.0:   return "poor (worse than chance)"
    if kappa < 0.20:  return "slight"
    if kappa < 0.40:  return "fair"
    if kappa < 0.60:  return "moderate"
    if kappa < 0.80:  return "substantial"
    return "almost perfect"


def agreement_rate(a: Sequence[float], b: Sequence[float], tolerance: float = 0.2) -> float | None:
    """Fraction of items where the two scores are within `tolerance` on the 0–1 scale."""
    n = len(a)
    if n == 0 or n != len(b):
        return None
    return sum(1 for x, y in zip(a, b) if abs(x - y) <= tolerance) / n


# ─────────────────────────────────────────────────────────────────────────────
# Top-level report
# ─────────────────────────────────────────────────────────────────────────────

def calibrate(human: Sequence[float], judge: Sequence[float],
              tolerance: float = 0.2,
              edges: Sequence[float] = DEFAULT_EDGES,
              labels: Sequence[str] = DEFAULT_BINS) -> dict:
    """
    Full calibration report comparing judge scores against human labels.

    Both sequences are aligned 0–1 scores for the SAME items, same order.
    """
    if len(human) != len(judge):
        raise ValueError("human and judge score lists must be the same length")

    human_cats = [bin_score(s, edges, labels) for s in human]
    judge_cats = [bin_score(s, edges, labels) for s in judge]
    kappa = cohen_kappa(human_cats, judge_cats, labels)

    return {
        "n": len(human),
        "pearson": pearson(human, judge),
        "spearman": spearman(human, judge),
        "mae": mae(human, judge),
        "cohen_kappa": kappa,
        "kappa_interpretation": interpret_kappa(kappa),
        "agreement_rate": agreement_rate(human, judge, tolerance),
        "tolerance": tolerance,
        "confusion_matrix": confusion_matrix(human_cats, judge_cats, labels),
        "labels": list(labels),
    }


# ─────────────────────────────────────────────────────────────────────────────
# Uncertainty — bootstrap confidence intervals
# ─────────────────────────────────────────────────────────────────────────────
#
# With a tiny golden set (a handful of items per metric) a single kappa/r is a
# noisy point estimate. An AI engineer reports the UNCERTAINTY, not just the
# point. We resample the (human, judge) pairs with replacement and report the
# percentile interval of the statistic. A wide interval is itself the finding:
# "we cannot yet conclude the judge is trustworthy — we need more labels."

_STATS: dict[str, Callable[[Sequence[float], Sequence[float]], float | None]] = {
    "pearson": pearson,
    "spearman": spearman,
    "mae": mae,
    "kappa": lambda h, j: cohen_kappa([bin_score(x) for x in h], [bin_score(y) for y in j]),
}


def bootstrap_ci(human: Sequence[float], judge: Sequence[float], stat: str = "pearson",
                 n_resamples: int = 2000, alpha: float = 0.05, seed: int = 0) -> dict | None:
    """
    Percentile bootstrap CI for a calibration statistic.

    Returns {"point", "lo", "hi", "median", "n_valid"} or None. `seed` makes it
    deterministic (reproducibility — PRD §7.3). Resamples that yield an undefined
    statistic (e.g. zero variance) are skipped, and n_valid reports how many held.
    """
    if stat not in _STATS:
        raise ValueError(f"unknown stat '{stat}'; choose from {list(_STATS)}")
    fn = _STATS[stat]
    n = len(human)
    if n == 0 or n != len(judge):
        return None

    point = fn(human, judge)
    rng = random.Random(seed)
    samples: list[float] = []
    for _ in range(n_resamples):
        idx = [rng.randrange(n) for _ in range(n)]
        v = fn([human[i] for i in idx], [judge[i] for i in idx])
        if v is not None:
            samples.append(v)
    if not samples:
        return {"point": point, "lo": None, "hi": None, "median": None, "n_valid": 0}
    samples.sort()
    lo = samples[max(0, int((alpha / 2) * len(samples)))]
    hi = samples[min(len(samples) - 1, int((1 - alpha / 2) * len(samples)))]
    median = samples[len(samples) // 2]
    return {"point": point, "lo": lo, "hi": hi, "median": median, "n_valid": len(samples)}


# ─────────────────────────────────────────────────────────────────────────────
# Recalibration — isotonic regression (PAVA)
# ─────────────────────────────────────────────────────────────────────────────
#
# Diagnosis pattern: high Spearman but low agreement/kappa means the judge RANKS
# correctly but is mis-scaled (e.g. a leniency floor — it never says 0.0). The
# principled fix is to learn a monotonic map judge_score -> human_score on a
# TRAIN split and apply it, rather than over-tuning the prompt on the eval set.
#
# fit_isotonic uses the Pool Adjacent Violators Algorithm to produce the best
# non-decreasing fit of human values ordered by judge score.

def fit_isotonic(judge: Sequence[float], human: Sequence[float]) -> list[tuple[float, float]]:
    """
    Fit a monotonic (non-decreasing) map judge -> human via PAVA.
    Returns breakpoints [(judge_score, calibrated_value), ...] sorted by judge_score.
    """
    if not judge or len(judge) != len(human):
        return []
    pairs = sorted(zip(judge, human), key=lambda p: p[0])
    xs = [p[0] for p in pairs]
    # blocks of [mean, weight]; pool adjacent violators of monotonicity
    blocks: list[list[float]] = []
    for _, y in pairs:
        blocks.append([float(y), 1.0])
        while len(blocks) >= 2 and blocks[-2][0] > blocks[-1][0]:
            m2, w2 = blocks.pop()
            m1, w1 = blocks.pop()
            blocks.append([(m1 * w1 + m2 * w2) / (w1 + w2), w1 + w2])
    fitted: list[float] = []
    for mean, weight in blocks:
        fitted.extend([mean] * int(weight))
    return list(zip(xs, fitted))


def apply_isotonic(model: list[tuple[float, float]], score: float) -> float:
    """Apply a fitted isotonic map to a new judge score (linear interp, clamped)."""
    if not model:
        return score
    xs = [m[0] for m in model]
    ys = [m[1] for m in model]
    if score <= xs[0]:
        return ys[0]
    if score >= xs[-1]:
        return ys[-1]
    for i in range(1, len(xs)):
        if score <= xs[i]:
            x0, x1, y0, y1 = xs[i - 1], xs[i], ys[i - 1], ys[i]
            if x1 == x0:
                return y1
            return y0 + (y1 - y0) * (score - x0) / (x1 - x0)
    return ys[-1]
