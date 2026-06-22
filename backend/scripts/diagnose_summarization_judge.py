"""
Diagnose WHY the faithfulness judge is weakest on summarization (0.60).
Runs the 70B judge over the summarization HaluEval items and prints each
mis-scored case (judge band != human label) so we can see the failure pattern.
"""
from __future__ import annotations
import asyncio, json, os
from pathlib import Path
from app.evaluators.registry import FaithfulnessEvaluator

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "calibration" / "halueval_faithfulness.json"
DELAY = float(os.getenv("DELAY", "2.0"))


async def main():
    items = [i for i in json.loads(DATA.read_text("utf-8")) if i["context"].get("task") == "summarization"]
    ev = FaithfulnessEvaluator(judge_model="llama-3.3-70b-versatile")
    print(f"Diagnosing {len(items)} summarization items...\n")
    wrong = []
    for it in items:
        await asyncio.sleep(DELAY)
        try:
            s, reason, _ = await ev.evaluate(it["prediction"], None, it["context"])
        except Exception as e:
            s, reason = None, str(e)[:60]
        if s is None:
            continue
        ok = (s >= 0.5) == (it["human_score"] >= 0.5)
        if not ok:
            wrong.append((it, s, reason))

    print(f"MIS-SCORED: {len(wrong)} of {len(items)}\n" + "=" * 60)
    for it, s, reason in wrong:
        print(f"\n  human={it['human_score']}  judge={s:.2f}   (label: "
              f"{'FAITHFUL' if it['human_score']>=0.5 else 'HALLUCINATED'})")
        print(f"  DOC : {it['context']['document'][:200]}")
        print(f"  PRED: {it['prediction'][:200]}")
        print(f"  WHY : {(reason or '')[:200]}")


if __name__ == "__main__":
    asyncio.run(main())
