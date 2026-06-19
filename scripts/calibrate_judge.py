"""
Judge calibration runner — does the LLM-as-judge agree with human experts?

Loads the human-labelled golden set (data/calibration/judge_golden.json), runs the
ACTUAL LLM judge on every item, and reports inter-rater agreement statistics
per metric and overall.

Why this matters (AI-engineering rigor, PRD §13 + §15):
  Every faithfulness / relevance / safety number the platform reports comes from
  an LLM judge. If that judge does not track human judgement, the numbers are
  decoration. This script produces the evidence that they are trustworthy —
  Cohen's kappa, correlation, MAE, and a confusion matrix.

Run (no DB, no API server needed):
  $env:PYTHONPATH="."; python scripts/calibrate_judge.py

Provider: set GROQ_API_KEY (or ANTHROPIC/OPENAI) in .env for a REAL judge.
Without a key the judge runs in 'mock' mode (returns 0.5 for everything) — you
will literally see the calibration FAIL, which is the correct, honest result for
an uncalibrated judge.
"""
from __future__ import annotations
import asyncio
import json
import sys
from pathlib import Path

for s in (sys.stdout, sys.stderr):
    if hasattr(s, "reconfigure"):
        s.reconfigure(encoding="utf-8", errors="replace")

from app.evaluators.registry import get_evaluators
from app.services.calibration import calibrate
from app.config import get_settings

GOLDEN = Path(__file__).resolve().parent.parent / "data" / "calibration" / "judge_golden.json"


def fmt(v, nd=3):
    return "—" if v is None else f"{v:.{nd}f}"


CALL_DELAY_S = 2.0   # space calls to stay under the free-tier rate limit (429)


async def score_item(item: dict) -> tuple[float, bool]:
    """Run the real judge and return (score, failed). Retries on judge_error
    (e.g. rate-limit 429) with backoff so transient API failures don't masquerade
    as a 0.5. Only a genuine parse failure (or giving up) counts as failed and is
    excluded by the caller — consistent with the analytics aggregation and
    calibration_study.py, so kappa reflects only items the judge actually scored."""
    evaluators = get_evaluators([{"metric": item["metric"]}])
    if not evaluators:
        raise RuntimeError(f"unknown metric: {item['metric']}")
    score, raw = None, {}
    for attempt in range(6):
        await asyncio.sleep(CALL_DELAY_S)
        score, _reasoning, raw = await evaluators[0].evaluate(
            item["prediction"], item.get("reference"), item.get("context", {})
        )
        if raw.get("judge_error"):                 # API/network/rate-limit → retry
            await asyncio.sleep(10 * (attempt + 1))
            continue
        failed = bool(raw.get("score_parse_failed")) or score is None
        return (float(score) if score is not None else 0.0), failed
    return 0.0, True                               # gave up → exclude (no fake score)


async def main():
    s = get_settings()
    provider = getattr(s, "llm_judge_provider", "groq")
    has_key = bool(getattr(s, "groq_api_key", "") or getattr(s, "anthropic_api_key", "")
                   or getattr(s, "openai_api_key", ""))

    print("=" * 66)
    print("  JUDGE CALIBRATION — does the LLM judge agree with humans?")
    print("=" * 66)
    print(f"  Provider: {provider}" + ("" if has_key or provider == "mock"
                                       else "  [no API key -> falling back to MOCK]"))
    if provider == "mock" or not has_key:
        print("  WARNING: mock judge returns 0.5 for everything. Expect POOR")
        print("           calibration — set GROQ_API_KEY in .env for a real test.")
    print()

    data = json.loads(GOLDEN.read_text(encoding="utf-8"))
    items = data["items"]

    # group by metric, preserving order
    by_metric: dict[str, list[dict]] = {}
    for it in items:
        by_metric.setdefault(it["metric"], []).append(it)

    all_human: list[float] = []
    all_judge: list[float] = []
    cache: list[dict] = []  # decouple expensive judge inference from cheap analysis
    total_failed = 0

    for metric, group in by_metric.items():
        human: list[float] = []
        judge: list[float] = []
        failed = 0
        for g in group:
            sc, parse_failed = await score_item(g)
            if parse_failed:        # judge emitted no readable score → exclude, don't fake a 0.5
                failed += 1
                continue
            human.append(g["human_score"])
            judge.append(sc)
            cache.append({"metric": metric, "human": g["human_score"], "judge": sc,
                          "prediction": g["prediction"]})
        all_human += human
        all_judge += judge
        total_failed += failed

        rep = calibrate(human, judge)
        print(f"── {metric}  (n={rep['n']}, parse_fail={failed}) " + "─" * (36 - len(metric)))
        print(f"     Pearson r        : {fmt(rep['pearson'])}")
        print(f"     Spearman rho      : {fmt(rep['spearman'])}")
        print(f"     MAE               : {fmt(rep['mae'])}")
        print(f"     Cohen's kappa     : {fmt(rep['cohen_kappa'])}  ({rep['kappa_interpretation']})")
        print(f"     Agreement ±{rep['tolerance']}    : {fmt(rep['agreement_rate'], 2)}")
        print("     per-item  human | judge | Δ")
        for g, h, j in zip(group, human, judge):
            flag = "" if abs(h - j) <= rep["tolerance"] else "   <-- disagree"
            print(f"        {h:>4.2f}  | {j:>4.2f} | {abs(h-j):>4.2f}{flag}")
        print()

    overall = calibrate(all_human, all_judge)
    print("=" * 66)
    print(f"  OVERALL  (n={overall['n']}, excluded parse-failures={total_failed})")
    print(f"     Pearson r     : {fmt(overall['pearson'])}")
    print(f"     Spearman rho  : {fmt(overall['spearman'])}")
    print(f"     MAE           : {fmt(overall['mae'])}")
    print(f"     Cohen's kappa : {fmt(overall['cohen_kappa'])}  ({overall['kappa_interpretation']})")
    print(f"     Agreement ±{overall['tolerance']}: {fmt(overall['agreement_rate'], 2)}")
    print()
    print("  Confusion matrix (rows = human, cols = judge):")
    labels = overall["labels"]
    cm = overall["confusion_matrix"]
    print("            " + "".join(f"{l:>9}" for l in labels))
    for h in labels:
        print(f"     {h:>7} " + "".join(f"{cm[h][j]:>9}" for j in labels))
    print()

    # honest verdict
    kappa = overall["cohen_kappa"]
    if kappa is None:
        verdict = "UNDEFINED — not enough signal (judge may be constant)."
    elif kappa >= 0.6:
        verdict = "TRUSTWORTHY — judge tracks humans (substantial+ agreement)."
    elif kappa >= 0.4:
        verdict = "USABLE WITH CAUTION — moderate agreement; review prompts."
    else:
        verdict = "NOT TRUSTWORTHY — judge disagrees with humans. Fix before relying on it."
    print(f"  VERDICT: {verdict}")
    print("=" * 66)

    # cache scores so recalibrate_judge.py can iterate offline (no API calls)
    scores_path = GOLDEN.parent / "judge_scores.json"
    scores_path.write_text(json.dumps({"items": cache}, indent=2), encoding="utf-8")
    print(f"  Cached {len(cache)} judge scores -> {scores_path.name}")
    print("  Next (offline analysis): python scripts/recalibrate_judge.py")


if __name__ == "__main__":
    asyncio.run(main())
