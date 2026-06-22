"""
Calibrate the faithfulness judge on INDEPENDENT human-labelled data (HaluEval).

Runs the real 70B judge over data/calibration/halueval_faithfulness.json (labels
from a published benchmark, not self-authored), then reports honest agreement:
accuracy (binary faithful/not), Pearson, MAE, Cohen's kappa, and a bootstrap 95%
CI on accuracy. Per-task breakdown too. Calls are paced + retried to stay under
the Groq free-tier rate limit.

  $env:PYTHONPATH="."; python scripts/calibrate_faithfulness_independent.py
Env: SAMPLE (default all), DELAY (default 2.0s).
"""
from __future__ import annotations
import asyncio, json, os, random
from pathlib import Path
from statistics import fmean

from app.evaluators.registry import FaithfulnessEvaluator
from app.services import calibration as cal

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "calibration" / "halueval_faithfulness.json"
JUDGE = "llama-3.3-70b-versatile"
DELAY = float(os.getenv("DELAY", "2.0"))


async def judge_one(ev, item):
    for attempt in range(2):
        try:
            s, _, raw = await ev.evaluate(item["prediction"], None, item["context"])
            if s is not None:
                return s
        except Exception:
            pass
        await asyncio.sleep(DELAY * 2)
    return None


async def main():
    items = json.loads(DATA.read_text(encoding="utf-8"))
    if os.getenv("SAMPLE"):
        items = items[: int(os.getenv("SAMPLE"))]
    ev = FaithfulnessEvaluator(judge_model=JUDGE)
    print(f"Calibrating faithfulness judge ({JUDGE}) on {len(items)} HaluEval items...\n")

    human, judge, tasks = [], [], []
    done = 0
    for it in items:
        await asyncio.sleep(DELAY)
        s = await judge_one(ev, it)
        if s is None:
            continue
        human.append(it["human_score"]); judge.append(s); tasks.append(it["context"].get("task", "?"))
        done += 1
        if done % 10 == 0:
            print(f"  scored {done}/{len(items)} ...")

    n = len(human)
    # binary classification accuracy (faithful >= 0.5)
    correct = [(j >= 0.5) == (h >= 0.5) for h, j in zip(human, judge)]
    acc = fmean(correct)
    # seeded bootstrap CI on accuracy
    rnd = random.Random(7); boots = []
    for _ in range(1000):
        samp = [correct[rnd.randrange(n)] for _ in range(n)]
        boots.append(fmean(samp))
    boots.sort(); lo, hi = boots[int(0.025 * 1000)], boots[int(0.975 * 1000)]

    human_cat = [("faithful" if h >= 0.5 else "unfaithful") for h in human]
    judge_cat = [("faithful" if j >= 0.5 else "unfaithful") for j in judge]
    cats = ["unfaithful", "faithful"]
    kappa = cal.cohen_kappa(human_cat, judge_cat, cats)

    print("\n" + "=" * 60)
    print(f"  FAITHFULNESS JUDGE vs HaluEval human labels   (n={n})")
    print("=" * 60)
    print(f"  Accuracy (faithful/unfaithful): {acc:.3f}   95% CI [{lo:.3f}, {hi:.3f}]")
    print(f"  Cohen's kappa : {kappa:.3f}  ({cal.interpret_kappa(kappa)})")
    print(f"  Pearson r     : {cal.pearson(human, judge)}")
    print(f"  MAE           : {cal.mae(human, judge):.3f}")
    print(f"  Agreement(±.2): {cal.agreement_rate(human, judge, 0.2):.3f}")
    print(f"  random baseline = 0.50")
    # per task
    print("\n  per task accuracy:")
    for t in sorted(set(tasks)):
        idx = [k for k, tt in enumerate(tasks) if tt == t]
        ta = fmean([correct[k] for k in idx])
        print(f"    {t:14} {ta:.3f}  (n={len(idx)})")


if __name__ == "__main__":
    asyncio.run(main())
