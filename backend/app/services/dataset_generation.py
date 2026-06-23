"""
Dataset Generation Service — LLM-Generated Evaluation Datasets
================================================================
Instructor-requested feature (Hashwa asked about it directly).

Two generation modes:
  1. generate_from_domain  — QA pairs on a topic/domain (specify count + difficulty)
  2. generate_from_documents — grounded QA pairs extracted from uploaded documents (RAG-ready)

Pipeline:
  1. LLM generates candidate QA pairs (structured JSON output)
  2. LLM-as-annotator rates each pair quality 1-5 (clarity + groundedness + usefulness)
  3. Pairs scoring >= 3 are kept; rest filtered out
  4. Deduplicate near-identical questions
  5. Return as DataRow-compatible dicts ready for insertion
"""

from __future__ import annotations
import json
import re
import uuid
from typing import Any

import structlog

log = structlog.get_logger()


# ─────────────────────────────────────────────────────────────────────────────
# Lightweight model config shim (so we can reuse LangChainService without a DB row)
# ─────────────────────────────────────────────────────────────────────────────

class _GenConfig:
    """Minimal config object matching what LangChainService expects."""
    def __init__(self, model_name: str, provider: str):
        from app.models import LLMProvider

        self.model_name = model_name
        self.provider = LLMProvider(provider)

        self.api_key_ref = (
            "OPENAI_API_KEY" if provider == "openai"
            else "ANTHROPIC_API_KEY" if provider == "anthropic"
            else "GROQ_API_KEY" if provider == "groq"
            else None
        )

        self.base_url = None
        self.extra_params = {"temperature": 0.7, "max_tokens": 2048}
        self.seed = None

def _extract_json(text: str) -> Any:
    """Pull a JSON array/object out of an LLM response that may have markdown fences."""
    if not text:
        return None
    # Strip markdown code fences
    cleaned = re.sub(r"```(?:json)?", "", text).strip()
    # Find first [ ... ] or { ... }
    for opener, closer in [("[", "]"), ("{", "}")]:
        start = cleaned.find(opener)
        end = cleaned.rfind(closer)
        if start != -1 and end != -1 and end > start:
            try:
                return json.loads(cleaned[start:end + 1])
            except json.JSONDecodeError:
                continue
    return None


def _dedupe(pairs: list[dict], key: str = "input") -> list[dict]:
    """Remove near-duplicate questions (case-insensitive, whitespace-normalized)."""
    seen = set()
    out = []
    for p in pairs:
        norm = re.sub(r"\s+", " ", str(p.get(key, "")).lower().strip())
        if norm and norm not in seen:
            seen.add(norm)
            out.append(p)
    return out


# ─────────────────────────────────────────────────────────────────────────────
# Generation prompts
# ─────────────────────────────────────────────────────────────────────────────

_GEN_PROMPT = """You are an expert evaluation dataset creator. Generate {count} high-quality \
question-answer pairs about the following domain.

Domain: {domain}
Difficulty: {difficulty}
Task type: {task_type}
{extra}

Requirements:
- Each question must be answerable and have a clear, factual reference answer
- Vary the question styles and complexity according to the difficulty level
- For 'hard'/'mixed', include some questions requiring reasoning or nuance
- Return ONLY a JSON array, no other text

Format (JSON array):
[
  {{"input": "<the question>", "expected_output": "<the reference answer>", "difficulty": "<easy|medium|hard>"}},
  ...
]"""

_RATE_PROMPT = """You are a strict dataset quality reviewer. Rate the quality of each \
question-answer pair on a scale of 1-5 based on:
- Clarity (is the question unambiguous?)
- Answerability (is the reference answer correct and complete?)
- Usefulness (is this a good evaluation example?)

Return ONLY a JSON array of integers, one score per pair, in order.

Pairs:
{pairs}

Format: [4, 5, 3, ...]"""

_DOC_GEN_PROMPT = """You are an expert at creating grounded evaluation questions from documents. \
Read the document below and generate {count} question-answer pairs that can be answered \
ONLY using information in this document.

Document ({filename}):
\"\"\"
{content}
\"\"\"

Requirements:
- Every answer must be directly supported by the document text
- Include the relevant supporting context for each question
- Questions should test comprehension and retrieval, not outside knowledge
- Return ONLY a JSON array, no other text

Format (JSON array):
[
  {{"input": "<question>", "expected_output": "<answer from document>", "context": "<relevant excerpt>"}},
  ...
]"""


# ─────────────────────────────────────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────────────────────────────────────

