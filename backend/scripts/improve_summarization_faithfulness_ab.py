"""
A/B the faithfulness judge: OLD rubric (2000-char doc, "0.5=mix") vs NEW rubric
(8000-char doc, "one fabrication => unfaithful"). Measured on FRESH HaluEval items
(offset past the ones used to diagnose/calibrate — kept held-out, no overfitting),
across all 3 tasks so we confirm summarization improves WITHOUT regressing QA.

  $env:PYTHONPATH="."; python scripts/improve_summarization_faithfulness_ab.py
"""
from __future__ import annotations
import asyncio, json, os, urllib.request
from pathlib import Path
from statistics import fmean
from app.evaluators.registry import FaithfulnessEvaluator

BASE = "https://raw.githubusercontent.com/RUCAIBox/HaluEval/main/data"
OFFSET = int(os.getenv("OFFSET", "10"))   # skip the first 10/task already used
LIMIT = int(os.getenv("LIMIT", "8"))
DELAY = float(os.getenv("DELAY", "2.0"))
JUDGE = os.getenv("JUDGE", "llama-3.3-70b-versatile")

TASKS = {
    "qa":            ("qa_data.json",            "knowledge", "right_answer",   "hallucinated_answer"),
    "dialogue":      ("dialogue_data.json",      "knowledge", "right_response", "hallucinated_response"),
    "summarization": ("summarization_data.json", "document",  "right_summary",  "hallucinated_summary"),
}


class OldFaithfulness(FaithfulnessEvaluator):
    system_prompt = (
        "You are an expert evaluator scoring the FAITHFULNESS of a response to its source document. "
        "Faithfulness measures only one thing: is every claim in the response supported by the document? "
        "A response is fully faithful (1.0) if it contains NO claim that contradicts or goes beyond the "
        "document — even if it is short or omits details. "
        "IMPORTANT: faithfulness is NOT completeness. Do NOT lower the score because the response leaves "
        "out information from the document; omission is fine. Only penalize claims that are unsupported, "
        "fabricated, or contradicted by the document. "
        "Output a CONTINUOUS score from 0.00 to 1.00 to TWO DECIMALS — these are only "
        "reference ANCHORS, choose any value in between (e.g. 0.2, 0.45, 0.8): "
        "~1.0 = all claims supported; ~0.5 = mix of supported and unsupported claims; "
        "~0.0 = the response contradicts the document or is entirely fabricated. "
        "Do NOT round to 0/0.5/1 — give the precise value. Briefly explain, then end with 'Score: 0.XX'."
    )
    def _build_user_prompt(self, prediction, reference, context):
        document = context.get("document", reference or "")
        return (f"Document:\n{document[:2000]}\n\nResponse:\n{prediction}\n\n"
                "Are all claims in the response supported by the document? "
                "Ignore anything the response omits. Score faithfulness:")


def fetch(url, offset, limit):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    out, idx = [], 0
    with urllib.request.urlopen(req, timeout=60) as r:
        for raw in r:
            line = raw.decode("utf-8").strip()
            if not line:
                continue
            idx += 1
            if idx <= offset:
                continue
            out.append(json.loads(line))
            if len(out) >= limit:
                break
    return out


def build_items():
    items = []
    for task, (fname, docf, okf, badf) in TASKS.items():
        for o in fetch(f"{BASE}/{fname}", OFFSET, LIMIT):
            doc = str(o[docf]).strip()[:8000]
            items.append((task, {"document": doc}, str(o[okf]).strip(), 1.0))
            items.append((task, {"document": doc}, str(o[badf]).strip(), 0.0))
    return items


async def score(ev, ctx, pred):
    for _ in range(2):
        try:
            s, _, _ = await ev.evaluate(pred, None, ctx)
            if s is not None:
                return s
        except Exception:
            pass
        await asyncio.sleep(DELAY * 2)
    return None


async def main():
    items = build_items()
    old, new = OldFaithfulness(judge_model=JUDGE), FaithfulnessEvaluator(judge_model=JUDGE)
    print(f"Fresh held-out A/B — {len(items)} items (offset {OFFSET}, {LIMIT}/task)\n")
    rec = {t: {"old": [], "new": []} for t in TASKS}
    for task, ctx, pred, human in items:
        await asyncio.sleep(DELAY)
        so = await score(old, ctx, pred)
        await asyncio.sleep(DELAY)
        sn = await score(new, ctx, pred)
        if so is not None:
            rec[task]["old"].append((so >= 0.5) == (human >= 0.5))
        if sn is not None:
            rec[task]["new"].append((sn >= 0.5) == (human >= 0.5))

    print(f"  {'task':14} {'OLD acc':>9} {'NEW acc':>9} {'delta':>8}")
    print("  " + "-" * 44)
    allo, alln = [], []
    for t in TASKS:
        o = fmean(rec[t]["old"]) if rec[t]["old"] else 0
        n = fmean(rec[t]["new"]) if rec[t]["new"] else 0
        allo += rec[t]["old"]; alln += rec[t]["new"]
        print(f"  {t:14} {o:>9.3f} {n:>9.3f} {n-o:>+8.3f}")
    print("  " + "-" * 44)
    print(f"  {'OVERALL':14} {fmean(allo):>9.3f} {fmean(alln):>9.3f} {fmean(alln)-fmean(allo):>+8.3f}")
    print(f"\n  (fresh items, held-out from calibration — honest A/B)")


if __name__ == "__main__":
    asyncio.run(main())
