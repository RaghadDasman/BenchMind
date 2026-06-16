"""
run_evaluation_pipeline — the core async evaluation task.

Execution flow:
  1. Load run config (prompt, dataset rows, model config, eval template)
  2. For each data row (batched, respecting concurrency limits):
     a. Compile prompt with row.input
     b. Call LLM via unified gateway
     c. Store EvaluationResult (output, latency, tokens, cost)
     d. Run evaluator suite → store MetricScore per metric
  3. Update run.status = completed / failed
  4. Fire webhook if configured
"""

import asyncio
import time
from datetime import datetime, timezone

import structlog
from celery import Task
from sqlalchemy import update

from app.workers.celery_app import celery_app
from app.config import get_settings

log = structlog.get_logger()
settings = get_settings()


class EvalTask(Task):
    abstract = True
    _loop: asyncio.AbstractEventLoop | None = None

    def get_loop(self) -> asyncio.AbstractEventLoop:
        if self._loop is None or self._loop.is_closed():
            self._loop = asyncio.new_event_loop()
        return self._loop


@celery_app.task(
    bind=True,
    base=EvalTask,
    name="run_evaluation_pipeline",
    max_retries=0,
)
def run_evaluation_pipeline(self: EvalTask, run_id: str) -> dict:
    loop = self.get_loop()
    return loop.run_until_complete(_run_pipeline(run_id))


