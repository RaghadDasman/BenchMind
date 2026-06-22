"""
Best-config recommendation — PRD §2 ("Which model / prompt / RAG configuration
performs best?") + §13 Reporting Quality ("Actionable conclusions",
"Trade-off analysis (cost vs quality)").

Turns a raw multi-run comparison table into a single *actionable* answer: which
run to ship, and *why*, balancing quality against cost and latency.

Pure functions (no DB / no IO) → deterministic and unit-testable. The router
feeds in the same rows produced by the comparison endpoint.

Scoring model
-------------
Every metric stored in `metric_scores` is already normalised so HIGHER = BETTER
(toxicity is a safety score, hallucination is "absence of hallucination", etc.),
so the quality dimension is simply the mean of a run's available metrics — no
inversion needed.

For each run we compute three sub-scores in [0, 1]:
  * quality  — mean of available quality metrics (higher = better, used as-is)
  * cost     — RATIO-normalised (cheapest / value): cheapest run → 1.0, 2× → 0.5
  * latency  — RATIO-normalised (fastest / value):  fastest run → 1.0, 2× → 0.5

Cost and latency are ratio quantities with a true zero, so we normalise by ratio
to the best run rather than min-max. Min-max would blow a trivial $0.01 gap up
into a full 0→1 swing and let it wipe out a real quality lead; ratio scaling
stays proportional to how much more a run actually costs.

The overall score is a weighted sum. Weights default to quality-first
(0.6 / 0.2 / 0.2) and are renormalised over only the dimensions that are
actually available, so a missing dimension never silently drags a run down. A
run with NO quality metric at all is left unscored (overall = None) — we will
not crown a "best" model we have no quality evidence for.
"""
from __future__ import annotations

from typing import Sequence

from app.services.metric_trust import is_trusted, is_quality_metric, partition


DEFAULT_WEIGHTS = {"quality": 0.6, "cost": 0.2, "latency": 0.2}


def _mean(values: Sequence[float]) -> float | None:
    nums = [float(v) for v in values if isinstance(v, (int, float))]
    return sum(nums) / len(nums) if nums else None


def _quality_score(metrics: dict, calibration: dict | None = None) -> float | None:
    """Mean of a run's TRUSTED quality metrics (all higher-is-better).

    Uncalibrated LLM-judge metrics are excluded — we will not crown "best model"
    on a number we cannot vouch for (EVALUATION_NOTES §6). If a run has ONLY
    untrusted metrics, quality is None and the run is left unrecommendable.
    """
    if not metrics:
        return None
    # Trusted AND a quality signal — operational efficiency metrics are excluded
    # so cost/latency are not double-counted into quality (ranked separately).
    trusted_vals = [v for k, v in metrics.items()
                    if is_trusted(k, calibration) and is_quality_metric(k)]
    return _mean(trusted_vals) if trusted_vals else None


def _inverted_ratio(values: list[float | None]) -> list[float | None]:
    """Ratio-normalise so the SMALLEST input → 1.0 (best): score = best / value.

    Used for cost and latency (lower is better). A run that costs twice the
    cheapest scores 0.5 — proportional to the real gap, unlike min-max which
    over-reacts to near-ties. Runs with a missing value get None (excluded from
    that dimension). A best value of 0 (free / instant) makes every run 1.0.
    """
    present = [v for v in values if isinstance(v, (int, float))]
    if not present:
        return [None] * len(values)
    best = min(present)
    out: list[float | None] = []
    for v in values:
        if not isinstance(v, (int, float)):
            out.append(None)
        elif v <= 0 or best <= 0:
            out.append(1.0)          # free/instant → no penalty
        else:
            out.append(round(best / v, 4))
    return out


def _weighted_overall(sub: dict[str, float | None], weights: dict[str, float]) -> float | None:
    """Weighted sum over only the available sub-scores, renormalising weights."""
    num = 0.0
    wsum = 0.0
    for dim, w in weights.items():
        s = sub.get(dim)
        if isinstance(s, (int, float)) and w > 0:
            num += w * s
            wsum += w
    return round(num / wsum, 4) if wsum > 0 else None


def _normalise_weights(weights: dict[str, float] | None) -> dict[str, float]:
    w = dict(DEFAULT_WEIGHTS if weights is None else weights)
    w = {k: max(0.0, float(v)) for k, v in w.items() if k in DEFAULT_WEIGHTS}
    total = sum(w.values())
    if total <= 0:
        return dict(DEFAULT_WEIGHTS)
    return {k: round(v / total, 4) for k, v in w.items()}


def _argbest(rows: list[dict], key, *, smallest: bool = False) -> dict | None:
    """Pick the row optimising `key`, skipping rows where it's missing."""
    candidates = [r for r in rows if isinstance(key(r), (int, float))]
    if not candidates:
        return None
    return (min if smallest else max)(candidates, key=key)


