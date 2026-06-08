import uuid
from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, text

from app.middleware.auth import get_db_with_rls, require_member_or_above, require_any_role
from app.middleware.rate_limit import limiter
from app.models import EvaluationRun, EvaluationResult, MetricScore, Dataset, RunStatus
from app.schemas import (
    RunCreate, RunResponse, RunProgressResponse, Page,
    RunAnalytics, MetricSummary, ComparativeAnalytics,
)
from app.core.exceptions import NotFoundError
from app.workers.celery_app import celery_app

router = APIRouter(prefix="/projects/{project_id}/runs", tags=["evaluations"])


@router.post("/", response_model=RunResponse, status_code=202,
             dependencies=[Depends(require_member_or_above)])
@limiter.limit("30/minute")
async def create_run(
    request: Request,
    project_id: uuid.UUID,
    body: RunCreate,
    db: AsyncSession = Depends(get_db_with_rls),
):
    """Trigger a new evaluation run. Returns 202 immediately with a run_id."""
    dataset = await db.get(Dataset, body.dataset_id)
    if not dataset:
        raise NotFoundError("Dataset not found")

    run = EvaluationRun(
        project_id=project_id,
        prompt_template_id=body.prompt_template_id,
        dataset_id=body.dataset_id,
        model_config_id=body.model_config_id,
        eval_template_id=body.eval_template_id,
        total_rows=min(dataset.row_count, body.max_rows) if body.max_rows else dataset.row_count,
        max_rows=body.max_rows,
        status=RunStatus.pending,
    )
    db.add(run)
    await db.commit()
    await db.refresh(run)

    # Dispatch async Celery task
    task = celery_app.send_task(
        "run_evaluation_pipeline",
        kwargs={"run_id": str(run.id)},
    )
    run.celery_task_id = task.id
    await db.commit()
    await db.refresh(run)
    return run


@router.get("/", response_model=Page[RunResponse],
            dependencies=[Depends(require_any_role)])
