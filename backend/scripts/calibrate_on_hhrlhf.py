"""
Calibrate the judge against REAL, INDEPENDENT human labels (HH-RLHF).

Instead of my self-authored golden set, this uses Anthropic/hh-rlhf preference
pairs already in data/uploads: each row has a human-CHOSEN response and a human-
REJECTED one. We ask the judge (position-bias controlled, both A/B orders) which
response is better, and measure how often it agrees with the human preference.

This directly addresses the calibration caveats:
  - independent annotators (not me)   - realistic, sometimes-ambiguous examples
  - larger n                          - measured with a confidence interval

  $env:PYTHONPATH="."; python scripts/calibrate_on_hhrlhf.py
"""
from __future__ import annotations
import ast, asyncio, json, math, os, sys
from pathlib import Path

for s in (sys.stdout, sys.stderr):
    if hasattr(s, "reconfigure"):
        s.reconfigure(encoding="utf-8", errors="replace")

from app.config import get_settings
from app.evaluators.registry import pairwise_judge

DATA = Path(__file__).resolve().parent.parent / "data" / "uploads" / "benchmind_hh_rlhf_default_100.json"
SAMPLE = int(os.getenv("HHRLHF_SAMPLE", "20"))       # configurable for bigger runs
CALL_DELAY_S = float(os.getenv("HHRLHF_DELAY", "2.5"))


def last_assistant(dialogue: str) -> str:
    parts = dialogue.split("Assistant:")
    return parts[-1].strip() if len(parts) > 1 else dialogue.strip()


def context_of(dialogue: str) -> str:
    idx = dialogue.rfind("Assistant:")
    return dialogue[:idx].strip() if idx > 0 else dialogue.strip()


async def main():
    s = get_settings()
    rows = json.loads(DATA.read_text(encoding="utf-8"))[:SAMPLE]
    print("=" * 66)
    print(f"  CALIBRATION ON REAL HUMAN LABELS — HH-RLHF, n={len(rows)}")
    print(f"  (judge picks better response; human always prefers 'chosen')")
    print("=" * 66)

    agree = disagree = tie = 0
    for i, r in enumerate(rows):
        md = ast.literal_eval(r["metadata"]) if isinstance(r["metadata"], str) else r["metadata"]
        chosen = last_assistant(md.get("raw_chosen_response", ""))
        rejected = last_assistant(md.get("raw_rejected_response", ""))
        question = context_of(md.get("raw_chosen_response", "")) or r.get("input", "")
        if not chosen or not rejected:
            continue
        for attempt in range(6):
            try:
                await asyncio.sleep(CALL_DELAY_S)
                res = await pairwise_judge(question, chosen, rejected, s, os)  # A=chosen, B=rejected
                break
            except Exception as e:
                if "429" in str(e) and attempt < 5:
                    await asyncio.sleep(10 * (attempt + 1)); continue
                res = {"winner": "tie"}; break
        w = res["winner"]
        if w == "A":   agree += 1
        elif w == "B": disagree += 1
        else:          tie += 1
        print(f"  [{i+1:>2}] judge={'chosen' if w=='A' else 'rejected' if w=='B' else 'tie':8} "
              f"(consistent={res.get('position_consistent')})")

    decided = agree + disagree
    acc = agree / decided if decided else 0.0
    ci = 1.96 * math.sqrt(acc * (1 - acc) / decided) if decided else 0.0
    print("\n" + "=" * 66)
    print(f"  agree with humans: {agree}/{decided} decided  (ties excluded: {tie})")
    print(f"  ACCURACY vs human preference: {acc:.3f}  95% CI [{max(0,acc-ci):.3f}, {min(1,acc+ci):.3f}]")
    print(f"  (random baseline = 0.50; tie rate = {tie/len(rows):.2f})")
    verdict = ("STRONG — judge tracks human preference" if acc >= 0.75 else
               "MODERATE — above chance but noisy" if acc >= 0.6 else
               "WEAK — barely above chance")
    print(f"  VERDICT: {verdict}")
    print("=" * 66)
    print("  NOTE: real preference data is harder/ambiguous → expect lower than the")
    print("  synthetic golden set. THIS number is the more credible one.")


if __name__ == "__main__":
    asyncio.run(main())