async def _run_pipeline(run_id: str) -> dict:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
    from sqlalchemy import select
    from app.models import (
        EvaluationRun, EvaluationResult, MetricScore,
        DataRow, PromptTemplate, ModelConfiguration,
        EvaluationTemplate, RunStatus, ModelPricingConfig,
        Document,
    )
    from app.evaluators.registry import get_evaluators
    from app.services.langchain_service import LangChainService
    from app.services.rag_service import RAGService
    import re

    engine = create_async_engine(settings.database_url, pool_pre_ping=True)
    Session = async_sessionmaker(engine, expire_on_commit=False)

    _VAR_PATTERN = re.compile(r"\{\{(\w+)\}\}")

    def compile_prompt(template: str, row_input: str) -> str:
        return template.replace("{{input}}", row_input)

    try:
        async with Session() as db:
            run = await db.get(EvaluationRun, run_id)
            if not run:
                log.error("run_not_found", run_id=run_id)
                return {"status": "error", "message": "Run not found"}

            run.status = RunStatus.processing
            run.started_at = datetime.now(timezone.utc)
            await db.commit()

            try:
                prompt_tmpl = await db.get(PromptTemplate, run.prompt_template_id)
                model_cfg = await db.get(ModelConfiguration, run.model_config_id)
                eval_tmpl = await db.get(EvaluationTemplate, run.eval_template_id)

                # ── PRD 7.3: Reproducibility — snapshot full config at run time ──
                run.run_config = {
                    "snapshot_at":      datetime.now(timezone.utc).isoformat(),
                    "model_name":       model_cfg.model_name        if model_cfg   else None,
                    "provider":         model_cfg.provider.value    if model_cfg   else None,
                    "extra_params":     model_cfg.extra_params or {},
                    "base_url":         model_cfg.base_url           if model_cfg   else None,
                    "rag_enabled":      getattr(model_cfg, "rag_enabled", False),
                    "rag_top_k":        getattr(model_cfg, "rag_top_k", 3),
                    "prompt_template":  prompt_tmpl.content          if prompt_tmpl else None,
                    "eval_metrics":     [m.get("metric") for m in (eval_tmpl.metric_configs or [])] if eval_tmpl else [],
                }
                await db.commit()

                q = (
                    select(DataRow)
                    .where(DataRow.dataset_id == run.dataset_id)
                    .order_by(DataRow.row_index)
                )
                if run.max_rows:
                    q = q.limit(run.max_rows)
                rows = (await db.scalars(q)).all()

                llm_service = LangChainService(model_cfg)
                rag_enabled = getattr(model_cfg, "rag_enabled", False)
                rag_service = (
                    RAGService(
                        chunk_size=getattr(model_cfg, "rag_chunk_size", 512),
                        chunk_overlap=getattr(model_cfg, "chunk_overlap", 64),
                        top_k=getattr(model_cfg, "rag_top_k", 3),
                    )
                    if rag_enabled else None
                )
                evaluators = get_evaluators(eval_tmpl.metric_configs)
                semaphore = asyncio.Semaphore(settings.evaluation_max_concurrency)

                async def process_row(row: DataRow) -> None:
                    async with semaphore:
                        # Each row uses its own session to avoid concurrent flush conflicts
                        async with Session() as row_db:
                            compiled = compile_prompt(prompt_tmpl.content, row.input)
                            t0 = time.monotonic()

                            if rag_enabled and rag_service is not None:
                                run_config = run.run_config or {}
                                collection_id = run_config.get("collection_id")

                                if collection_id:
                                    docs = (
                                        await row_db.scalars(
                                            select(Document)
                                            .where(Document.collection_id == uuid.UUID(collection_id))
                                            .order_by(Document.created_at)
                                        )
                                    ).all()

                                    index = rag_service.build_index_from_document_records(
                                        documents=docs,
                                        collection_name=f"collection_{collection_id}",
                                    )
                                else:
                                    index = rag_service.build_index_from_hotpot_metadata(
                                        row.metadata_ or {}
                                    )

                                llm_response = await rag_service.rag_complete(
                                    index, row.input, llm_service
                                )
                            else:
                                llm_response = await llm_service.ainvoke(compiled)

                            latency_ms = int((time.monotonic() - t0) * 1000)
                            retrieved_context = llm_response.get("retrieved_context")

                            cost = _compute_cost(
                                model_cfg.provider.value,
                                model_cfg.model_name,
                                llm_response.get("input_tokens", 0),
                                llm_response.get("output_tokens", 0),
                            )

                            result = EvaluationResult(
                                run_id=run.id,
                                data_row_id=row.id,
                                output=llm_response.get("content"),
                                raw_response=llm_response,
                                latency_ms=latency_ms,
                                input_tokens=llm_response.get("input_tokens"),
                                output_tokens=llm_response.get("output_tokens"),
                                cost_usd=cost,
                                is_error=llm_response.get("error", False),
                                error_message=llm_response.get("error_message"),
                            )
                            row_db.add(result)
                            await row_db.flush()

                            eval_context = dict(row.metadata_ or {})
                            eval_context["input"] = row.input
                            eval_context["latency_ms"] = latency_ms
                            eval_context["cost_usd"] = cost
                            eval_context["input_tokens"] = llm_response.get("input_tokens", 0)
                            eval_context["output_tokens"] = llm_response.get("output_tokens", 0)
                            if retrieved_context:
                                eval_context["retrieved_context"] = retrieved_context

                            for evaluator in evaluators:
                                try:
                                    score_val, reasoning, raw = await evaluator.evaluate(
                                        prediction=llm_response.get("content", ""),
                                        reference=row.expected_output,
                                        context=eval_context,
                                    )
                                    metric = MetricScore(
                                        result_id=result.id,
                                        metric_name=evaluator.metric_name,
                                        score=score_val,
                                        reasoning=reasoning,
                                        raw_output=raw,
                                    )
                                    row_db.add(metric)
                                except Exception as exc:
                                    log.warning("evaluator_failed", metric=evaluator.metric_name, error=str(exc))

                            await row_db.commit()

                            # Atomic progress increment
                            async with Session() as upd:
                                inc = {"processed_rows": EvaluationRun.processed_rows + 1}
                                if result.is_error:
                                    inc["failed_rows"] = EvaluationRun.failed_rows + 1
                                await upd.execute(
                                    update(EvaluationRun)
                                    .where(EvaluationRun.id == run_id)
                                    .values(**inc)
                                )
                                await upd.commit()

                await asyncio.gather(*[process_row(row) for row in rows])

                async with Session() as final_db:
                    r = await final_db.get(EvaluationRun, run_id)
                    if r:
                        r.status = RunStatus.completed
                        r.completed_at = datetime.now(timezone.utc)
                        workspace_id = str(r.workspace_id) if hasattr(r, "workspace_id") else None
                        await final_db.commit()

                log.info("run_completed", run_id=run_id, rows=len(rows))

                # Fire webhooks — non-blocking, dispatched to Celery
                try:
                    from app.workers.webhook import fire_webhooks_for_run
                    ws_id = str(run.project.workspace_id) if hasattr(run, "project") else None
                    if ws_id:
                        await fire_webhooks_for_run(
                            workspace_id=ws_id,
                            run_id=run_id,
                            event="run.completed",
                            extra={"rows_processed": len(rows)},
                        )
                except Exception as wh_exc:
                    log.warning("webhook_fire_error", run_id=run_id, error=str(wh_exc))

                return {"status": "completed", "run_id": run_id, "rows": len(rows)}

            except Exception as exc:
                log.exception("run_failed", run_id=run_id, error=str(exc))
                async with Session() as err_db:
                    r = await err_db.get(EvaluationRun, run_id)
                    if r:
                        r.status = RunStatus.failed
                        r.error_message = str(exc)
                        r.completed_at = datetime.now(timezone.utc)
                        await err_db.commit()

                # Fire failure webhook — non-blocking
                try:
                    from app.workers.webhook import fire_webhooks_for_run
                    ws_id = str(run.project.workspace_id) if hasattr(run, "project") else None
                    if ws_id:
                        await fire_webhooks_for_run(
                            workspace_id=ws_id,
                            run_id=run_id,
                            event="run.failed",
                            extra={"error": str(exc)},
                        )
                except Exception as wh_exc:
                    log.warning("webhook_fire_error", run_id=run_id, error=str(wh_exc))

                raise
    finally:
        await engine.dispose()


def _compute_cost(provider: str, model_name: str, input_tokens: int, output_tokens: int) -> float:
    """
    Look up pricing from the in-process cache. Falls back to zero if no pricing
    record exists — cost tracking will flag the gap rather than silently wrong.
    """
    PRICING: dict[tuple[str, str], tuple[float, float]] = {
        ("openai", "gpt-4o"):                  (0.005, 0.015),
        ("openai", "gpt-4o-mini"):             (0.00015, 0.0006),
        ("anthropic", "claude-sonnet-4-6"):    (0.003, 0.015),
        ("anthropic", "claude-opus-4-6"):      (0.015, 0.075),
        ("anthropic", "claude-haiku-4-5-20251001"): (0.00025, 0.00125),
    }
    key = (provider, model_name)
    if key not in PRICING:
        log.warning(
            "cost_model_unknown",
            provider=provider,
            model_name=model_name,
            hint="Add this model to the PRICING table in tasks.py to track costs accurately",
        )
    input_rate, output_rate = PRICING.get(key, (0.0, 0.0))
    return (input_tokens / 1000 * input_rate) + (output_tokens / 1000 * output_rate)