def recommend(rows: list[dict], weights: dict[str, float] | None = None,
              calibration: dict | None = None) -> dict:
    """
    Rank compared runs and return the recommended one with a trade-off rationale.

    Parameters
    ----------
    rows : the per-run dicts from the comparison endpoint. Each needs at least
           `run_id`, `model_name`, `metrics` (dict), `total_cost_usd`,
           `mean_latency_ms`, and optionally `error_rate`.
    weights : optional {quality, cost, latency} importance, auto-normalised.
    calibration : optional {metric: {cohen_kappa/accuracy}} to promote a judge
           metric to trusted. Quality is computed from TRUSTED metrics only — an
           uncalibrated LLM judge never decides "which model is best".

    Returns
    -------
    dict with the recommended run, every run's scored breakdown, per-dimension
    winners, a human-readable rationale, and the trusted/report-only metric split.
    """
    w = _normalise_weights(weights)
    if not rows:
        return {"recommended": None, "ranking": [], "weights": w,
                "rationale": "No runs to compare."}

    all_metric_names = {k for r in rows for k in (r.get("metrics") or {})}
    split = partition(all_metric_names, calibration)
    # Quality ranking uses trusted AND quality-type metrics (operational excluded).
    quality_used = sorted(m for m in split["trusted"] if is_quality_metric(m))

    costs     = [r.get("total_cost_usd")   for r in rows]
    latencies = [r.get("mean_latency_ms")  for r in rows]
    cost_scores    = _inverted_ratio(costs)
    latency_scores = _inverted_ratio(latencies)

    scored: list[dict] = []
    for r, cs, ls in zip(rows, cost_scores, latency_scores):
        q = _quality_score(r.get("metrics") or {}, calibration)
        # Quality is mandatory: without it we cannot vouch a run is "best".
        sub = {"quality": q, "cost": cs, "latency": ls}
        overall = _weighted_overall(sub, w) if q is not None else None
        scored.append({
            "run_id":          r.get("run_id"),
            "model_name":      r.get("model_name"),
            "provider":        r.get("provider"),
            "quality_score":   round(q, 4) if q is not None else None,
            "cost_score":      cs,
            "latency_score":   ls,
            "total_cost_usd":  r.get("total_cost_usd"),
            "mean_latency_ms": r.get("mean_latency_ms"),
            "error_rate":      r.get("error_rate"),
            "overall_score":   overall,
            "metrics":         r.get("metrics") or {},
        })

    ranked = sorted(
        scored,
        key=lambda s: (s["overall_score"] is not None, s["overall_score"] or 0.0),
        reverse=True,
    )
    winner = ranked[0] if ranked[0]["overall_score"] is not None else None

    # Per-dimension champions — feed the trade-off narrative.
    best_quality = _argbest(scored, lambda s: s["quality_score"])
    cheapest     = _argbest(scored, lambda s: s["total_cost_usd"], smallest=True)
    fastest      = _argbest(scored, lambda s: s["mean_latency_ms"], smallest=True)
    most_reliable = _argbest(scored, lambda s: -(s["error_rate"] or 0.0)) \
        if any(isinstance(s["error_rate"], (int, float)) for s in scored) else None

    dimension_winners = {
        "best_quality":  _slim(best_quality),
        "cheapest":      _slim(cheapest),
        "fastest":       _slim(fastest),
        "most_reliable": _slim(most_reliable),
    }

    rationale = _build_rationale(winner, best_quality, cheapest, fastest, w, len(rows))
    if split["report_only"]:
        rationale += (f" Quality excludes uncalibrated judge metric(s) "
                      f"({', '.join(sorted(split['report_only']))}) — reported but "
                      f"not used to pick the winner (EVALUATION_NOTES §6).")

    return {
        "recommended":       winner,
        "ranking":           ranked,
        "weights":           w,
        "dimension_winners": dimension_winners,
        "quality_metrics_used":     quality_used,
        "report_only_metrics":      sorted(split["report_only"]),
        "rationale":         rationale,
    }


def _slim(row: dict | None) -> dict | None:
    if not row:
        return None
    return {
        "run_id":          row["run_id"],
        "model_name":      row["model_name"],
        "quality_score":   row.get("quality_score"),
        "total_cost_usd":  row.get("total_cost_usd"),
        "mean_latency_ms": row.get("mean_latency_ms"),
    }


def _fmt(v, suffix: str = "") -> str:
    return f"{v}{suffix}" if isinstance(v, (int, float)) else "—"


def _build_rationale(winner, best_quality, cheapest, fastest,
                     weights: dict, n_runs: int) -> str:
    """A plain-language, actionable conclusion (PRD §13)."""
    if not winner:
        return ("Runs have no scored quality metrics yet, so no model can be "
                "recommended. Run an evaluation with at least one quality metric "
                "first.")

    wname = winner["model_name"] or winner["run_id"][:8]
    parts = [
        f"Recommended: **{wname}** — best overall score "
        f"({_fmt(winner['overall_score'])}) across {n_runs} runs, weighting "
        f"quality {int(weights['quality']*100)}% / cost {int(weights['cost']*100)}% "
        f"/ latency {int(weights['latency']*100)}%."
    ]

    # Did the winner also top quality, or is it a deliberate trade-off?
    if best_quality and best_quality["run_id"] != winner["run_id"]:
        bq = best_quality["model_name"] or best_quality["run_id"][:8]
        parts.append(
            f"It is NOT the highest-quality run ({bq} leads on quality at "
            f"{_fmt(best_quality['quality_score'])} vs {_fmt(winner['quality_score'])}), "
            f"but wins on the cost/latency trade-off."
        )
    else:
        parts.append(
            f"It also leads on raw quality ({_fmt(winner['quality_score'])})."
        )

    # Cost / latency context.
    if cheapest and cheapest["run_id"] == winner["run_id"]:
        parts.append("It is also the cheapest option.")
    elif cheapest:
        cname = cheapest["model_name"] or cheapest["run_id"][:8]
        parts.append(
            f"If budget dominates, {cname} is cheapest "
            f"(${_fmt(cheapest['total_cost_usd'])} vs ${_fmt(winner['total_cost_usd'])})."
        )
    if fastest and fastest["run_id"] != winner["run_id"]:
        fname = fastest["model_name"] or fastest["run_id"][:8]
        parts.append(
            f"If latency dominates, {fname} is fastest "
            f"({_fmt(fastest['mean_latency_ms'], ' ms')})."
        )

    return " ".join(parts)
