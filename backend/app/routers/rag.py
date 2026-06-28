"""
RAG Router — Multi-Document Support + Configuration Comparison + Config Ranking
================================================================================
Teammate requirements:
  ✅ Multiple Documents Support     → DocumentCollection + Document models
  ✅ Multiple Configurations        → RAGConfiguration per combo in matrix
  ✅ Chunk Size Comparison          → chunk_sizes[] param
  ✅ Chunk Overlap Comparison       → chunk_overlaps[] param
  ✅ Top-K Comparison               → top_ks[] param
  ✅ Embedding Model Comparison     → embedding_models[] param
  ✅ Retrieval Benchmarking         → launches one run per config combination
  ✅ Retrieval Evaluation           → rag_faithfulness + rag_hallucination + rag_answer_relevance
  ✅ Config Ranking                 → GET /rag-comparison/rank ranks by composite score

Endpoints:
  POST /document-collections/                         create collection
  GET  /document-collections/                         list collections
  POST /document-collections/{id}/documents           add document
  GET  /document-collections/{id}/documents           list documents in collection
  POST /projects/{pid}/rag-comparison                 launch comparison matrix
  GET  /projects/{pid}/rag-comparison/rank            rank configs by metric performance
"""

from __future__ import annotations
import uuid
import itertools
from typing import Any

from fastapi import APIRouter, Depends, Query, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, text, func
import logging
import traceback

from app.middleware.auth import get_db_with_rls, require_any_role, require_member_or_above
from app.models import (
    DocumentCollection, Document, RAGConfiguration,
    EvaluationRun, ModelConfiguration, EvaluationTemplate, PromptTemplate,
    Dataset, LLMProvider, RunStatus,
)
from app.core.exceptions import NotFoundError
from app.workers.celery_app import celery_app


# ─────────────────────────────────────────────────────────────────────────────
# Document Collections router
# ─────────────────────────────────────────────────────────────────────────────

collections_router = APIRouter(prefix="/document-collections", tags=["rag"])


@collections_router.post("/", status_code=201)
async def create_collection(
    body: dict,
    db: AsyncSession = Depends(get_db_with_rls),
    token: dict = Depends(require_member_or_above),
):
    """Create a named document collection for RAG retrieval."""
    coll = DocumentCollection(
        id=uuid.uuid4(),
        workspace_id=uuid.UUID(token["workspace_id"]),
        name=body["name"],
        description=body.get("description"),
    )
    db.add(coll)
    await db.commit()
    await db.refresh(coll)
    return {
        "id":          str(coll.id),
        "name":        coll.name,
        "description": coll.description,
        "created_at":  coll.created_at.isoformat() if coll.created_at else None,
    }


@collections_router.get("/", dependencies=[Depends(require_any_role)])
async def list_collections(db: AsyncSession = Depends(get_db_with_rls)):
    """List all document collections in this workspace."""
    rows = (await db.execute(
        select(DocumentCollection).order_by(DocumentCollection.created_at.desc())
    )).scalars().all()
    result = []
    for c in rows:
        doc_count = await db.scalar(
            select(func.count(Document.id)).where(Document.collection_id == c.id)
        ) or 0
        result.append({
            "id":             str(c.id),
            "name":           c.name,
            "description":    c.description,
            "document_count": int(doc_count),
            "created_at":     c.created_at.isoformat() if c.created_at else None,
        })
    return {"items": result, "total": len(result)}


class AddDocumentRequest(BaseModel):
    """Body for adding a single plain-text document to a collection."""
    filename: str
    content: str = ""
    metadata: dict = Field(default_factory=dict)


@collections_router.post(
    "/{collection_id}/documents", status_code=201,
    dependencies=[Depends(require_member_or_above)]
)
async def add_document(
    collection_id: uuid.UUID,
    body: AddDocumentRequest,
    db: AsyncSession = Depends(get_db_with_rls),
):
    """
    Add a single document to a collection.
    Body: {filename: str, content: str (plain text)}
    A missing/invalid field now yields a clean 422 (FastAPI validation) instead
    of an unhandled KeyError → 500.
    """
    coll = await db.get(DocumentCollection, collection_id)
    if not coll:
        raise NotFoundError("DocumentCollection not found")

    doc = Document(
        id=uuid.uuid4(),
        collection_id=collection_id,
        filename=body.filename,
        content=body.content,
        char_count=len(body.content),
        metadata_=body.metadata,
    )
    db.add(doc)
    await db.commit()
    return {
        "id":         str(doc.id),
        "filename":   doc.filename,
        "char_count": doc.char_count,
    }


