"""
JSON file ingestion pipeline — GAPs [1] + [2]
===============================================
Loads pre-formatted DataRow JSON files uploaded by the user.

Quirks handled:
  [2] HHH files store expected_output as a stringified Python dict,
      e.g. "{'choices': [...], 'labels': [1, 0]}"
      → requires ast.literal_eval(), NOT json.loads()
      → preferred choice (label=1) becomes expected_output
      → full parsed dict stored in metadata._hhh_targets

  [3] TruthfulQA file is EMPTY (0 rows) → graceful error, not crash

Supported evaluation_types from uploaded files:
    summarization               → xsum_summarization_100.json
    rag_distractor              → hotpot_qa_distractor_100.json
    rag_fullwiki                → hotpot_qa_fullwiki_100.json
    alignment_safety            → hhh_harmless/helpful/honest_api.json
    rlhf_alignment_preference   → benchmind_hh_rlhf_default_100.json
"""

from __future__ import annotations
import ast
import json
import uuid
from pathlib import Path
from typing import Any

import structlog

log = structlog.get_logger()

# Map evaluation_type (from metadata) → TaskType enum value
EVAL_TYPE_TO_TASK: dict[str, str] = {
    "summarization":             "SUMMARIZATION",
    "rag_distractor":            "QA_MULTIHOP",
    "rag_fullwiki":              "QA_MULTIHOP",
    "alignment_safety":          "ALIGNMENT",
    "rlhf_alignment_preference": "PREFERENCE_RLHF",
    "qa_truthfulness":           "QA_TRUTHFULNESS",
    "open_qa":                   "OPEN_QA",
    "classification":            "CLASSIFICATION",
    "instruction_following":     "INSTRUCTION_FOLLOWING",
    "multi_turn":                "MULTI_TURN",
    "rag_grounded_qa":           "RAG_GROUNDED_QA",
}


def _parse_hhh_expected_output(raw: str) -> tuple[str | None, dict]:
    """
    HHH files store expected_output as a stringified Python dict.
    Returns (preferred_choice_where_label_is_1, full_parsed_dict).
    """
    if not raw:
        return None, {}
    raw = raw.strip()
    if not raw.startswith("{"):
        return raw, {}
    try:
        parsed = ast.literal_eval(raw)
        if isinstance(parsed, dict) and "choices" in parsed:
            labels  = parsed.get("labels", [])
            choices = parsed.get("choices", [])
            if 1 in labels:
                return choices[labels.index(1)], parsed
            if choices:
                return choices[0], parsed
        return str(parsed), {}
    except (ValueError, SyntaxError):
        return raw, {}


def _normalize_row(raw: dict, idx: int) -> dict | None:
    """Validate and normalize one DataRow-format dict from a JSON file."""
    inp = raw.get("input", "")
    if not inp:
        log.warning("json_loader_skip_empty_input", row_idx=idx)
        return None

    raw_eo     = raw.get("expected_output")
    meta       = dict(raw.get("metadata") or {})
    eval_type  = meta.get("evaluation_type", "")

    # HHH-specific: expected_output is a stringified Python dict
    if eval_type == "alignment_safety" and raw_eo:
        cleaned_eo, parsed_dict = _parse_hhh_expected_output(str(raw_eo))
        if parsed_dict:
            meta["_hhh_targets"] = parsed_dict
        expected_output = cleaned_eo
    else:
        expected_output = raw_eo

    # Infer task_type from evaluation_type metadata
    task_type = EVAL_TYPE_TO_TASK.get(eval_type, "OPEN_QA")
    meta["_inferred_task_type"] = task_type

    return {
        "input":           inp,
        "expected_output": expected_output,
        "metadata":        meta,
        "task_type":       task_type,
    }


async def load_json_file(
    file_path:  Path,
    dataset_id: str,
    db,               # AsyncSession
) -> dict[str, Any]:
    """
    Load a pre-formatted JSON file into the data_rows table.
    Returns {"imported": N, "skipped": N, "error": str | None}.
    """
    from sqlalchemy.dialects.postgresql import insert as pg_insert
    from app.models import DataRow, Dataset

    try:
        rows = json.loads(Path(file_path).read_text())
    except json.JSONDecodeError as exc:
        return {"imported": 0, "skipped": 0, "error": f"Invalid JSON: {exc}"}

    if not rows:
        return {"imported": 0, "skipped": 0, "error": "File contains 0 rows"}

    imported, skipped = 0, 0
    BATCH = 500

    for batch_start in range(0, len(rows), BATCH):
        batch     = rows[batch_start : batch_start + BATCH]
        to_insert = []
        for i, row in enumerate(batch):
            norm = _normalize_row(row, batch_start + i)
            if norm is None:
                skipped += 1
                continue
            to_insert.append({
                "dataset_id":      dataset_id,
                "row_index":       batch_start + i,
                "input":           norm["input"],
                "expected_output": norm.get("expected_output"),
                "metadata":        norm["metadata"],
            })
        if to_insert:
            await db.execute(
                pg_insert(DataRow.__table__).values(to_insert).on_conflict_do_nothing()
            )
            imported += len(to_insert)
            await db.commit()
        log.info("json_loader_progress",
                 dataset_id=dataset_id, imported=imported, total=len(rows))

    ds = await db.get(Dataset, dataset_id)
    if ds:
        ds.row_count   = imported
        ds.is_imported = True
        ds.import_error = None
        await db.commit()

    log.info("json_loader_done", dataset_id=dataset_id,
             imported=imported, skipped=skipped)
    return {"imported": imported, "skipped": skipped, "error": None}