async def list_runs(
    project_id: uuid.UUID,
    status: RunStatus | None = None,
    page: int = 1,
    page_size: int = 20,
    db: AsyncSession = Depends(get_db_with_rls),
):
    q = select(EvaluationRun).where(EvaluationRun.project_id == project_id)
    if status:
        q = q.where(EvaluationRun.status == status)
    q = q.order_by(EvaluationRun.created_at.desc())
    total = await db.scalar(select(func.count()).select_from(q.subquery()))
    items = (await db.scalars(q.offset((page - 1) * page_size).limit(page_size))).all()
    return Page(items=items, total=total, page=page, page_size=page_size, pages=-(-total // page_size))


@router.get("/{run_id}", response_model=RunResponse,
            dependencies=[Depends(require_any_role)])
async def get_run(
    project_id: uuid.UUID,
    run_id: uuid.UUID,
    db: AsyncSession = Depends(get_db_with_rls),
):
    run = await db.scalar(
        select(EvaluationRun).where(
            EvaluationRun.id == run_id,
            EvaluationRun.project_id == project_id,
        )
    )
    if not run:
        raise NotFoundError("Run not found")
    return run


@router.get("/{run_id}/progress", response_model=RunProgressResponse,
            dependencies=[Depends(require_any_role)])
async def get_progress(
    project_id: uuid.UUID,
    run_id: uuid.UUID,
    db: AsyncSession = Depends(get_db_with_rls),
):
    run = await db.scalar(
        select(EvaluationRun).where(
            EvaluationRun.id == run_id,
            EvaluationRun.project_id == project_id,
        )
    )
    if not run:
        raise NotFoundError("Run not found")

    progress_pct = (run.processed_rows / run.total_rows * 100) if run.total_rows else 0
    return RunProgressResponse(
        run_id=run.id,
        status=run.status,
        progress_pct=round(progress_pct, 1),
        processed_rows=run.processed_rows,
        total_rows=run.total_rows,
        failed_rows=run.failed_rows,
        estimated_seconds_remaining=None,
    )


@router.get("/{run_id}/analytics", response_model=RunAnalytics,
            dependencies=[Depends(require_any_role)])
async def get_run_analytics(
    project_id: uuid.UUID,
    run_id: uuid.UUID,
    db: AsyncSession = Depends(get_db_with_rls),
):
    # Aggregate cost + latency from evaluation_results
    agg = await db.execute(
        text("""
            SELECT
                COALESCE(SUM(cost_usd), 0)          AS total_cost,
                COALESCE(AVG(latency_ms), 0)         AS mean_latency,
                COALESCE(PERCENTILE_CONT(0.95) WITHIN GROUP (ORDER BY latency_ms), 0) AS p95_latency,
                COALESCE(AVG(CASE WHEN is_error THEN 1.0 ELSE 0.0 END), 0) AS error_rate
            FROM evaluation_results
            WHERE run_id = :run_id
        """),
        {"run_id": str(run_id)},
    )
    row = agg.fetchone()

    # Per-metric aggregates
    metric_rows = await db.execute(
        text("""
            SELECT
                ms.metric_name,
                AVG(ms.score)                                                        AS mean,
                PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY ms.score)               AS median,
                PERCENTILE_CONT(0.95) WITHIN GROUP (ORDER BY ms.score)              AS p95,
                MIN(ms.score)                                                        AS min,
                MAX(ms.score)                                                        AS max,
                COUNT(*)                                                             AS cnt
            FROM metric_scores ms
            JOIN evaluation_results er ON er.id = ms.result_id
            WHERE er.run_id = :run_id
            GROUP BY ms.metric_name
        """),
        {"run_id": str(run_id)},
    )

    return RunAnalytics(
        run_id=run_id,
        total_cost_usd=float(row.total_cost),
        mean_latency_ms=float(row.mean_latency),
        p95_latency_ms=float(row.p95_latency),
        error_rate=float(row.error_rate),
        metric_summaries=[
            MetricSummary(
                metric_name=r.metric_name,
                mean=float(r.mean or 0),
                median=float(r.median or 0),
                p95=float(r.p95 or 0),
                min=float(r.min or 0),
                max=float(r.max or 0),
                count=int(r.cnt),
            )
            for r in metric_rows.fetchall()
        ],
    )


# ─────────────────────────────────────────────────────────────────────────────
# Experiment tracking — PRD Section 9 Advanced Features (W&B-style grouping)
# ─────────────────────────────────────────────────────────────────────────────

experiments_router = APIRouter(
    prefix="/projects/{project_id}/experiments",
    tags=["experiments"],
)


@experiments_router.get("/", dependencies=[Depends(require_any_role)])
async def list_experiments(
    project_id: uuid.UUID,
    db: AsyncSession = Depends(get_db_with_rls),
):
    """
    PRD Section 9 Advanced — Experiment tracking (similar to Weights & Biases).

    Groups runs by experiment_name and returns aggregate stats:
    best model, best faithfulness score, run count, latest run.
    """
    rows = (await db.execute(text("""
        SELECT
            COALESCE(er.experiment_name, '(untagged)')              AS experiment_name,
            COUNT(er.id)                                            AS run_count,
            MAX(er.created_at)                                      AS latest_run,
            mc.model_name                                           AS best_model,
            AVG(ms.score) FILTER (WHERE ms.metric_name = 'faithfulness') AS best_faithfulness
        FROM evaluation_runs er
        LEFT JOIN model_configurations mc ON mc.id = er.model_config_id
        LEFT JOIN evaluation_results ev   ON ev.run_id = er.id
        LEFT JOIN metric_scores ms        ON ms.result_id = ev.id
        WHERE er.project_id = :pid
          AND er.status = 'completed'
        GROUP BY er.experiment_name, mc.model_name
        ORDER BY latest_run DESC NULLS LAST
    """), {"pid": str(project_id)})).fetchall()

    return {
        "project_id":  str(project_id),
        "experiments": [
            {
                "experiment_name":   r.experiment_name,
                "run_count":         int(r.run_count),
                "latest_run":        r.latest_run.isoformat() if r.latest_run else None,
                "best_model":        r.best_model,
                "best_faithfulness": round(float(r.best_faithfulness), 4) if r.best_faithfulness else None,
            }
            for r in rows
        ],
        "total_experiments": len(rows),
    }
