"""
Prompt-optimization loop — PRD §7.6 (Optimization Loop) / §15 (prompt optimization).

The evaluation platform is only half the story; the point of measuring is to
*improve*. This module closes the loop: given several candidate prompts that were
each evaluated on the same dataset, it ranks them by a primary quality metric,
applies sensible tie-breaks (cost, then latency), and reports how much the best
candidate beats the worst — turning a pile of runs into an actionable decision.

Pure logic only (no API, no DB) so it is deterministic and unit-testable. The
orchestration that actually creates prompts + launches runs lives in
scripts/optimize_prompt.py.
"""
from __future__ import annotations

from typing import Sequence


def rank_candidates(candidates: Sequence[dict], primary_metric: str,
                    higher_is_better: bool = True) -> dict:
    """
    Rank evaluated prompt candidates by `primary_metric`.

    Each candidate is a dict:
        {"label": str,
         "metrics": {metric_name: mean_score, ...},
         "cost_usd": float | None,
         "latency_ms": float | None}

    Ranking: by primary metric (direction per `higher_is_better`); ties broken by
    lower cost, then lower latency. Candidates missing the primary metric are
    excluded from ranking and surfaced under "skipped".

    Returns {primary_metric, higher_is_better, ranked, best, skipped, improvement}.
    """
    scored, skipped = [], []
    for c in candidates:
        if c.get("metrics", {}).get(primary_metric) is None:
            skipped.append(c.get("label"))
        else:
            scored.append(c)

    def sort_key(c: dict):
        primary = c["metrics"][primary_metric]
        # negate for "higher is better" so ascending sort puts best first
        primary_key = -primary if higher_is_better else primary
        cost = c.get("cost_usd")
        latency = c.get("latency_ms")
        # missing cost/latency should not win tie-breaks → treat as +inf
        return (primary_key,
                cost if cost is not None else float("inf"),
                latency if latency is not None else float("inf"))

    ranked = sorted(scored, key=sort_key)
    best = ranked[0] if ranked else None

    improvement = None
    if len(ranked) >= 2:
        top = ranked[0]["metrics"][primary_metric]
        bottom = ranked[-1]["metrics"][primary_metric]
        improvement = {
            "best_label": ranked[0]["label"],
            "worst_label": ranked[-1]["label"],
            "best_score": top,
            "worst_score": bottom,
            "absolute": abs(top - bottom),
            "relative_pct": (abs(top - bottom) / bottom * 100) if bottom else None,
        }

    return {
        "primary_metric": primary_metric,
        "higher_is_better": higher_is_better,
        "ranked": ranked,
        "best": best,
        "skipped": skipped,
        "improvement": improvement,
    }
