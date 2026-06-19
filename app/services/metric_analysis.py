"""
Metric diagnostics — correlation/redundancy + judge length-bias (PRD §13 proper
experimental design).

Two AI-engineering checks that turn a pile of metric numbers into trustworthy
conclusions:

  * Redundancy — if two metrics correlate near-perfectly across samples, they are
    NOT independent dimensions; reporting both double-counts the same signal.
  * Length bias — if a judge metric correlates strongly with answer LENGTH, the
    judge is (partly) rewarding verbosity, not quality.

Pure functions (no DB/IO) → deterministic and unit-testable. Reuses the Pearson
implementation from the calibration service.
"""
from __future__ import annotations

from typing import Sequence

from app.services.calibration import pearson


def correlation_matrix(scores_by_metric: dict[str, list[float]]) -> dict[str, float]:
    """Pairwise Pearson r between metrics, aligned by sample index. Only pairs
    with ≥2 aligned samples and a defined correlation are returned. Keys are
    'metricA__metricB' (sorted)."""
    metrics = sorted(scores_by_metric)
    out: dict[str, float] = {}
    for i, m1 in enumerate(metrics):
        for m2 in metrics[i + 1:]:
            a, b = scores_by_metric[m1], scores_by_metric[m2]
            n = min(len(a), len(b))
            if n < 2:
                continue
            r = pearson(a[:n], b[:n])
            if r is not None:
                out[f"{m1}__{m2}"] = round(r, 4)
    return out


def redundant_pairs(matrix: dict[str, float], threshold: float = 0.9) -> list[dict]:
    """Metric pairs whose |correlation| ≥ threshold → effectively redundant."""
    pairs = []
    for key, r in matrix.items():
        if abs(r) >= threshold:
            m1, m2 = key.split("__", 1)
            pairs.append({"metrics": [m1, m2], "r": r})
    return sorted(pairs, key=lambda p: -abs(p["r"]))


def length_bias(scores: Sequence[float], lengths: Sequence[int],
                threshold: float = 0.5) -> dict:
    """Correlation of a metric's scores with answer length. A high positive r
    suggests the metric rewards verbosity rather than quality."""
    n = min(len(scores), len(lengths))
    r = pearson(list(scores)[:n], [float(x) for x in lengths][:n]) if n >= 2 else None
    return {
        "r": round(r, 4) if r is not None else None,
        "n": n,
        "biased": bool(r is not None and r >= threshold),
    }
