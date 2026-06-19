"""
Judge RE-calibration — fix a mis-scaled judge the right way, and prove it honestly.

This is the AI-engineering counterpart to calibrate_judge.py. It does NOT call the
LLM (it reads cached scores from data/calibration/judge_scores.json, produced by
calibrate_judge.py). It demonstrates three disciplines that separate an AI
engineer from a software engineer:

  1. TRAIN / TEST SPLIT
     We split the golden set. We may only *tune* on train and must *report* on a
     held-out test set we never touched. Tuning on the data you report = cheating.

  2. RECALIBRATION (isotonic / PAVA), not prompt-fiddling
     Diagnosis: high Spearman + low agreement => the judge RANKS well but is
     mis-scaled (e.g. a leniency floor: it never says 0.0). We learn a monotonic
     map judge->human on TRAIN and apply it to TEST. This corrects systematic
     bias without overfitting the prompt to 20 examples.

  3. UNCERTAINTY (bootstrap CI)
     With ~7 items per metric, a point kappa is noise. We report a 95% interval.
     A wide interval IS the result: "collect more labels before trusting this".

Run:
  $env:PYTHONPATH="."; python scripts/calibrate_judge.py     # produces the cache
  $env:PYTHONPATH="."; python scripts/recalibrate_judge.py   # this script
"""
from __future__ import annotations
import json
import random
import sys
from pathlib import Path

for s in (sys.stdout, sys.stderr):
    if hasattr(s, "reconfigure"):
        s.reconfigure(encoding="utf-8", errors="replace")

from app.services.calibration import (
    calibrate, bootstrap_ci, fit_isotonic, apply_isotonic,
)

CACHE = Path(__file__).resolve().parent.parent / "data" / "calibration" / "judge_scores.json"
SEED = 7
TEST_FRACTION = 0.4


def fmt(v, nd=3):
    return "—" if v is None else f"{v:.{nd}f}"


def ci_str(ci):
    if not ci or ci.get("lo") is None:
        return "[CI undefined — statistic unstable on resamples]"
    return f"point {fmt(ci['point'])}  95% CI [{fmt(ci['lo'])}, {fmt(ci['hi'])}]"


def stratified_split(items, test_fraction, seed):
    """Split per-metric so train and test both cover every metric."""
    rng = random.Random(seed)
    by_metric: dict[str, list[dict]] = {}
    for it in items:
        by_metric.setdefault(it["metric"], []).append(it)
    train, test = [], []
    for group in by_metric.values():
        g = group[:]
        rng.shuffle(g)
        k = max(1, round(len(g) * test_fraction))
        test += g[:k]
        train += g[k:]
    return train, test


def main():
    if not CACHE.exists():
        print(f"No cached scores at {CACHE}.")
        print("Run first:  python scripts/calibrate_judge.py")
        sys.exit(1)

    items = json.loads(CACHE.read_text(encoding="utf-8"))["items"]
    train, test = stratified_split(items, TEST_FRACTION, SEED)

    print("=" * 70)
    print("  JUDGE RE-CALIBRATION  (isotonic mapping, evaluated on held-out test)")
    print("=" * 70)
    print(f"  total={len(items)}   train={len(train)}   test={len(test)}   seed={SEED}")
    print(f"  Discipline: fit the map on TRAIN only; report on TEST only.\n")

    # 1) fit the monotonic judge->human map on TRAIN
    model = fit_isotonic([t["judge"] for t in train], [t["human"] for t in train])

    # 2) evaluate RAW vs RECALIBRATED on the held-out TEST set
    test_human = [t["human"] for t in test]
    test_judge_raw = [t["judge"] for t in test]
    test_judge_cal = [apply_isotonic(model, j) for j in test_judge_raw]

    raw = calibrate(test_human, test_judge_raw)
    cal = calibrate(test_human, test_judge_cal)

    print("  HELD-OUT TEST — before vs after recalibration")
    print(f"     {'metric':<16}{'RAW':>10}{'CALIBRATED':>14}")
    for key, label in [("mae", "MAE (lower=better)"), ("pearson", "Pearson r"),
                       ("spearman", "Spearman rho"), ("cohen_kappa", "Cohen kappa"),
                       ("agreement_rate", "Agreement ±0.2")]:
        print(f"     {label:<20}{fmt(raw[key]):>8}   ->  {fmt(cal[key]):>8}")
    print(f"     verdict: RAW={raw['kappa_interpretation']}  ->  CAL={cal['kappa_interpretation']}")
    print()

    # 3) uncertainty — bootstrap CI on the FULL set (more stable than test alone)
    full_human = [it["human"] for it in items]
    full_judge = [it["judge"] for it in items]
    print("  UNCERTAINTY (bootstrap 95% CI on full set — point estimates lie at small n)")
    print(f"     Pearson  : {ci_str(bootstrap_ci(full_human, full_judge, 'pearson'))}")
    print(f"     Spearman : {ci_str(bootstrap_ci(full_human, full_judge, 'spearman'))}")
    print(f"     Kappa    : {ci_str(bootstrap_ci(full_human, full_judge, 'kappa'))}")
    print()

    # 4) honest interpretation
    print("  READING THE RESULT (AI-engineer notes):")
    if cal["mae"] is not None and raw["mae"] is not None and cal["mae"] < raw["mae"]:
        print("   - Recalibration lowered MAE on UNSEEN data => the judge was mis-scaled,")
        print("     and a monotonic map fixes it without touching the prompt.")
    spr = raw["spearman"]
    if spr is not None and spr > 0.6 and (raw["cohen_kappa"] or 0) < spr:
        print("   - High Spearman but lower kappa = good ranking, wrong scale = the exact")
        print("     signature that recalibration (not prompt-fiddling) is the right tool.")
    print("   - Bootstrap intervals are WIDE at this n. The headline is not a number,")
    print("     it is: collect more human labels before declaring the judge trustworthy.")
    print("=" * 70)


if __name__ == "__main__":
    main()
