"""
Judge calibration API — PRD §13 (Evaluation Rigor) / §15 (LLM-as-judge improvements).

Exposes the calibration harness as a first-class platform feature, not just a
script. Given a set of human-labelled items (or the bundled golden set), it runs
the real LLM judge and reports how well the judge agrees with humans:
inter-rater statistics, bootstrap confidence intervals, and an isotonic
recalibration evaluated on a held-out split.

This is the evidence that the platform's faithfulness/relevance/safety numbers are
trustworthy — the difference between "the metric runs" and "the metric is valid".
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.middleware.auth import require_any_role
from app.config import get_settings
from app.evaluators.registry import get_evaluators
from app.services.calibration import (
    calibrate, bootstrap_ci, fit_isotonic, apply_isotonic,
)

router = APIRouter(prefix="/calibration", tags=["calibration"])

GOLDEN = Path(__file__).resolve().parents[2] / "data" / "calibration" / "judge_golden.json"


class CalibrationItem(BaseModel):
    metric: str = Field(..., description="Judge metric to calibrate, e.g. faithfulness")
    prediction: str
    human_score: float = Field(..., ge=0.0, le=1.0, description="Expert label 0–1")
    context: dict = Field(default_factory=dict)
    reference: str | None = None


class CalibrationRequest(BaseModel):
    items: list[CalibrationItem] | None = Field(
        None, description="Human-labelled items. Omit to use the bundled golden set.")
    tolerance: float = Field(0.2, ge=0.0, le=1.0)
    test_fraction: float = Field(0.4, gt=0.0, lt=1.0,
                                 description="Held-out fraction for recalibration eval.")
    seed: int = 7


def _load_golden() -> list[CalibrationItem]:
    data = json.loads(GOLDEN.read_text(encoding="utf-8"))
    return [CalibrationItem(**it) for it in data["items"]]


async def _score(item: CalibrationItem) -> float | None:
    evs = get_evaluators([{"metric": item.metric}])
    if not evs:
        raise ValueError(f"unknown metric: {item.metric}")
    score, _reasoning, _raw = await evs[0].evaluate(item.prediction, item.reference, item.context)
    # The judge returns None when it cannot score (e.g. parse failure or the free
    # judge API is rate-limited). Propagate None — the caller excludes it instead
    # of crashing on float(None). Never fabricate a score.
    return float(score) if score is not None else None


def _stratified_split(records: list[dict], test_fraction: float, seed: int):
    import random
    rng = random.Random(seed)
    by_metric: dict[str, list[dict]] = {}
    for r in records:
        by_metric.setdefault(r["metric"], []).append(r)
    train, test = [], []
    for group in by_metric.values():
        g = group[:]
        rng.shuffle(g)
        k = max(1, round(len(g) * test_fraction))
        test += g[:k]
        train += g[k:]
    return train, test


@router.post("/run", dependencies=[Depends(require_any_role)])
async def run_calibration(body: CalibrationRequest):
    """
    Run the LLM judge over labelled items and report agreement with humans.

    NOTE: this calls the judge once per item (network + token cost). The bundled
    golden set is ~21 items. Use `mock` provider for a zero-cost dry run.
    """
    s = get_settings()
    provider = getattr(s, "llm_judge_provider", "groq")
    items = body.items or _load_golden()

    # run judge, collecting per-metric (human, judge) records.
    # Items the judge could not score (NULL — e.g. rate-limited) are EXCLUDED,
    # not counted as a fake score, matching the platform's no-fake-values rule.
    # Score concurrently (bounded) so ~21 judge calls don't run end-to-end and
    # blow the client read timeout. Concurrency is capped to stay polite to the
    # free-tier judge API; NULLs (rate-limited / unparseable) are still excluded.
    sem = asyncio.Semaphore(4)

    async def _bounded(it):
        async with sem:
            try:
                return it, await _score(it)
            except Exception:
                return it, None

    scored = await asyncio.gather(*[_bounded(it) for it in items])
    records: list[dict] = []
    skipped = 0
    for it, j in scored:
        if j is None:
            skipped += 1
            continue
        records.append({"metric": it.metric, "human": it.human_score, "judge": j})

    if not records:
        return {
            "provider": provider, "n": 0, "skipped": skipped,
            "error": "No items could be scored — the judge returned NULL for all of them "
                     "(commonly the free-tier judge is rate-limited). Try again later, "
                     "reduce the item count, or use the mock provider.",
        }

    per_metric: dict[str, dict] = {}
    by_metric: dict[str, list[dict]] = {}
    for r in records:
        by_metric.setdefault(r["metric"], []).append(r)
    all_h, all_j = [], []
    for metric, group in by_metric.items():
        h = [g["human"] for g in group]
        j = [g["judge"] for g in group]
        per_metric[metric] = calibrate(h, j, tolerance=body.tolerance)
        all_h += h
        all_j += j

    overall = calibrate(all_h, all_j, tolerance=body.tolerance)
    overall["bootstrap_95ci"] = {
        stat: bootstrap_ci(all_h, all_j, stat, seed=body.seed)
        for stat in ("pearson", "spearman", "kappa")
    }

    # isotonic recalibration evaluated on a held-out split
    recalibration = None
    train, test = _stratified_split(records, body.test_fraction, body.seed)
    if train and test:
        model = fit_isotonic([t["judge"] for t in train], [t["human"] for t in train])
        th = [t["human"] for t in test]
        raw = calibrate(th, [t["judge"] for t in test], tolerance=body.tolerance)
        cal = calibrate(th, [apply_isotonic(model, t["judge"]) for t in test], tolerance=body.tolerance)
        recalibration = {
            "train_size": len(train), "test_size": len(test),
            "raw": {k: raw[k] for k in ("mae", "pearson", "spearman", "cohen_kappa", "agreement_rate")},
            "calibrated": {k: cal[k] for k in ("mae", "pearson", "spearman", "cohen_kappa", "agreement_rate")},
        }

    kappa = overall["cohen_kappa"]
    verdict = ("trustworthy" if (kappa or 0) >= 0.6
               else "usable_with_caution" if (kappa or 0) >= 0.4
               else "not_trustworthy")

    return {
        "provider": provider,
        "n": len(records),
        "skipped": skipped,
        "per_metric": per_metric,
        "overall": overall,
        "recalibration": recalibration,
        "verdict": verdict,
    }
