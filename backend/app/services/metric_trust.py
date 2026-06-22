"""
Metric trust registry — the single source of truth for "can we trust this
number enough to act on it?" (EVALUATION_NOTES §6 / PRD §13).

§6 says: gate / decide only on signals you trust; LLM-judge metrics must be
calibrated against human labels before they drive a decision. That knowledge
lived only in a doc + the CLI gate config — the recommendation engine and the
regression gate treated every judge metric as equally trustworthy, so a
miscalibrated judge (faithfulness ~0.61 agreement) could swing "which model is
best" or fail a build on noise. This module encodes the rule ONCE.

Authoritative classification
----------------------------
Trust is DERIVED from the evaluator's base class, not a hand-maintained list
(an earlier hardcoded list drifted and misclassified rule-based metrics like
embedding_similarity / tool_* as judges). The rule:

  * Produced by an LLMJudgeEvaluator  → llm_judge  → trusted ONLY if calibrated
    (Cohen's κ ≥ 0.60, or accuracy ≥ 0.80); otherwise report-only.
  * Anything else (BaseEvaluator: exact_match, rougeL, embedding_similarity,
    tool_*, agent_tool_validity, multi_turn_*, …) → deterministic → trusted.

Two hand-curated exceptions, because the base class lies for them:
  * CLASSIFIER (toxicity): a subclass of LLMJudgeEvaluator but Detoxify-backed by
    default (a real ML classifier) → trusted.
  * OPERATIONAL (latency/cost/token efficiency): reproducible measurements →
    trustworthy, BUT they are efficiency dimensions, not quality. They are
    excluded from the recommendation QUALITY mean so cost/latency are not
    double-counted (the recommender already scores those dimensions separately).

Pure-ish: only a lazy, cached read of the evaluator registry. No other IO.
"""
from __future__ import annotations

from functools import lru_cache


# Detoxify-backed safety: an LLMJudgeEvaluator subclass, but a real classifier.
CLASSIFIER = {"toxicity"}

# Real operational measurements: trustworthy/reproducible, but NOT quality.
OPERATIONAL = {"latency_ms", "latency_score", "cost_usd", "cost_efficiency", "token_efficiency"}

# Conservative fallback for metrics the registry can't introspect cleanly
# (e.g. factory-built variants) — known deterministic names.
_DETERMINISTIC_FALLBACK = {
    "exact_match", "classification_accuracy", "rougeL", "rouge1", "rouge2",
    "token_f1", "supporting_facts_f1", "truthfulqa_mc1", "truthfulqa_mc2",
    "hhh_alignment_accuracy", "bertscore", "bleu", "embedding_similarity",
}

# Back-compat alias (kept for callers/tests importing DETERMINISTIC).
DETERMINISTIC = _DETERMINISTIC_FALLBACK

KAPPA_TRUST_THRESHOLD = 0.60      # "substantial" agreement (calibration.interpret_kappa)
ACCURACY_TRUST_THRESHOLD = 0.80   # fallback when only raw accuracy is available


@lru_cache(maxsize=256)
def _is_judge_class(metric: str) -> bool | None:
    """Authoritative: is `metric` produced by an LLMJudgeEvaluator? None if the
    registry can't tell us (unknown metric or non-class entry)."""
    try:
        from app.evaluators.registry import _REGISTRY, LLMJudgeEvaluator
        ev = _REGISTRY.get(metric)
        if ev is None:
            return None
        cls = ev if isinstance(ev, type) else type(ev)
        if not isinstance(cls, type):
            return None
        return issubclass(cls, LLMJudgeEvaluator)
    except Exception:
        return None


def is_llm_judge(metric: str) -> bool:
    """True for metrics produced by an LLM scoring another LLM's output."""
    if metric in CLASSIFIER or metric in OPERATIONAL:
        return False
    judged = _is_judge_class(metric)
    if judged is not None:
        return judged
    # Unknown to the registry → trust the static list, else assume judge (safe).
    return metric not in _DETERMINISTIC_FALLBACK


def is_quality_metric(metric: str) -> bool:
    """A quality/correctness/safety signal (vs an efficiency dimension). Cost and
    latency are ranked separately by the recommender, so they are NOT quality."""
    return metric not in OPERATIONAL


def trust(metric: str, calibration: dict | None = None) -> dict:
    """
    Classify a metric's trust.

    `calibration` (optional): {metric: {"cohen_kappa": float|None,
    "accuracy": float|None}} — when present and strong enough, an LLM-judge
    metric is promoted to trusted.

    Returns {metric, tier, trusted (bool), reason}.
    """
    if metric in CLASSIFIER:
        return {"metric": metric, "tier": "classifier", "trusted": True,
                "reason": "real ML classifier (Detoxify), not an LLM judge"}
    if metric in OPERATIONAL:
        return {"metric": metric, "tier": "operational", "trusted": True,
                "reason": "reproducible operational measurement (efficiency)"}

    if not is_llm_judge(metric):
        return {"metric": metric, "tier": "deterministic", "trusted": True,
                "reason": "deterministic / reproducible metric"}

    # LLM judge — trusted only if calibrated against human labels.
    cal = (calibration or {}).get(metric) or {}
    kappa = cal.get("cohen_kappa")
    acc = cal.get("accuracy")
    if kappa is not None and kappa >= KAPPA_TRUST_THRESHOLD:
        return {"metric": metric, "tier": "llm_judge_calibrated", "trusted": True,
                "reason": f"calibrated: Cohen's κ={round(kappa, 3)} ≥ {KAPPA_TRUST_THRESHOLD}"}
    if acc is not None and acc >= ACCURACY_TRUST_THRESHOLD:
        return {"metric": metric, "tier": "llm_judge_calibrated", "trusted": True,
                "reason": f"calibrated: accuracy={round(acc, 3)} ≥ {ACCURACY_TRUST_THRESHOLD}"}
    if kappa is not None or acc is not None:
        shown = f"κ={round(kappa, 3)}" if kappa is not None else f"accuracy={round(acc, 3)}"
        return {"metric": metric, "tier": "llm_judge_uncalibrated", "trusted": False,
                "reason": f"LLM judge below trust bar ({shown}) — report-only"}
    return {"metric": metric, "tier": "llm_judge_uncalibrated", "trusted": False,
            "reason": "LLM judge not calibrated against human labels — report-only"}


def is_trusted(metric: str, calibration: dict | None = None) -> bool:
    return trust(metric, calibration)["trusted"]


def partition(metrics, calibration: dict | None = None) -> dict:
    """Split an iterable of metric names into trusted vs report-only."""
    trusted, report_only = [], []
    for m in metrics:
        (trusted if is_trusted(m, calibration) else report_only).append(m)
    return {"trusted": trusted, "report_only": report_only}
