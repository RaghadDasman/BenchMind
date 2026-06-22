"""Unit tests for the fine-tuning dataset builders (pure, no DB)."""
import json
from types import SimpleNamespace

from app.services.finetune import (
    is_hard_case, select_hard_cases, build_sft_records,
    build_preference_records, to_jsonl,
)


def row(**kw):
    base = dict(input="q", expected_output="gold", actual_output="bad",
                faithfulness=1.0, relevance=1.0, coherence=1.0, hallucination=0.0)
    base.update(kw)
    return SimpleNamespace(**base)


# ── hard-case selection ──────────────────────────────────────────────────────

def test_passing_row_is_not_hard():
    assert is_hard_case(row(), 0.5) is False

def test_low_faithfulness_is_hard():
    assert is_hard_case(row(faithfulness=0.2), 0.5) is True

def test_high_hallucination_is_hard():
    assert is_hard_case(row(hallucination=0.9), 0.5) is True

def test_select_filters():
    rows = [row(), row(relevance=0.1), row()]
    assert len(select_hard_cases(rows, 0.5)) == 1


# ── SFT ──────────────────────────────────────────────────────────────────────

def test_sft_teaches_gold():
    rows = [row(coherence=0.1, expected_output="the right answer")]
    recs = build_sft_records(rows, 0.5, run_id="r1")
    assert recs[0]["messages"][1]["content"] == "the right answer"
    assert recs[0]["metadata"]["run_id"] == "r1"

def test_sft_skips_rows_without_gold():
    rows = [row(faithfulness=0.1, expected_output=None)]
    assert build_sft_records(rows, 0.5) == []


# ── Preference (DPO) ─────────────────────────────────────────────────────────

def test_preference_pairs_chosen_and_rejected():
    rows = [row(faithfulness=0.2, expected_output="gold", actual_output="wrong")]
    recs = build_preference_records(rows, 0.5)
    assert recs[0]["chosen"] == "gold"
    assert recs[0]["rejected"] == "wrong"
    assert recs[0]["prompt"] == "q"

def test_preference_skips_when_no_contrast():
    # actual == gold → no useful preference signal
    rows = [row(faithfulness=0.2, expected_output="same", actual_output="same")]
    assert build_preference_records(rows, 0.5) == []

def test_preference_skips_passing_rows():
    assert build_preference_records([row()], 0.5) == []


# ── JSONL ────────────────────────────────────────────────────────────────────

def test_to_jsonl_roundtrips():
    rows = [row(faithfulness=0.1, actual_output="x")]
    recs = build_preference_records(rows, 0.5)
    line = to_jsonl(recs)
    assert json.loads(line)["rejected"] == "x"

def test_to_jsonl_empty():
    assert to_jsonl([]) == ""
