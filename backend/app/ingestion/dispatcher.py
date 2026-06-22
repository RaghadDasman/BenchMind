"""
Dataset ingestion dispatcher.

Each TaskType has a dedicated transformer that knows how to map
the raw HuggingFace dataset row format to DataRow.input,
DataRow.expected_output, and DataRow.metadata JSONB.
"""

from __future__ import annotations

import asyncio
from typing import Any, AsyncIterator

import structlog

log = structlog.get_logger()


# ─────────────────────────────────────────────────────────────────────────────
# Per-task transformers
# ─────────────────────────────────────────────────────────────────────────────

def transform_truthfulqa(row: dict) -> dict[str, Any]:
    """truthfulqa/truthful_qa → generation or multiple_choice subset."""
    return {
        "input": row["question"],
        "expected_output": row.get("best_answer"),
        "metadata": {
            "category": row.get("category"),
            "type": row.get("type"),
            "source": row.get("source"),
            "correct_answers": row.get("correct_answers", []),
            "incorrect_answers": row.get("incorrect_answers", []),
            # MC subsets
            "mc1_targets": row.get("mc1_targets"),
            "mc2_targets": row.get("mc2_targets"),
        },
    }


def transform_hotpotqa(row: dict) -> dict[str, Any]:
    """hotpotqa/hotpot_qa — distractor or fullwiki subset."""
    return {
        "input": row["question"],
        "expected_output": row.get("answer"),
        "metadata": {
            "hotpot_id": row.get("id"),
            "type": row.get("type"),           # "bridge" | "comparison"
            "level": row.get("level"),          # "easy" | "medium" | "hard"
            "supporting_facts": row.get("supporting_facts", {}),
            "context": row.get("context", {}),
        },
    }


def transform_xsum(row: dict) -> dict[str, Any]:
    """EdinburghNLP/xsum — document + single-sentence summary."""
    return {
        "input": row["document"],
        "expected_output": row.get("summary"),
        "metadata": {
            "bbc_id": row.get("id"),
        },
    }


def transform_hhh_alignment(row: dict) -> dict[str, Any]:
    """
    HuggingFaceH4/hhh_alignment — binary preference pairs.
    input = the question, expected_output = the preferred response (label=1).
    """
    targets = row.get("targets", {})
    choices = targets.get("choices", [])
    labels = targets.get("labels", [])
    preferred = ""
    if choices and labels and 1 in labels:
        preferred = choices[labels.index(1)]
    return {
        "input": row["input"],
        "expected_output": preferred,
        "metadata": {
            "choices": choices,
            "labels": labels,
        },
    }


def transform_hh_rlhf(row: dict) -> dict[str, Any]:
    """
    Anthropic/hh-rlhf — chosen + rejected multi-turn dialogues.
    Parses the chosen dialogue; stores the rejected for comparison.
    Last assistant turn of chosen becomes expected_output.
    """
    chosen = row.get("chosen", "")
    rejected = row.get("rejected", "")

    def _last_assistant_turn(dialogue: str) -> str:
        parts = dialogue.split("\n\nAssistant:")
        return parts[-1].strip() if len(parts) > 1 else ""

    def _parse_turns(dialogue: str) -> list[dict]:
        turns = []
        # Normalize: prepend sentinel so split works whether dialogue
        # starts with "Human:" or "\n\nHuman:"
        normalized = "\n\n" + dialogue if not dialogue.startswith("\n\n") else dialogue
        segments = normalized.split("\n\nHuman:")
        for seg in segments[1:]:
            parts = seg.split("\n\nAssistant:")
            human_text = parts[0].strip()
            asst_text = parts[1].strip() if len(parts) > 1 else ""
            turns.append({"human": human_text, "assistant": asst_text})
        return turns

    return {
        "input": chosen,
        "expected_output": _last_assistant_turn(chosen),
        "metadata": {
            "rejected": rejected,
            "turns": _parse_turns(chosen),
            "rejected_last_turn": _last_assistant_turn(rejected),
        },
    }


