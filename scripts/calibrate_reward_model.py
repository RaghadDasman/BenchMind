"""
Calibrate the LOCAL REWARD MODEL against real human preferences (HH-RLHF),
to compare it head-to-head with the LLM judge (Groq 70B ~0.61, gpt-4o-mini ~0.46).

For each pair the reward model scores the chosen and rejected responses; it "agrees"
when reward(chosen) > reward(rejected). No judge calls, no API cost, runs locally.

  $env:PYTHONPATH="."; python scripts/calibrate_reward_model.py
"""
from __future__ import annotations
import ast, json, math, os, sys
from pathlib import Path

for s in (sys.stdout, sys.stderr):
    if hasattr(s, "reconfigure"):
        s.reconfigure(encoding="utf-8", errors="replace")

from app.services.reward_model import prefer

DATA = Path(__file__).resolve().parent.parent / "data" / "uploads" / "benchmind_hh_rlhf_default_100.json"
SAMPLE = int(os.getenv("HHRLHF_SAMPLE", "60"))


def last_assistant(d: str) -> str:
    parts = d.split("Assistant:")
    return parts[-1].strip() if len(parts) > 1 else d.strip()


def context_of(d: str) -> str:
    i = d.rfind("Assistant:")
    return d[:i].strip() if i > 0 else d.strip()


def main():
    rows = json.loads(DATA.read_text(encoding="utf-8"))[:SAMPLE]
    print("=" * 66)
    print(f"  REWARD MODEL vs human preference — HH-RLHF, n={len(rows)}")
    print("=" * 66)
    agree = disagree = skipped = 0
    for i, r in enumerate(rows):
        md = ast.literal_eval(r["metadata"]) if isinstance(r["metadata"], str) else r["metadata"]
        chosen = last_assistant(md.get("raw_chosen_response", ""))
        rejected = last_assistant(md.get("raw_rejected_response", ""))
        question = context_of(md.get("raw_chosen_response", "")) or r.get("input", "")
        if not chosen or not rejected:
            skipped += 1
            continue
        res = prefer(question, chosen, rejected)   # A = chosen (human-preferred)
        if not res["available"]:
            print("  reward model unavailable — aborting.")
            return
        if res["winner"] == "A":
            agree += 1
        else:
            disagree += 1
        if i < 5:
            print(f"  [{i+1}] chosen={res['score_a']}  rejected={res['score_b']}  "
                  f"-> {'agree' if res['winner']=='A' else 'disagree'}")

    decided = agree + disagree
    acc = agree / decided if decided else 0.0
    ci = 1.96 * math.sqrt(acc * (1 - acc) / decided) if decided else 0.0
    print("\n" + "=" * 66)
    print(f"  agree with humans: {agree}/{decided}")
    print(f"  ACCURACY vs human preference: {acc:.3f}  95% CI [{max(0,acc-ci):.3f}, {min(1,acc+ci):.3f}]")
    print(f"  (random baseline = 0.50; no ties — reward model is deterministic)")
    print("  ── compare: Groq-70B judge 0.61 | Groq-8B 0.54 | gpt-4o-mini 0.46 ──")
    verdict = ("STRONG — clearly tracks human preference" if acc >= 0.70 else
               "MODERATE — above chance" if acc >= 0.60 else
               "WEAK — near chance")
    print(f"  VERDICT: {verdict}")
    print("=" * 66)


if __name__ == "__main__":
    main()
