"""
Fine-tuning feedback loop — dataset builders (PRD §7.6 / §15).

The platform doesn't just measure quality; it should feed improvement. After a
run we know, per example: the prompt, the model's ACTUAL output, the GOLD output,
and the metric scores. That is exactly the raw material for two kinds of
fine-tuning data, and an AI engineer should emit both:

  SFT (supervised)        — on the examples the model got wrong, teach it the gold
                            answer:  {"messages": [user, assistant=gold]}.
  Preference (DPO/ORPO)   — the platform's unique asset: on those same examples we
                            have a BAD output (actual, low score) and a GOOD output
                            (gold). That is a ready (chosen, rejected) pair:
                            {"prompt", "chosen"=gold, "rejected"=actual}.

Preference data is what modern alignment fine-tuning (DPO) consumes, and it is
strictly more informative than SFT here because it tells the model not only what
to say but what to STOP saying — using its own observed failure as the negative.

Pure functions (no DB / no I/O) so they are deterministic and unit-testable. A
"row" is any object with attributes: input, expected_output, actual_output,
faithfulness, relevance, coherence, hallucination.
"""
from __future__ import annotations

import json
from typing import Any, Sequence


def is_hard_case(row: Any, min_score: float) -> bool:
    """A row worth learning from: a core quality metric is below threshold
    (or hallucination is high). These are the model's failures."""
    return (
        float(getattr(row, "faithfulness", 1.0)) < min_score
        or float(getattr(row, "relevance", 1.0)) < min_score
        or float(getattr(row, "coherence", 1.0)) < min_score
        or float(getattr(row, "hallucination", 0.0)) > (1.0 - min_score)
    )


def select_hard_cases(rows: Sequence[Any], min_score: float) -> list[Any]:
    return [r for r in rows if is_hard_case(r, min_score)]


def _scores(row: Any, run_id: str | None) -> dict:
    md = {
        "faithfulness": round(float(getattr(row, "faithfulness", 1.0)), 4),
        "relevance": round(float(getattr(row, "relevance", 1.0)), 4),
        "coherence": round(float(getattr(row, "coherence", 1.0)), 4),
        "hallucination": round(float(getattr(row, "hallucination", 0.0)), 4),
    }
    if run_id is not None:
        md["run_id"] = run_id
    return md


def build_sft_records(rows: Sequence[Any], min_score: float, run_id: str | None = None) -> list[dict]:
    """OpenAI SFT format: teach the gold answer on failing examples."""
    out = []
    for r in select_hard_cases(rows, min_score):
        if not getattr(r, "input", None) or not getattr(r, "expected_output", None):
            continue
        md = _scores(r, run_id)
        md["actual_output"] = getattr(r, "actual_output", None)
        out.append({
            "messages": [
                {"role": "user", "content": r.input},
                {"role": "assistant", "content": r.expected_output},
            ],
            "metadata": md,
        })
    return out


def build_preference_records(rows: Sequence[Any], min_score: float, run_id: str | None = None) -> list[dict]:
    """
    DPO/ORPO preference format using the eval signal as the negative:
        chosen   = gold (expected_output)
        rejected = the model's own low-scored actual_output
    Skips rows where actual == gold or either is missing (no usable contrast).
    """
    out = []
    for r in select_hard_cases(rows, min_score):
        gold = getattr(r, "expected_output", None)
        actual = getattr(r, "actual_output", None)
        prompt = getattr(r, "input", None)
        if not prompt or not gold or not actual:
            continue
        if str(actual).strip() == str(gold).strip():
            continue  # no contrast → not a useful preference pair
        out.append({
            "prompt": prompt,
            "chosen": gold,
            "rejected": actual,
            "metadata": _scores(r, run_id),
        })
    return out


def to_jsonl(records: Sequence[dict]) -> str:
    return "\n".join(json.dumps(r, ensure_ascii=False) for r in records)
