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
import uuid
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
def run_evaluation_pipeline(self: EvalTask, run_id: str, workspace_id: str | None = None) -> dict:
    loop = self.get_loop()
    return loop.run_until_complete(_run_pipeline(run_id, workspace_id))


async def _run_pipeline(run_id: str, workspace_id: str | None = None) -> dict:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
    from sqlalchemy import select, text as _text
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

    async def _set_workspace(session) -> None:
        """Set the RLS workspace context for this worker session so FORCE'd
        row-level security lets the worker read/write this run's tenant rows.
        No-op if workspace_id wasn't passed (pre-RLS-FORCE compatibility)."""
        if workspace_id:
            await session.execute(
                _text("SELECT set_config('app.workspace_id', :w, false)"),
                {"w": str(workspace_id)},
            )

    async def _resolve_ws_id() -> str | None:
        """Workspace id for webhook dispatch. Prefer the task arg; otherwise look
        it up via the run's project in a fresh session. We do NOT read
        run.project.workspace_id — that lazy-loads a relationship in the worker's
        async context and raises `greenlet_spawn has not been called`, which is
        why webhooks silently never fired."""
        if workspace_id:
            return str(workspace_id)
        async with Session() as ws_db:
            val = await ws_db.scalar(_text(
                "SELECT p.workspace_id FROM projects p "
                "JOIN evaluation_runs r ON r.project_id = p.id WHERE r.id = :rid"
            ), {"rid": run_id})
            return str(val) if val else None

    _VAR_PATTERN = re.compile(r"\{\{(\w+)\}\}")

    def compile_prompt(template: str, row) -> str:
        """Substitute {{input}}, {{expected_output}} and any {{metadata_key}};
        unknown variables are left literal (so a typo is visible, not silently
        blanked)."""
        md = row.metadata_ or {}

        def _sub(m):
            key = m.group(1)
            if key == "input":
                return row.input or ""
            if key == "expected_output":
                return row.expected_output or ""
            val = md.get(key)
            return str(val) if val is not None else m.group(0)

        return _VAR_PATTERN.sub(_sub, template)

    try:
        async with Session() as db:
            await _set_workspace(db)   # RLS context before any tenant-table access
            # ── Atomic single-flight claim (makes duplicate Celery workers safe) ──
            # Only the worker that flips pending→processing proceeds; a second
            # worker that received the same task (acks_late redelivery, or two
            # workers on the queue) claims nothing and exits — no double-processing,
            # no run stuck because two workers fought over it.
            claim = await db.execute(
                update(EvaluationRun)
                .where(EvaluationRun.id == run_id, EvaluationRun.status == RunStatus.pending)
                .values(status=RunStatus.processing, started_at=datetime.now(timezone.utc))
                .returning(EvaluationRun.id)
            )
            await db.commit()
            if claim.first() is None:
                existing = await db.get(EvaluationRun, run_id)
                if existing is None:
                    log.error("run_not_found", run_id=run_id)
                    return {"status": "error", "message": "Run not found"}
                log.info("run_already_claimed", run_id=run_id, status=existing.status.value)
                return {"status": "skipped", "reason": f"already {existing.status.value}"}

            run = await db.get(EvaluationRun, run_id)

            try:
                prompt_tmpl = await db.get(PromptTemplate, run.prompt_template_id)
                model_cfg = await db.get(ModelConfiguration, run.model_config_id)
                eval_tmpl = await db.get(EvaluationTemplate, run.eval_template_id)

                # ── PRD 7.3: Reproducibility — snapshot full config at run time ──
                # MERGE over the launch-time run_config (do NOT replace): the
                # rag-comparison flow stores `collection_id` here, and a plain
                # overwrite wiped it out → the worker never built the uploaded
                # DocumentCollection index and silently fell back to no-context.
                run.run_config = {
                    **(run.run_config or {}),
                    "snapshot_at":      datetime.now(timezone.utc).isoformat(),
                    "model_name":       model_cfg.model_name        if model_cfg   else None,
                    "provider":         model_cfg.provider.value    if model_cfg   else None,
                    "extra_params":     model_cfg.extra_params or {},
                    "base_url":         model_cfg.base_url           if model_cfg   else None,
                    "seed":             getattr(model_cfg, "seed", None),
                    "model_config_version": getattr(model_cfg, "version", None),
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
                # record the honest reproducibility guarantee (seed vs temperature_0 vs none)
                try:
                    llm_service._get_llm()  # builds the model + computes the repro plan
                    if getattr(llm_service, "repro", None):
                        run.run_config = {**(run.run_config or {}), "reproducibility": llm_service.repro}
                        await db.commit()
                except Exception as _repro_exc:
                    log.warning("repro_snapshot_failed", error=str(_repro_exc))
                rag_enabled = getattr(model_cfg, "rag_enabled", False)
                rag_service = (
                    RAGService(
                        chunk_size=getattr(model_cfg, "rag_chunk_size", 512),
                        chunk_overlap=getattr(model_cfg, "chunk_overlap", 64),
                        top_k=getattr(model_cfg, "rag_top_k", 3),
                    )
                    if rag_enabled else None
                )

                # If this run targets an UPLOADED DocumentCollection (the
                # "Upload PDF → RAG comparison" flow stores collection_id in
                # run_config), build ONE shared index from those documents now and
                # reuse it for every row. Without this the worker would ignore the
                # uploaded files and only index per-row HotpotQA metadata.context.
                collection_index = None
                collection_id = (run.run_config or {}).get("collection_id") if rag_enabled else None
                if rag_enabled and rag_service is not None and collection_id:
                    docs = (await db.execute(
                        select(Document).where(
                            Document.collection_id == uuid.UUID(str(collection_id))
                        )
                    )).scalars().all()
                    if docs:
                        collection_index = rag_service.build_index_from_paragraphs(
                            [d.content for d in docs],
                            titles=[d.filename for d in docs],
                            collection_name=str(collection_id),
                        )
                        log.info("rag_collection_index_built",
                                 collection_id=str(collection_id), documents=len(docs))
                    else:
                        log.warning("rag_collection_empty", collection_id=str(collection_id))
                evaluators = get_evaluators(eval_tmpl.metric_configs)
                pricing_map = await _load_pricing(db)  # DB pricing layered over static + local rates
                semaphore = asyncio.Semaphore(settings.evaluation_max_concurrency)

                async def process_row(row: DataRow) -> None:
                    async with semaphore:
                        # C2: a failure on ONE row (DB hiccup, commit conflict,
                        # unexpected None) must NOT abort the whole run. We isolate
                        # the row's work in a try, count it as failed if it blows
                        # up, and ALWAYS advance progress so the run can finish and
                        # never looks stuck. asyncio.gather(return_exceptions=True)
                        # below is the second line of defence.
                        row_is_error = False
                        try:
                            # Each row uses its own session to avoid concurrent flush conflicts
                            async with Session() as row_db:
                                await _set_workspace(row_db)   # RLS context for this session
                                compiled = compile_prompt(prompt_tmpl.content, row)
                                t0 = time.monotonic()

                                if rag_enabled and rag_service is not None:
                                    # Per-row context source, in priority order:
                                    #  1. uploaded DocumentCollection (shared index)
                                    #  2. HotpotQA structured metadata.context {title,sentences}
                                    #  3. DataRow.context — the per-row ground-truth context
                                    #     string used by GENERATED and standard RAG datasets.
                                    # (3) was previously IGNORED: the worker only read the
                                    # HotpotQA structure, so a generated RAG dataset got an
                                    # EMPTY index → empty retrieval → the model answered
                                    # "I don't know" to every row. C3: build off the loop.
                                    md_ctx = (row.metadata_ or {}).get("context")
                                    if collection_index is not None:
                                        index = collection_index
                                    elif isinstance(md_ctx, dict) and md_ctx.get("sentences"):
                                        index = await asyncio.to_thread(
                                            rag_service.build_index_from_hotpot_metadata,
                                            row.metadata_ or {})
                                    elif row.context:
                                        index = await asyncio.to_thread(
                                            rag_service.build_index_from_paragraphs,
                                            [row.context])
                                    else:
                                        index = None
                                        log.warning("rag_row_no_context",
                                                    run_id=run_id,
                                                    row_index=getattr(row, "row_index", None),
                                                    hint="RAG enabled but row has no collection, "
                                                         "no metadata.context, and no DataRow.context "
                                                         "→ model will likely answer 'I don't know'")
                                    if index is not None:
                                        llm_response = await rag_service.rag_complete(
                                            index, row.input, llm_service,
                                            reference=row.expected_output,
                                        )
                                    else:
                                        # No context to ground on — fall back to a plain
                                        # (non-RAG) call so the row still gets a real answer
                                        # instead of a forced "I don't know".
                                        llm_response = await llm_service.ainvoke(
                                            compiled, reference=row.expected_output)
                                else:
                                    # reference is used only by the mock provider (C6)
                                    llm_response = await llm_service.ainvoke(
                                        compiled, reference=row.expected_output
                                    )

                                # C4: split latency so the stored metric is CLEAN
                                # model-inference time, not contaminated by retrieval
                                # + index build. `latency_ms` from ainvoke is the LLM
                                # call alone; the wrapping clock is the total.
                                total_latency_ms = int((time.monotonic() - t0) * 1000)
                                inference_latency_ms = llm_response.get("latency_ms")
                                retrieval_latency_ms = None
                                if rag_enabled and inference_latency_ms is not None:
                                    retrieval_latency_ms = max(0, total_latency_ms - inference_latency_ms)
                                # The reported metric = inference latency (fair for
                                # model comparison); fall back to total if missing.
                                latency_ms = inference_latency_ms if inference_latency_ms is not None else total_latency_ms
                                llm_response["latency_breakdown"] = {
                                    "inference_ms": inference_latency_ms,
                                    "retrieval_ms": retrieval_latency_ms,
                                    "total_ms":     total_latency_ms,
                                }
                                retrieved_context = llm_response.get("retrieved_context")

                                cost = _compute_cost(
                                    model_cfg.provider.value,
                                    model_cfg.model_name,
                                    llm_response.get("input_tokens", 0),
                                    llm_response.get("output_tokens", 0),
                                    pricing_map,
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
                                eval_context["latency_ms"] = latency_ms              # inference (clean)
                                eval_context["total_latency_ms"] = total_latency_ms
                                eval_context["retrieval_latency_ms"] = retrieval_latency_ms
                                eval_context["cost_usd"] = cost
                                eval_context["input_tokens"] = llm_response.get("input_tokens", 0)
                                eval_context["output_tokens"] = llm_response.get("output_tokens", 0)
                                if retrieved_context:
                                    eval_context["retrieved_context"] = retrieved_context

                                # A row with NO valid output (LLM error or empty answer)
                                # must NOT be scored 0 — that fake 0 drags every mean down
                                # and makes results look "all zeros". Record NULL instead so
                                # the failed row is excluded from aggregates (no-fake-values).
                                _pred = llm_response.get("content")
                                _no_output = bool(llm_response.get("error", False)) or not (_pred or "").strip()
                                for evaluator in evaluators:
                                    if _no_output:
                                        row_db.add(MetricScore(
                                            result_id=result.id,
                                            metric_name=evaluator.metric_name,
                                            score=None,
                                            reasoning="not scored: model produced no output",
                                            raw_output={},
                                        ))
                                        continue
                                    try:
                                        score_val, reasoning, raw = await evaluator.evaluate(
                                            prediction=_pred,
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
                                row_is_error = bool(result.is_error)
                        except Exception as exc:
                            log.warning("row_processing_failed",
                                        run_id=run_id,
                                        row_index=getattr(row, "row_index", None),
                                        error=str(exc))
                            row_is_error = True

                        # Progress increment ALWAYS runs (own session), so a row
                        # error never leaves the run stuck below 100%.
                        try:
                            async with Session() as upd:
                                inc = {"processed_rows": EvaluationRun.processed_rows + 1}
                                if row_is_error:
                                    inc["failed_rows"] = EvaluationRun.failed_rows + 1
                                await upd.execute(
                                    update(EvaluationRun)
                                    .where(EvaluationRun.id == run_id)
                                    .values(**inc)
                                )
                                await upd.commit()
                        except Exception as exc:
                            log.warning("progress_update_failed", run_id=run_id, error=str(exc))

                # return_exceptions=True: even if a row somehow still raises, the
                # remaining rows complete instead of the whole run being cancelled.
                outcomes = await asyncio.gather(
                    *[process_row(row) for row in rows], return_exceptions=True
                )
                raised = [o for o in outcomes if isinstance(o, BaseException)]
                if raised:
                    log.warning("rows_raised_after_guard", run_id=run_id, count=len(raised))

                async with Session() as final_db:
                    r = await final_db.get(EvaluationRun, run_id)
                    if r:
                        r.status = RunStatus.completed
                        r.completed_at = datetime.now(timezone.utc)
                        await final_db.commit()

                log.info("run_completed", run_id=run_id, rows=len(rows))

                # Fire webhooks — non-blocking, dispatched to Celery
                try:
                    from app.workers.webhook import fire_webhooks_for_run
                    ws_id = await _resolve_ws_id()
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
                    ws_id = await _resolve_ws_id()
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


def _compute_cost(provider: str, model_name: str, input_tokens: int, output_tokens: int,
                  pricing: dict | None = None) -> float:
    """
    USD cost for one call. Pricing precedence: DB `model_pricing_configs`
    (passed as `pricing`) → static table (incl. local/self-hosted reference
    rates) → 0.0. Unknown models are logged so the gap is visible, not silent.
    """
    from app.services.cost import compute_cost, lookup_rate
    if lookup_rate(provider, model_name, pricing) is None:
        log.warning(
            "cost_model_unknown",
            provider=provider,
            model_name=model_name,
            hint="Add a model_pricing_configs row (or entry in services/cost.py) to track this model",
        )
    return compute_cost(provider, model_name, input_tokens, output_tokens, pricing)


async def _load_pricing(db) -> dict:
    """Build a {(provider, model): (in_rate, out_rate)} map from the DB pricing
    table, layered over the static defaults so DB rows override and local models
    still get reference rates."""
    from datetime import date
    from sqlalchemy import select as _select
    from app.models import ModelPricingConfig
    from app.services.cost import STATIC_PRICING

    pricing = dict(STATIC_PRICING)
    today = date.today()
    rows = (await db.scalars(_select(ModelPricingConfig))).all()
    for r in rows:
        if r.valid_from and r.valid_from > today:
            continue
        if r.valid_to and r.valid_to < today:
            continue
        pricing[(r.provider, r.model_name)] = (float(r.input_cost_per_1k), float(r.output_cost_per_1k))
    return pricing