@collections_router.get("/{collection_id}/documents", dependencies=[Depends(require_any_role)])
async def list_documents(
    collection_id: uuid.UUID,
    db: AsyncSession = Depends(get_db_with_rls),
):
    """List all documents in a collection."""
    docs = (await db.execute(
        select(Document)
        .where(Document.collection_id == collection_id)
        .order_by(Document.created_at)
    )).scalars().all()
    return {
        "items": [
            {
                "id":         str(d.id),
                "filename":   d.filename,
                "char_count": d.char_count,
                "created_at": d.created_at.isoformat() if d.created_at else None,
            }
            for d in docs
        ],
        "total": len(docs),
    }


# ─────────────────────────────────────────────────────────────────────────────
# RAG Comparison router
# ─────────────────────────────────────────────────────────────────────────────

rag_router = APIRouter(prefix="/projects/{project_id}", tags=["rag"])

# Default RAG evaluation template metric set
_RAG_METRICS = [
    {"metric": "rag_faithfulness"},
    {"metric": "rag_hallucination"},
    {"metric": "rag_answer_relevance"},
    {"metric": "latency_ms"},
    {"metric": "cost_usd"},
]


@rag_router.post(
    "/rag-comparison", status_code=202,
)
async def launch_rag_comparison(
    project_id: uuid.UUID,
    body: dict,
    db: AsyncSession = Depends(get_db_with_rls),
    token: dict = Depends(require_member_or_above),
):
    """
    Launch a systematic RAG configuration comparison.

    Creates one EvaluationRun per parameter combination:
      chunk_sizes × chunk_overlaps × top_ks × embedding_models

    All runs use the same dataset + LLM + prompt, varying only RAG parameters.
    Metrics used: rag_faithfulness, rag_hallucination, rag_answer_relevance, latency, cost.

    Body:
      collection_id:    str (DocumentCollection UUID)
      dataset_id:       str
      prompt_template_id: str (optional — uses first project prompt if omitted)
      chunk_sizes:      [256, 512, 1024]
      chunk_overlaps:   [64, 128]
      top_ks:           [3, 5]
      embedding_models: ["BAAI/bge-small-en-v1.5"]
      llm_model:        "gpt-4o-mini"
      llm_provider:     "openai"
      experiment_name:  "rag-config-comparison" (optional)
    """
    workspace_id     = uuid.UUID(token["workspace_id"])
    collection_id    = body.get("collection_id")
    dataset_id       = body["dataset_id"]
    chunk_sizes      = body.get("chunk_sizes",      [256, 512])
    chunk_overlaps   = body.get("chunk_overlaps",   [64])
    top_ks           = body.get("top_ks",           [3, 5])
    embedding_models = body.get("embedding_models", ["BAAI/bge-small-en-v1.5"])
    llm_model        = body.get("llm_model",        "gpt-4o-mini")
    llm_provider     = body.get("llm_provider",     "openai")
    experiment_name  = body.get("experiment_name",  "rag-config-comparison")
    prompt_id        = body.get("prompt_template_id")
    max_rows         = body.get("max_rows")

    # Validate dataset
    dataset = await db.get(Dataset, dataset_id)
    if not dataset:
        raise NotFoundError("Dataset not found")
    run_total_rows = min(dataset.row_count, int(max_rows)) if max_rows else dataset.row_count

    # Get or create a prompt template
    if not prompt_id:
        first_prompt = (await db.execute(
            select(PromptTemplate)
            .where(PromptTemplate.project_id == project_id)
            .limit(1)
        )).scalar_one_or_none()
        if not first_prompt:
            # Create a default RAG prompt
            first_prompt = PromptTemplate(
                id=uuid.uuid4(),
                project_id=project_id,
                name="rag-default-prompt",
                content="Answer the question using ONLY the context below.\n\nContext:\n{{context}}\n\nQuestion:\n{{input}}\n\nAnswer:",
                variables=["context", "input"],
                version=1,
            )
            db.add(first_prompt)
            await db.flush()
        prompt_id = str(first_prompt.id)

    # Create or reuse a RAG eval template
    existing_tmpl = (await db.execute(
        select(EvaluationTemplate)
        .where(EvaluationTemplate.name == "__rag_comparison_template__")
        .limit(1)
    )).scalar_one_or_none()

    if not existing_tmpl:
        existing_tmpl = EvaluationTemplate(
            id=uuid.uuid4(),
            workspace_id=workspace_id,
            name="__rag_comparison_template__",
            metric_configs=_RAG_METRICS,
        )
        db.add(existing_tmpl)
        await db.flush()
    eval_template_id = str(existing_tmpl.id)

    # Build all parameter combinations
    combos = list(itertools.product(chunk_sizes, chunk_overlaps, top_ks, embedding_models))
    launched_runs: list[dict[str, Any]] = []

    for chunk_size, chunk_overlap, top_k, emb_model in combos:
        config_label = f"chunk{chunk_size}-ov{chunk_overlap}-k{top_k}-{emb_model.split('/')[-1]}"

        # Create RAGConfiguration record
        rag_cfg = RAGConfiguration(
            id=uuid.uuid4(),
            workspace_id=workspace_id,
            collection_id=uuid.UUID(collection_id) if collection_id else None,
            name=config_label,
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            top_k=top_k,
            embedding_model=emb_model,
        )
        db.add(rag_cfg)

        # Create ModelConfiguration with RAG settings
        model_cfg = ModelConfiguration(
            id=uuid.uuid4(),
            workspace_id=workspace_id,
            name=f"rag-model-{config_label}",
            provider=LLMProvider(llm_provider),
            model_name=llm_model,
            extra_params={"temperature": 0.0},
            rag_enabled=True,
            rag_top_k=top_k,
            rag_chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            embedding_model=emb_model,
        )
        db.add(model_cfg)
        await db.flush()

        # Create EvaluationRun
        run = EvaluationRun(
            id=uuid.uuid4(),
            project_id=project_id,
            dataset_id=uuid.UUID(dataset_id),
            model_config_id=model_cfg.id,
            prompt_template_id=uuid.UUID(prompt_id),
            eval_template_id=existing_tmpl.id,
            status=RunStatus.pending,
            total_rows=run_total_rows,
            max_rows=int(max_rows) if max_rows else None,
            experiment_name=experiment_name,
            tags=["rag-comparison", f"chunk:{chunk_size}", f"k:{top_k}", emb_model.split("/")[-1]],
            run_config={
                "rag_comparison": True,
                "collection_id": collection_id,
                "chunk_size": chunk_size,
                "chunk_overlap": chunk_overlap,
                "top_k": top_k,
                "embedding_model": emb_model,
                "config_label": config_label,
            },
        )
        db.add(run)
        await db.flush()

        # Enqueue Celery task
        task = celery_app.send_task(
            "run_evaluation_pipeline",
            kwargs={"run_id": str(run.id), "workspace_id": str(workspace_id)},
        )
        run.celery_task_id = task.id
        launched_runs.append({
            "run_id":          str(run.id),
            "config_label":    config_label,
            "chunk_size":      chunk_size,
            "chunk_overlap":   chunk_overlap,
            "top_k":           top_k,
            "embedding_model": emb_model,
        })

    await db.commit()

    return {
        "experiment_name": experiment_name,
        "total_runs":      len(launched_runs),
        "combinations":    f"{len(chunk_sizes)}×{len(chunk_overlaps)}×{len(top_ks)}×{len(embedding_models)}",
        "runs":            launched_runs,
        "message":         f"Launched {len(launched_runs)} RAG comparison runs. Use /rag-comparison/rank to view results.",
    }


