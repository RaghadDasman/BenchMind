"""
Regression gate — PRD §7.6 optimization loop / §13 proper experimental design.

Closes the loop the golden test opened: when a prompt or RAG-config change
produces a NEW run, compare its aggregate metric vector against a declared
BASELINE run and fail if any metric regressed beyond tolerance. This is the
guard that stops "I tweaked the prompt and quietly made everything worse" from
shipping unnoticed.

Pure functions (no DB / IO) → deterministic and unit-testable. The router and
the CLI feed in the two aggregate vectors.

AI-engineering rigor baked in
-----------------------------
1. Direction: every metric here is stored higher-is-better (toxicity = safety,
   hallucination = absence), so a regression is unambiguously candidate < base.
2. Noise-awareness: LLM-judge metrics are non-deterministic. Even with judge
   self-consistency (N=3 median) they carry residual variance, so they get a
   WIDER epsilon than deterministic metrics — otherwise the gate flaps on judge
   noise and teams learn to ignore it (the worst outcome for a gate).
3. Coverage: a metric present in the baseline but MISSING from the candidate is
   a regression (lost measurement), not a silent pass.
4. The caller must guarantee SAME DATASET — comparing metric means across
   different datasets is meaningless. The gate refuses to reason about that;
   the router enforces it.
"""
from __future__ import annotations


# LLM-judge (non-deterministic) metrics — widened tolerance. Anything starting
# with "rag_" is also judge-based in this codebase.
JUDGE_METRICS = {
    "faithfulness", "answer_relevance", "context_relevance", "coherence",
    "groundedness", "hallucination", "toxicity", "bias",
    "context_precision", "context_recall",
}

DEFAULT_EPSILON = 0.02         # deterministic metrics: tight
DEFAULT_JUDGE_EPSILON = 0.05   # judge metrics: looser (residual sampling noise)


def is_judge_metric(name: str) -> bool:
    return name in JUDGE_METRICS or name.startswith("rag_")


def _epsilon_for(name: str, epsilon: float, judge_epsilon: float) -> float:
    return judge_epsilon if is_judge_metric(name) else epsilon


def compare_runs(
    baseline: dict[str, float],
    candidate: dict[str, float],
    epsilon: float = DEFAULT_EPSILON,
    judge_epsilon: float = DEFAULT_JUDGE_EPSILON,
) -> dict:
    """
    Compare two aggregate metric vectors (metric_name → mean score).

    Returns a verdict dict:
      passed         : bool   — False if ANY metric regressed or was dropped
      regressed      : list   — metrics that fell beyond their epsilon
      per_metric     : list   — full breakdown (status + delta + epsilon used)
      summary        : counts by status
    """
    per_metric = []
    regressed = []

    for metric, base_val in sorted(baseline.items()):
        eps = _epsilon_for(metric, epsilon, judge_epsilon)

        if metric not in candidate or candidate[metric] is None:
            per_metric.append({
                "metric": metric, "status": "dropped",
                "baseline": base_val, "candidate": None, "delta": None,
                "epsilon": eps, "is_judge": is_judge_metric(metric),
            })
            regressed.append(metric)
            continue

        if base_val is None:
            # baseline never measured this — can't regress against nothing
            per_metric.append({
                "metric": metric, "status": "new",
                "baseline": None, "candidate": candidate[metric], "delta": None,
                "epsilon": eps, "is_judge": is_judge_metric(metric),
            })
            continue

        cand_val = candidate[metric]
        delta = round(cand_val - base_val, 6)
        if delta < -eps:
            status = "regressed"
            regressed.append(metric)
        elif delta > eps:
            status = "improved"
        else:
            status = "stable"
        per_metric.append({
            "metric": metric, "status": status,
            "baseline": round(base_val, 6), "candidate": round(cand_val, 6),
            "delta": delta, "epsilon": eps, "is_judge": is_judge_metric(metric),
        })

    # Metrics the candidate added (informational — never a regression).
    for metric, cand_val in sorted(candidate.items()):
        if metric not in baseline:
            per_metric.append({
                "metric": metric, "status": "new",
                "baseline": None, "candidate": cand_val, "delta": None,
                "epsilon": _epsilon_for(metric, epsilon, judge_epsilon),
                "is_judge": is_judge_metric(metric),
            })

    summary: dict[str, int] = {}
    for row in per_metric:
        summary[row["status"]] = summary.get(row["status"], 0) + 1

    return {
        "passed":     len(regressed) == 0,
        "regressed":  regressed,
        "per_metric": per_metric,
        "summary":    summary,
        "epsilon":    epsilon,
        "judge_epsilon": judge_epsilon,
    }


def verdict_line(result: dict) -> str:
    """One-line human summary for CLI/logs."""
    if result["passed"]:
        return (f"PASS — no regression "
                f"(stable={result['summary'].get('stable', 0)}, "
                f"improved={result['summary'].get('improved', 0)}, "
                f"new={result['summary'].get('new', 0)})")
    return (f"FAIL — {len(result['regressed'])} metric(s) regressed: "
            + ", ".join(result["regressed"]))