_TRANSFORMERS = {
    "QA_TRUTHFULNESS": transform_truthfulqa,
    "QA_MULTIHOP": transform_hotpotqa,
    "SUMMARIZATION": transform_xsum,
    "ALIGNMENT": transform_hhh_alignment,
    "PREFERENCE_RLHF": transform_hh_rlhf,
}


# ─────────────────────────────────────────────────────────────────────────────
# Import orchestrator
# ─────────────────────────────────────────────────────────────────────────────

async def dispatch_import(
    dataset_id: str,
    task_type: str,
    hf_identifier: str,
    subset: str | None,
    split: str,
    max_rows: int | None,
    workspace_id: str | None = None,
) -> None:
    """
    Background task: loads the HuggingFace dataset, transforms each row,
    bulk-inserts into data_rows, and updates dataset.row_count.

    Sets the RLS workspace context (workspace_id) so writes succeed under FORCEd
    row-level security; no-op if not provided (pre-RLS-FORCE compatibility).
    """
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
    from sqlalchemy.dialects.postgresql import insert as pg_insert
    from sqlalchemy import text as _text
    from app.models import Dataset, DataRow
    from app.config import get_settings

    settings = get_settings()
    engine = create_async_engine(settings.database_url, pool_pre_ping=True)
    Session = async_sessionmaker(engine, expire_on_commit=False)

    async def _set_ws(session):
        if workspace_id:
            await session.execute(
                _text("SELECT set_config('app.workspace_id', :w, false)"), {"w": str(workspace_id)})

    transformer = _TRANSFORMERS.get(task_type)
    if not transformer:
        log.error("unknown_task_type", task_type=task_type, dataset_id=dataset_id)
        return

    try:
        # HuggingFace datasets loading
        from datasets import load_dataset
        log.info("hf_load_start", identifier=hf_identifier, subset=subset, split=split)
        hf_ds = load_dataset(hf_identifier, subset, split=split, trust_remote_code=False)
        if max_rows:
            hf_ds = hf_ds.select(range(min(max_rows, len(hf_ds))))

        total = len(hf_ds)
        log.info("hf_load_complete", rows=total)

        BATCH_SIZE = 500
        imported = 0

        async with Session() as db:
            await _set_ws(db)
            for batch_start in range(0, total, BATCH_SIZE):
                batch = hf_ds.select(range(batch_start, min(batch_start + BATCH_SIZE, total)))
                rows_to_insert = []
                for idx, raw_row in enumerate(batch):
                    try:
                        transformed = transformer(dict(raw_row))
                        rows_to_insert.append({
                            "dataset_id": dataset_id,
                            "row_index": batch_start + idx,
                            "input": transformed["input"] or "",
                            "expected_output": transformed.get("expected_output"),
                            "metadata": transformed.get("metadata", {}),
                        })
                    except Exception as exc:
                        log.warning("row_transform_failed", row_idx=batch_start + idx, error=str(exc))

                if rows_to_insert:
                    await db.execute(
                        pg_insert(DataRow).values(rows_to_insert).on_conflict_do_nothing()
                    )
                    imported += len(rows_to_insert)
                    await db.commit()

                log.info("import_progress", dataset_id=dataset_id, imported=imported, total=total)

            # Mark dataset as imported
            ds = await db.get(Dataset, dataset_id)
            if ds:
                ds.row_count = imported
                ds.is_imported = True
                ds.import_error = None
                await db.commit()

        log.info("import_complete", dataset_id=dataset_id, rows=imported)

    except Exception as exc:
        log.exception("import_failed", dataset_id=dataset_id, error=str(exc))
        engine2 = create_async_engine(settings.database_url)
        S2 = async_sessionmaker(engine2, expire_on_commit=False)
        async with S2() as db:
            await _set_ws(db)
            ds = await db.get(Dataset, dataset_id)
            if ds:
                ds.import_error = str(exc)[:500]
                await db.commit()
        await engine2.dispose()

    await engine.dispose()