async def generate_from_domain(
    domain: str,
    count: int = 50,
    difficulty: str = "mixed",
    task_type: str = "OPEN_QA",
    generator_model: str = "llama-3.3-70b-versatile",   # free Groq by default
    provider: str = "groq",
    instructions: str = "",
    min_quality: int = 3,
) -> dict[str, Any]:
    """
    Generate an evaluation dataset on a domain/topic using an LLM.

    Returns: {rows: [...], rows_generated: int, rows_kept: int, mean_quality: float}
    """
    from app.services.langchain_service import LangChainService

    cfg = _GenConfig(generator_model, provider)
    svc = LangChainService(cfg)

    extra = f"Additional instructions: {instructions}" if instructions else ""
    gen_prompt = _GEN_PROMPT.format(
        count=count, domain=domain, difficulty=difficulty,
        task_type=task_type, extra=extra,
    )

    # Step 1: Generate candidate pairs
    resp = await svc.ainvoke(gen_prompt)
    if resp.get("error"):
        return {"error": resp.get("error_message"), "rows": [], "rows_generated": 0, "rows_kept": 0}

    pairs = _extract_json(resp.get("content", "")) or []
    if not isinstance(pairs, list) or not pairs:
        return {"error": "LLM did not return valid JSON pairs", "rows": [], "rows_generated": 0, "rows_kept": 0}

    rows_generated = len(pairs)

    # Step 2: Quality rating (LLM-as-annotator)
    scores: list[int] = []
    rate_resp: dict = {}
    try:
        pairs_text = json.dumps(
            [{"q": p.get("input", ""), "a": p.get("expected_output", "")} for p in pairs],
            ensure_ascii=False,
        )
        rate_resp = await svc.ainvoke(_RATE_PROMPT.format(pairs=pairs_text))
        parsed_scores = _extract_json(rate_resp.get("content", "")) or []
        if isinstance(parsed_scores, list):
            scores = [int(s) for s in parsed_scores if isinstance(s, (int, float))]
    except Exception as e:
        log.warning("quality_rating_failed", error=str(e))

    # Step 3: Filter by quality (if we got scores)
    kept = []
    for i, p in enumerate(pairs):
        quality = scores[i] if i < len(scores) else min_quality  # default-keep if no score
        if quality >= min_quality:
            p["_quality"] = quality
            kept.append(p)

    # Step 4: Deduplicate
    kept = _dedupe(kept)

    # Step 5: Format as DataRow dicts
    rows = []
    for idx, p in enumerate(kept):
        rows.append({
            "row_index":       idx,
            "input":           str(p.get("input", "")),
            "expected_output": str(p.get("expected_output", "")),
            "context":         p.get("context"),
            "metadata":        {
                "generated":  True,
                "domain":     domain,
                "difficulty": p.get("difficulty", difficulty),
                "quality":    p.get("_quality"),
                "generator":  generator_model,
            },
        })

    mean_q = (sum(scores) / len(scores)) if scores else 0.0
    # REAL cost from the pricing table (generation + rating calls), not a fixed multiplier.
    from app.services.cost import compute_cost
    tin = resp.get("input_tokens", 0) + rate_resp.get("input_tokens", 0)
    tout = resp.get("output_tokens", 0) + rate_resp.get("output_tokens", 0)
    return {
        "rows":           rows,
        "rows_generated": rows_generated,
        "rows_kept":      len(rows),
        "mean_quality":   round(mean_q, 2),
        "cost_usd":       round(compute_cost(provider, generator_model, tin, tout), 6),
        "total_tokens":   tin + tout,
    }


async def generate_from_documents(
    documents: list[dict],            # [{filename, content}, ...]
    questions_per_doc: int = 15,
    generator_model: str = "llama-3.3-70b-versatile",   # free Groq by default
    provider: str = "groq",
    min_quality: int = 3,
) -> dict[str, Any]:
    """
    Generate grounded RAG QA pairs from uploaded documents.

    Each document produces questions_per_doc pairs, all answerable from that document.
    Returns: {rows: [...], rows_generated: int, rows_kept: int}
    """
    from app.services.langchain_service import LangChainService

    cfg = _GenConfig(generator_model, provider)
    svc = LangChainService(cfg)

    all_rows: list[dict] = []
    total_generated = 0

    for doc in documents:
        filename = doc.get("filename", "document")
        content = (doc.get("content", "") or "")[:8000]  # cap content length per call
        if not content.strip():
            continue

        prompt = _DOC_GEN_PROMPT.format(
            count=questions_per_doc, filename=filename, content=content,
        )
        resp = await svc.ainvoke(prompt)
        if resp.get("error"):
            log.warning("doc_generation_failed", filename=filename, error=resp.get("error_message"))
            continue

        pairs = _extract_json(resp.get("content", "")) or []
        if not isinstance(pairs, list):
            continue
        pairs = pairs[:questions_per_doc]   # enforce requested count (LLM may over-generate)
        total_generated += len(pairs)

        for p in pairs:
            all_rows.append({
                "input":           str(p.get("input", "")),
                "expected_output": str(p.get("expected_output", "")),
                "context":         str(p.get("context", content[:1000])),
                "metadata":        {"generated": True, "source_doc": filename, "task": "RAG_GROUNDED_QA"},
            })

    # Deduplicate + reindex
    all_rows = _dedupe(all_rows)
    for idx, r in enumerate(all_rows):
        r["row_index"] = idx

    return {
        "rows":           all_rows,
        "rows_generated": total_generated,
        "rows_kept":      len(all_rows),
        "documents_used": len(documents),
        "error":          None if all_rows else "No grounded QA rows were generated from the uploaded documents",
    }


async def insert_generated_rows(rows: list[dict], dataset_id: str, db) -> int:
    """Insert generated DataRow dicts into the database. Returns count inserted."""
    from app.models import DataRow, Dataset

    count = 0
    for r in rows:
        row = DataRow(
            id=uuid.uuid4(),
            dataset_id=uuid.UUID(dataset_id),
            row_index=r["row_index"],
            input=r["input"],
            expected_output=r.get("expected_output"),
            context=r.get("context"),
            metadata_=r.get("metadata", {}),
        )
        db.add(row)
        count += 1
    # Update the dataset's row_count + mark imported so the UI shows the real
    # number of rows instead of 0 (the "rows zero" bug after generation).
    ds = await db.get(Dataset, uuid.UUID(dataset_id))
    if ds is not None:
        ds.row_count = (ds.row_count or 0) + count
        ds.is_imported = True
    await db.commit()
    return count