@rag_router.get(
    "/rag-comparison/rank",
    dependencies=[Depends(require_any_role)],
)
async def rank_rag_configs(
    project_id: uuid.UUID,
    run_ids: str = Query(
        description="Comma-separated run UUIDs to rank (get from /rag-comparison response)"
    ),
    db: AsyncSession = Depends(get_db_with_rls),
):
    """
    Rank RAG configurations by composite performance score.

    Composite score = 0.40 × rag_faithfulness
                    + 0.25 × rag_answer_relevance
                    + 0.20 × (1 - rag_hallucination)   ← lower is better
                    + 0.10 × latency_score              ← normalised 0–1
                    + 0.05 × cost_score                 ← normalised 0–1

    Returns runs ranked from best to worst, with the winning config highlighted.
    """
    try:
        ids = [r.strip() for r in run_ids.split(",") if r.strip()]
        if not ids:
            return {"rankings": [], "best_config": None}

        results = []
        # Batch-fetch all runs + their model configs once (avoid an N+1 db.get per run).
        _runs = (await db.execute(
            select(EvaluationRun).where(EvaluationRun.id.in_(ids)))).scalars().all()
        _run_by_id = {str(r.id): r for r in _runs}
        _cfg_ids = [r.model_config_id for r in _runs if r.model_config_id]
        _cfgs = (await db.execute(
            select(ModelConfiguration).where(ModelConfiguration.id.in_(_cfg_ids)))
        ).scalars().all() if _cfg_ids else []
        _cfg_by_id = {str(c.id): c for c in _cfgs}
        for rid in ids:
            run = _run_by_id.get(str(rid))
            if not run:
                continue

            config = run.run_config or {}
            status = run.status.value
            # model_config fetched up front (batched) — avoid relationship lazy-load
            fallback = _cfg_by_id.get(str(run.model_config_id)) if run.model_config_id else None

            if run.status == RunStatus.completed:
                metric_q = (await db.execute(text("""
                    SELECT metric_name, AVG(score) AS mean_score
                    FROM metric_scores ms
                    JOIN evaluation_results er ON er.id = ms.result_id
                    WHERE er.run_id = :rid
                    GROUP BY metric_name
                """), {"rid": rid})).fetchall()
                metrics = {r.metric_name: float(r.mean_score or 0) for r in metric_q}

                eff = (await db.execute(text("""
                    SELECT COALESCE(SUM(cost_usd),0)  AS total_cost,
                           COALESCE(AVG(latency_ms),0) AS mean_latency
                    FROM evaluation_results WHERE run_id = :rid
                """), {"rid": rid})).fetchone()
            else:
                metrics = {
                    "rag_faithfulness": 0,
                    "rag_hallucination": 0,
                    "rag_answer_relevance": 0,
                }
                eff = None

            results.append({
                "run_id":          rid,
                "status":          status,
                "config_label":    config.get("config_label") or (fallback and getattr(fallback, "name", rid[:8])) or rid[:8],
                "chunk_size":      config.get("chunk_size") or (fallback and getattr(fallback, "rag_chunk_size", None)),
                "chunk_overlap":   config.get("chunk_overlap") or (fallback and getattr(fallback, "chunk_overlap", None)),
                "top_k":           config.get("top_k") or (fallback and getattr(fallback, "rag_top_k", None)),
                "embedding_model": config.get("embedding_model") or (fallback and getattr(fallback, "embedding_model", None)),
                "rag_faithfulness":    metrics.get("rag_faithfulness", 0),
                "rag_hallucination":   metrics.get("rag_hallucination", 0),
                "rag_answer_relevance":metrics.get("rag_answer_relevance", 0),
                "mean_latency_ms": float(eff.mean_latency) if eff else 0,
                "total_cost_usd":  float(eff.total_cost)   if eff else 0,
            })

        if not results:
            return {"rankings": [], "best_config": None, "message": "No completed runs found"}

        # Normalise latency and cost (0=worst, 1=best)
        max_lat  = max(r["mean_latency_ms"] for r in results) or 1
        max_cost = max(r["total_cost_usd"]  for r in results) or 1

        for r in results:
            lat_score  = 1 - (r["mean_latency_ms"] / max_lat)
            cost_score = 1 - (r["total_cost_usd"]  / max_cost)
            # Composite score (weighted)
            r["composite_score"] = round(
                0.40 * r["rag_faithfulness"]
                + 0.25 * r["rag_answer_relevance"]
                + 0.20 * (1 - r["rag_hallucination"])
                + 0.10 * lat_score
                + 0.05 * cost_score,
                4,
            )
            r["latency_score"]   = round(lat_score, 4)
            r["cost_score"]      = round(cost_score, 4)

        # Sort best first
        rankings = sorted(results, key=lambda x: x["composite_score"], reverse=True)
        for i, r in enumerate(rankings):
            r["rank"] = i + 1

        best = rankings[0]
        return {
            "experiment": f"project/{project_id}",
            "total_configs": len(rankings),
            "rankings": rankings,
            "best_config": {
                "rank":            1,
                "config_label":    best["config_label"],
                "chunk_size":      best["chunk_size"],
                "chunk_overlap":   best["chunk_overlap"],
                "top_k":           best["top_k"],
                "embedding_model": best["embedding_model"],
                "composite_score": best["composite_score"],
                "rag_faithfulness":best["rag_faithfulness"],
                "rag_hallucination":best["rag_hallucination"],
            },
            "scoring_formula": (
                "composite = 0.40×faithfulness + 0.25×answer_relevance "
                "+ 0.20×(1−hallucination) + 0.10×latency_score + 0.05×cost_score"
            ),
        }
    except Exception as e:
        tb = traceback.format_exc()
        logging.exception("Error in rank_rag_configs")
        raise HTTPException(status_code=500, detail=tb)
