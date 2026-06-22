"""
Fetch REAL, INDEPENDENT human-labelled faithfulness data for judge calibration.

Source: HaluEval (RUCAIBox, EMNLP 2023) — a large hallucination benchmark with
three task types. Each item gives a grounding passage, a CORRECT output and a
HALLUCINATED output. We map each to TWO calibration rows:
  correct      -> faithfulness = 1.0   (grounded in the source)
  hallucinated -> faithfulness = 0.0   (contradicts / unsupported)

Pulling all three task types (QA + dialogue + summarization) diversifies the set
so calibration isn't tied to one task shape. Labels come from a published
benchmark — NOT self-authored — so the ground truth is credible and defensible.
Output matches judge_golden.json's schema.

  $env:PYTHONPATH="."; python scripts/fetch_calibration_data.py
Env: PER_TASK (default 10) source items per task -> 2x rows per task.
"""
from __future__ import annotations
import json, os, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "calibration" / "halueval_faithfulness.json"
BASE = "https://raw.githubusercontent.com/RUCAIBox/HaluEval/main/data"
PER_TASK = int(os.getenv("PER_TASK", "10"))

# task -> (file, document_field, correct_field, hallucinated_field, extra_ctx_field)
TASKS = {
    "qa":            ("qa_data.json",            "knowledge", "right_answer",   "hallucinated_answer",   "question"),
    "dialogue":      ("dialogue_data.json",      "knowledge", "right_response", "hallucinated_response", "dialogue_history"),
    "summarization": ("summarization_data.json", "document",  "right_summary",  "hallucinated_summary",  None),
}


def fetch_lines(url, n):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    out = []
    with urllib.request.urlopen(req, timeout=60) as r:
        for raw in r:
            line = raw.decode("utf-8").strip()
            if line:
                out.append(json.loads(line))
            if len(out) >= n:
                break
    return out


def main():
    items = []
    for task, (fname, doc_f, ok_f, bad_f, extra_f) in TASKS.items():
        print(f"  fetching {PER_TASK} {task} items ...")
        for o in fetch_lines(f"{BASE}/{fname}", PER_TASK):
            doc = str(o[doc_f]).strip()
            ctx = {"document": doc[:3000], "task": task}
            if extra_f and o.get(extra_f):
                ctx["question"] = str(o[extra_f])[:500]
            items.append({"metric": "faithfulness", "prediction": str(o[ok_f]).strip(),
                          "context": ctx, "human_score": 1.0, "source": f"halueval_{task}"})
            items.append({"metric": "faithfulness", "prediction": str(o[bad_f]).strip(),
                          "context": ctx, "human_score": 0.0, "source": f"halueval_{task}"})

    OUT.write_text(json.dumps(items, indent=2, ensure_ascii=False), encoding="utf-8")
    n1 = sum(i["human_score"] == 1.0 for i in items)
    n0 = sum(i["human_score"] == 0.0 for i in items)
    by_task = {t: sum(i["source"] == f"halueval_{t}" for i in items) for t in TASKS}
    print(f"\n  wrote {len(items)} rows -> {OUT}")
    print(f"  balance: {n1} faithful (1.0) + {n0} unfaithful (0.0)")
    print(f"  by task: {by_task}")
    print(f"  source: HaluEval (RUCAIBox, EMNLP 2023) — independent, published ground truth")


if __name__ == "__main__":
    main()
