"""
Repeated judge-calibration study — the HONEST way to report judge reliability.

A single-run kappa on n~50 is too noisy to quote (we learned this the hard way).
This runs the FULL golden set REPEATS times against the live judge, reports
kappa/Pearson/agreement as mean ± sd across runs (exposing run-to-run variance),
and a bootstrap 95% CI on the pooled (human, judge) pairs.

Rate-limit friendly: spaces calls + backs off on HTTP 429. Calls the judge
directly (not evaluate()) so a transient 429 never silently becomes a fake 0.5.

  $env:PYTHONPATH="."; python scripts/calibration_study.py
"""
from __future__ import annotations
import asyncio, json, os, sys
from pathlib import Path
from statistics import fmean, pstdev

for s in (sys.stdout, sys.stderr):
    if hasattr(s, "reconfigure"):
        s.reconfigure(encoding="utf-8", errors="replace")

from app.config import get_settings
from app.evaluators.registry import get_evaluators, call_judge_provider, _extract_score
from app.services.calibration import calibrate, bootstrap_ci

GOLDEN = Path(__file__).resolve().parent.parent / "data" / "calibration" / "judge_golden.json"
REPEATS = 3
CALL_DELAY_S = 2.0          # ~27 req/min, under Groq free-tier RPM


async def judge_score(item, s):
    ev = get_evaluators([{"metric": item["metric"]}])[0]
    sys_p, usr_p = ev.system_prompt, ev._build_user_prompt(
        item["prediction"], item.get("reference"), item.get("context", {}))
    provider = getattr(s, "llm_judge_provider", "groq")
    for attempt in range(6):
        try:
            await asyncio.sleep(CALL_DELAY_S)
            text = await call_judge_provider(provider, sys_p, usr_p, s, os,
                                             s.llm_judge_model, metric_name=item["metric"])
            return _extract_score(text or "")   # None = genuine parse failure (excluded)
        except Exception as e:
            if "429" in str(e) and attempt < 5:
                await asyncio.sleep(10 * (attempt + 1))
                continue
            raise


def fmt(v, nd=3):
    return "—" if v is None else f"{v:.{nd}f}"


async def main():
    s = get_settings()
    items = json.loads(GOLDEN.read_text(encoding="utf-8"))["items"]
    print("=" * 66)
    print(f"  REPEATED CALIBRATION STUDY — n={len(items)}, repeats={REPEATS}, judge={s.llm_judge_model}")
    print("=" * 66)

    per_run = []          # list of dicts: kappa/pearson/agreement per run
    pooled_h, pooled_j = [], []
    total_failures = 0
    for r in range(REPEATS):
        h, j, fails = [], [], 0
        for it in items:
            sc = await judge_score(it, s)
            if sc is None:
                fails += 1
                continue
            h.append(it["human_score"]); j.append(sc)
        rep = calibrate(h, j)
        per_run.append(rep)
        pooled_h += h; pooled_j += j
        total_failures += fails
        print(f"  run {r+1}: kappa={fmt(rep['cohen_kappa'])} pearson={fmt(rep['pearson'])} "
              f"agree={fmt(rep['agreement_rate'],2)} (n={rep['n']}, parse_fail={fails})")

    def ms(key):
        vals = [pr[key] for pr in per_run if pr[key] is not None]
        return (fmean(vals), pstdev(vals) if len(vals) > 1 else 0.0) if vals else (None, 0.0)

    print("\n  ACROSS RUNS (mean ± sd):")
    for key, label in [("cohen_kappa", "Cohen kappa"), ("pearson", "Pearson r"),
                       ("agreement_rate", "Agreement ±0.2"), ("mae", "MAE")]:
        m, sd = ms(key)
        print(f"     {label:<16}: {fmt(m)} ± {fmt(sd)}")

    print("\n  POOLED bootstrap 95% CI (all runs together):")
    for stat in ("kappa", "pearson", "spearman"):
        ci = bootstrap_ci(pooled_h, pooled_j, stat, seed=0)
        if ci and ci.get("lo") is not None:
            print(f"     {stat:<9}: point {fmt(ci['point'])}  95% CI [{fmt(ci['lo'])}, {fmt(ci['hi'])}]")
    print(f"\n  parse failures total: {total_failures} / {len(items)*REPEATS}")
    print("  HONEST READ: quote kappa as the mean ± sd above (not any single run);")
    print("  the CI width is the real uncertainty at this sample size.")
    print("=" * 66)


if __name__ == "__main__":
    asyncio.run(main())
