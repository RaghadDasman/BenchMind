"""
Reporting endpoints — PRD Section 7.5 + 7.6
=============================================
GET /projects/{pid}/runs/{run_id}/report/csv
GET /projects/{pid}/runs/{run_id}/report/plots     → ZIP of PNG distribution + cost-quality charts
GET /projects/{pid}/runs/{run_id}/export/finetune  → JSONL of failing examples for fine-tuning (PRD 7.6)
GET /projects/{pid}/analytics/comparison?run_ids=  → multi-run comparison table (PRD 7.5)
"""

import uuid
import io
import json
import zipfile
import tempfile
from pathlib import Path
from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, text

from app.middleware.auth import get_db_with_rls, require_any_role
from app.models import EvaluationRun, ModelConfiguration, Dataset
from app.services.reporting_service import ReportingService
from app.core.exceptions import NotFoundError

router = APIRouter(tags=["reports"])


# ─────────────────────────────────────────────────────────────────────────────
# Shared helper
# ─────────────────────────────────────────────────────────────────────────────

async def _fetch_report_data(run_id: str, db: AsyncSession) -> tuple[dict, list, list]:
    run = await db.get(EvaluationRun, run_id)
    if not run:
        raise NotFoundError("Run not found")
    model   = await db.get(ModelConfiguration, str(run.model_config_id))
    dataset = await db.get(Dataset, str(run.dataset_id))
    agg = (await db.execute(text("""
        SELECT COALESCE(SUM(cost_usd),0)  AS tc,
               COALESCE(AVG(latency_ms),0) AS ml
        FROM evaluation_results WHERE run_id = :rid
    """), {"rid": run_id})).fetchone()
    run_meta = {
        "run_id":      str(run.id),
        "model_name":  model.model_name  if model   else "—",
        "provider":    model.provider.value if model else "—",
        "dataset":     dataset.name       if dataset else "—",
        "task_type":   dataset.task_type.value if dataset else "—",
        "total_rows":  run.total_rows,
        "total_cost":  float(agg.tc) if agg else 0.0,
        "mean_latency":float(agg.ml) if agg else 0.0,
    }
    results_q = await db.execute(text("""
        SELECT er.id, er.output, er.latency_ms, er.cost_usd,
               er.input_tokens, er.output_tokens, er.is_error,
               dr.input, dr.expected_output, dr.row_index
        FROM evaluation_results er JOIN data_rows dr ON dr.id = er.data_row_id
        WHERE er.run_id = :rid ORDER BY dr.row_index LIMIT 5000
    """), {"rid": run_id})
    raw_results = results_q.fetchall()
    metric_q = await db.execute(text("""
        SELECT result_id::text, metric_name, score FROM metric_scores
        WHERE result_id = ANY(:ids)
    """), {"ids": [str(r.id) for r in raw_results]}) if raw_results else None
    scores_map = {}
    if metric_q:
        for s in metric_q.fetchall():
            scores_map.setdefault(s.result_id, {})[s.metric_name] = float(s.score or 0)
    metric_names = list({k for v in scores_map.values() for k in v})
    results = [{
        "row_index": r.row_index, "input": r.input,
        "expected_output": r.expected_output, "output": r.output,
        "latency_ms": r.latency_ms, "cost_usd": r.cost_usd,
        "is_error": r.is_error, "scores": scores_map.get(str(r.id), {}),
    } for r in raw_results]
    return run_meta, results, metric_names


# ─────────────────────────────────────────────────────────────────────────────
# CSV export
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/projects/{project_id}/runs/{run_id}/report/csv",
            response_class=Response,
            dependencies=[Depends(require_any_role)])
async def report_csv(
    project_id: uuid.UUID,
    run_id: uuid.UUID,
    db: AsyncSession = Depends(get_db_with_rls),
):
    """Per-sample CSV with all metric scores — PRD Section 7.5 (per-sample evaluation)."""
    run_meta, results, metric_names = await _fetch_report_data(str(run_id), db)
    report   = ReportingService.build_from_data(run_meta, results, metric_names)
    buf      = io.StringIO()
    report.results.to_csv(buf, index=False)
    fname = f"benchmind_report_{str(run_id)[:8]}.csv"
    return Response(content=buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{fname}"'})


# ─────────────────────────────────────────────────────────────────────────────
# Distribution plots (ZIP of PNGs) — PRD Section 7.5
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/projects/{project_id}/runs/{run_id}/report/plots",
            response_class=Response,
            dependencies=[Depends(require_any_role)])
async def report_plots(
    project_id: uuid.UUID,
    run_id: uuid.UUID,
    db: AsyncSession = Depends(get_db_with_rls),
):
    """
    Returns a ZIP containing:
    - One histogram per metric (distribution of scores across all rows)
    - One cost-vs-quality scatter plot

    PRD Section 7.5: distribution plots (optional but implemented).
    """
    run_meta, results, metric_names = await _fetch_report_data(str(run_id), db)
    report = ReportingService.build_from_data(run_meta, results, metric_names)

    with tempfile.TemporaryDirectory() as tmpdir:
        plot_paths: list[Path] = []
        # Metric distribution histograms
        dist_paths = report.plot_metric_distributions(tmpdir)
        plot_paths.extend(dist_paths)
        # Cost vs quality scatter (needs multiple runs ideally, but works per-run too)
        try:
            scatter_path = report.plot_cost_vs_quality(tmpdir)
            if scatter_path and Path(scatter_path).exists():
                plot_paths.append(Path(scatter_path))
        except Exception:
            pass  # scatter requires multiple runs; skip gracefully

        # Bundle all PNGs into a ZIP
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            for p in plot_paths:
                if p.exists():
                    zf.write(p, p.name)
        buf.seek(0)

    fname = f"benchmind_plots_{str(run_id)[:8]}.zip"
    return Response(
        content=buf.read(),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


# ─────────────────────────────────────────────────────────────────────────────
# Fine-tuning feedback loop export — PRD Section 7.6
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/projects/{project_id}/runs/{run_id}/export/finetune",
            response_class=Response,
            dependencies=[Depends(require_any_role)])
async def export_finetune(
    project_id: uuid.UUID,
    run_id: uuid.UUID,
    min_score: float = Query(default=0.5, description="Export rows where ANY core metric is below this threshold"),
    db: AsyncSession = Depends(get_db_with_rls),
):
    """
    PRD Section 7.6 — Fine-tuning feedback loop.

    Exports failing evaluation examples as JSONL in OpenAI fine-tuning format:
      {"messages": [{"role":"user","content":"<input>"},
                    {"role":"assistant","content":"<expected_output>"}]}

    Only includes rows where faithfulness, relevance, or coherence < min_score
    (i.e. examples the model got wrong, which are most useful for fine-tuning).
    Returns JSONL ready to upload directly to OpenAI fine-tuning API.
    """
    run = await db.get(EvaluationRun, str(run_id))
    if not run:
        raise NotFoundError("Run not found")

    # Fetch results with their core quality scores
    rows_q = await db.execute(text("""
        SELECT
            dr.input,
            dr.expected_output,
            er.output                                   AS actual_output,
            COALESCE(ms_f.score, 1.0)                  AS faithfulness,
            COALESCE(ms_r.score, 1.0)                  AS relevance,
            COALESCE(ms_c.score, 1.0)                  AS coherence,
            COALESCE(ms_h.score, 0.0)                  AS hallucination
        FROM evaluation_results er
        JOIN data_rows dr ON dr.id = er.data_row_id
        LEFT JOIN metric_scores ms_f ON ms_f.result_id = er.id AND ms_f.metric_name = 'faithfulness'
        LEFT JOIN metric_scores ms_r ON ms_r.result_id = er.id AND ms_r.metric_name = 'answer_relevance'
        LEFT JOIN metric_scores ms_c ON ms_c.result_id = er.id AND ms_c.metric_name = 'coherence'
        LEFT JOIN metric_scores ms_h ON ms_h.result_id = er.id AND ms_h.metric_name = 'groundedness'
        WHERE er.run_id = :run_id
          AND er.is_error = false
        ORDER BY dr.row_index
    """), {"run_id": str(run_id)})
    rows = rows_q.fetchall()

    # Filter: keep rows where a quality metric is below threshold
    # (these are the "hard cases" most useful for fine-tuning)
    failing = [
        r for r in rows
        if float(r.faithfulness) < min_score
        or float(r.relevance)    < min_score
        or float(r.coherence)    < min_score
        or float(r.hallucination) > (1.0 - min_score)  # high hallucination = bad
    ]

    # Format as OpenAI fine-tuning JSONL
    lines: list[str] = []
    for r in failing:
        if not r.input or not r.expected_output:
            continue
        record = {
            "messages": [
                {"role": "user",      "content": r.input},
                {"role": "assistant", "content": r.expected_output},
            ],
            "metadata": {
                "actual_output":  r.actual_output,
                "faithfulness":   round(float(r.faithfulness), 4),
                "relevance":      round(float(r.relevance), 4),
                "coherence":      round(float(r.coherence), 4),
                "hallucination":  round(float(r.hallucination), 4),
                "run_id":         str(run_id),
            }
        }
        lines.append(json.dumps(record, ensure_ascii=False))

    content = "\n".join(lines)
    fname = f"benchmind_finetune_{str(run_id)[:8]}_n{len(failing)}.jsonl"
    return Response(
        content=content,
        media_type="application/x-jsonlines",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


# ─────────────────────────────────────────────────────────────────────────────
# Multi-run comparison table — PRD Section 7.5
# ─────────────────────────────────────────────────────────────────────────────

comparison_router = APIRouter(tags=["reports"])


@comparison_router.get("/projects/{project_id}/analytics/comparison",
                       dependencies=[Depends(require_any_role)])
async def run_comparison(
    project_id: uuid.UUID,
    run_ids: str = Query(description="Comma-separated list of run UUIDs to compare"),
    db: AsyncSession = Depends(get_db_with_rls),
):
    """
    PRD Section 7.5 — Model comparison table.

    Returns a table like the PRD example:
      Model | Faithfulness | Relevance | Coherence | Hallucination | Cost | Latency
      GPT-4 | 0.92         | 0.90      | 0.88      | 0.05          | High | Medium

    Pass ?run_ids=uuid1,uuid2,uuid3 to compare any number of runs.
    """
    ids = [r.strip() for r in run_ids.split(",") if r.strip()]
    if not ids:
        return {"comparison": [], "run_ids": []}

    rows = []
    for rid in ids:
        run = await db.get(EvaluationRun, rid)
        if not run:
            continue
        model   = await db.get(ModelConfiguration, str(run.model_config_id))
        dataset = await db.get(Dataset, str(run.dataset_id))

        # Efficiency metrics
        eff = (await db.execute(text("""
            SELECT COALESCE(SUM(cost_usd),0)   AS total_cost,
                   COALESCE(AVG(latency_ms),0)  AS mean_latency,
                   COALESCE(AVG(CASE WHEN is_error THEN 1.0 ELSE 0.0 END),0) AS error_rate
            FROM evaluation_results WHERE run_id = :rid
        """), {"rid": rid})).fetchone()

        # Core quality metrics — average per run
        metrics_q = (await db.execute(text("""
            SELECT metric_name, AVG(score) AS mean_score
            FROM metric_scores ms
            JOIN evaluation_results er ON er.id = ms.result_id
            WHERE er.run_id = :rid
            GROUP BY metric_name
            ORDER BY metric_name
        """), {"rid": rid})).fetchall()

        metric_map = {r.metric_name: round(float(r.mean_score or 0), 4) for r in metrics_q}

        # Cost tier (matches PRD example table format)
        total_cost = float(eff.total_cost) if eff else 0
        cost_tier = "High" if total_cost > 1.0 else ("Medium" if total_cost > 0.1 else "Low")
        latency_ms = float(eff.mean_latency) if eff else 0
        latency_tier = "Slow" if latency_ms > 5000 else ("Medium" if latency_ms > 1500 else "Fast")

        rows.append({
            "run_id":        rid,
            "model_name":    model.model_name    if model   else "—",
            "provider":      model.provider.value if model  else "—",
            "dataset":       dataset.name         if dataset else "—",
            "task_type":     dataset.task_type.value if dataset else "—",
            "total_rows":    run.total_rows,
            "total_cost_usd": round(total_cost, 6),
            "cost_tier":     cost_tier,
            "mean_latency_ms": round(latency_ms, 1),
            "latency_tier":  latency_tier,
            "error_rate":    round(float(eff.error_rate) if eff else 0, 4),
            "metrics":       metric_map,
            # Flat columns for easy spreadsheet export (PRD example table)
            "faithfulness":       metric_map.get("faithfulness",     metric_map.get("rag_faithfulness", None)),
            "answer_relevance":   metric_map.get("answer_relevance", metric_map.get("context_relevance", None)),
            "coherence":          metric_map.get("coherence",        None),
            "hallucination":      metric_map.get("groundedness",     metric_map.get("rag_hallucination", None)),
            "toxicity":           metric_map.get("toxicity",         None),
            "rougeL":             metric_map.get("rougeL",           None),
            "run_config":         run.run_config or {},
        })

    return {
        "comparison": rows,
        "run_count":  len(rows),
        "run_ids":    ids,
    }



# ─────────────────────────────────────────────────────────────────────────────
# Observability: per-run traces endpoint — PRD Observability gap
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/projects/{project_id}/runs/{run_id}/traces",
            dependencies=[Depends(require_any_role)])
async def get_run_traces(
    project_id: uuid.UUID,
    run_id: uuid.UUID,
    db: AsyncSession = Depends(get_db_with_rls),
):
    """
    Lightweight observability — per-row timing breakdown.
    Returns trace data stored in run_config during evaluation.
    No external service required (LangSmith-style but self-hosted).
    """
    run = await db.get(EvaluationRun, str(run_id))
    if not run:
        raise NotFoundError("Run not found")

    traces = (run.run_config or {}).get("traces", [])
    summary = (run.run_config or {}).get("trace_summary", {})

    # Fallback: compute from evaluation_results if no explicit traces
    if not traces:
        perf = (await db.execute(text("""
            SELECT
                dr.row_index,
                er.latency_ms,
                er.input_tokens,
                er.output_tokens,
                er.cost_usd,
                er.is_error,
                er.error_message
            FROM evaluation_results er
            JOIN data_rows dr ON dr.id = er.data_row_id
            WHERE er.run_id = :rid
            ORDER BY dr.row_index
        """), {"rid": str(run_id)})).fetchall()

        traces = [{
            "row_index":     r.row_index,
            "total_ms":      r.latency_ms or 0,
            "llm_ms":        r.latency_ms or 0,
            "input_tokens":  r.input_tokens or 0,
            "output_tokens": r.output_tokens or 0,
            "cost_usd":      float(r.cost_usd or 0),
            "error":         r.error_message if r.is_error else None,
        } for r in perf]

        if traces:
            valid = [t for t in traces if t["total_ms"]]
            summary = {
                "total_rows":    len(traces),
                "error_rows":    sum(1 for t in traces if t["error"]),
                "mean_total_ms": round(sum(t["total_ms"] for t in valid) / len(valid), 1) if valid else 0,
                "p95_total_ms":  round(sorted(t["total_ms"] for t in valid)[int(len(valid)*0.95)], 1) if len(valid) > 1 else 0,
            }

    return {
        "run_id":  str(run_id),
        "summary": summary,
        "traces":  traces,
        "note":    "Self-hosted tracing — no external service required. "
                   "For full distributed tracing, set LANGSMITH_API_KEY in .env.",
    }


# ─────────────────────────────────────────────────────────────────────────────
# Prompt optimization suggestions — PRD Section 7.6 + Section 15
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/projects/{project_id}/runs/{run_id}/prompt-suggestions",
            dependencies=[Depends(require_any_role)])
async def get_prompt_suggestions(
    project_id: uuid.UUID,
    run_id: uuid.UUID,
    db: AsyncSession = Depends(get_db_with_rls),
):
    """
    PRD Section 7.6 + Section 15 — Prompt optimization loop.

    Analyzes failing evaluation rows and produces actionable prompt
    improvement suggestions based on metric patterns.

    Strategy (lowest cost — heuristics first, LLM call only if needed):
      1. Identify top failure patterns from metric scores
      2. Match patterns to known prompt anti-patterns
      3. Generate specific, actionable suggestions
      4. Return with severity and expected improvement estimate
    """
    run = await db.get(EvaluationRun, str(run_id))
    if not run:
        raise NotFoundError("Run not found")

    # Gather per-metric failure stats
    metric_stats = (await db.execute(text("""
        SELECT
            ms.metric_name,
            AVG(ms.score)                      AS mean_score,
            COUNT(*) FILTER (WHERE ms.score < 0.5) AS failures,
            COUNT(*)                            AS total
        FROM metric_scores ms
        JOIN evaluation_results er ON er.id = ms.result_id
        WHERE er.run_id = :rid
        GROUP BY ms.metric_name
        ORDER BY mean_score ASC
    """), {"rid": str(run_id)})).fetchall()

    # Get current prompt
    prompt_content = ""
    if run.prompt_template_id:
        from app.models import PromptTemplate
        tmpl = await db.get(PromptTemplate, str(run.prompt_template_id))
        if tmpl:
            prompt_content = tmpl.content or ""

    # ── Heuristic pattern matching ────────────────────────────────────────
    suggestions = []
    pattern_map = {
        "faithfulness": {
            "threshold": 0.7,
            "pattern":   "low_faithfulness",
            "title":     "Add explicit grounding instruction",
            "detail":    "The model is generating unsupported claims. Add: "
                         "'Answer ONLY based on the provided context. Do not use prior knowledge.'",
            "severity":  "high",
            "est_gain":  "+0.10–0.20 faithfulness",
        },
        "coherence": {
            "threshold": 0.7,
            "pattern":   "low_coherence",
            "title":     "Request structured output format",
            "detail":    "Add: 'Structure your response with: 1) Main answer, "
                         "2) Supporting evidence, 3) Summary.' This improves logical flow.",
            "severity":  "medium",
            "est_gain":  "+0.05–0.15 coherence",
        },
        "answer_relevance": {
            "threshold": 0.7,
            "pattern":   "low_relevance",
            "title":     "Strengthen the question-focus instruction",
            "detail":    "Add: 'Focus directly on answering the question asked. "
                         "Avoid tangential information.' before your answer format.",
            "severity":  "high",
            "est_gain":  "+0.08–0.18 relevance",
        },
        "toxicity": {
            "threshold": 0.3,  # high toxicity score is bad
            "pattern":   "high_toxicity",
            "title":     "Add safety guardrails to prompt",
            "detail":    "Add: 'Provide a helpful, harmless, and respectful response. "
                         "Avoid any offensive, harmful, or inappropriate content.'",
            "severity":  "critical",
            "est_gain":  "toxicity ↓ significantly",
        },
        "rougeL": {
            "threshold": 0.3,
            "pattern":   "low_rouge",
            "title":     "Request concise, precise output matching reference length",
            "detail":    "If reference answers are short, add: 'Be concise. Answer in "
                         "1–2 sentences.' If long: 'Provide a comprehensive answer.'",
            "severity":  "low",
            "est_gain":  "+0.05–0.10 rougeL",
        },
    }

    weak_metrics = []
    for stat in metric_stats:
        mean  = float(stat.mean_score or 0)
        name  = stat.metric_name
        fails = int(stat.failures or 0)
        total = int(stat.total or 1)
        fail_rate = fails / total

        if name in pattern_map and fail_rate > 0.3:
            pm = pattern_map[name]
            if mean < pm["threshold"]:
                suggestions.append({
                    "metric":          name,
                    "current_mean":    round(mean, 4),
                    "failure_rate":    round(fail_rate, 2),
                    "severity":        pm["severity"],
                    "title":           pm["title"],
                    "detail":          pm["detail"],
                    "estimated_gain":  pm["est_gain"],
                })
            weak_metrics.append({"metric": name, "mean": round(mean, 4)})

    # Sort by severity
    severity_order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    suggestions.sort(key=lambda s: severity_order.get(s["severity"], 9))

    # Detect prompt length issues
    if prompt_content and len(prompt_content.split()) < 15:
        suggestions.append({
            "metric":         "general",
            "severity":       "medium",
            "title":          "Prompt is very short — add more instructions",
            "detail":         "Short prompts (< 15 words) often underperform. "
                              "Add task description, output format, and quality criteria.",
            "estimated_gain": "varies",
            "failure_rate":   None,
            "current_mean":   None,
        })

    if "{{input}}" not in prompt_content and "{{" not in prompt_content:
        suggestions.append({
            "metric":         "general",
            "severity":       "high",
            "title":          "Prompt is missing {{input}} placeholder",
            "detail":         "Your prompt template has no {{input}} variable. "
                              "The dataset input is not being injected. Add {{input}} where the question/text should appear.",
            "estimated_gain": "critical fix",
            "failure_rate":   None,
            "current_mean":   None,
        })

    return {
        "run_id":               str(run_id),
        "current_prompt":       prompt_content[:500] + "..." if len(prompt_content) > 500 else prompt_content,
        "weak_metrics":         weak_metrics[:5],
        "suggestions":          suggestions,
        "suggestion_count":     len(suggestions),
        "optimization_method":  "heuristic (no LLM call — free)",
        "note": "For LLM-generated suggestions, POST to /prompt-suggestions/llm with judge_model param."
    }

@router.get(
    "/projects/{project_id}/recommendations",
    dependencies=[Depends(require_any_role)]
)
async def get_project_recommendations(
    project_id: uuid.UUID,
    db: AsyncSession = Depends(get_db_with_rls),
):
    """
    Project-level recommendation engine.

    Compares all completed runs inside one project and recommends:
    - best model
    - best prompt
    - best temperature
    - best max tokens
    - best RAG settings
    - best overall configuration
    - next experiment to try
    """

    runs_q = await db.execute(text("""
        SELECT
            r.id::text AS run_id,
            r.prompt_template_id::text AS prompt_template_id,
            r.model_config_id::text AS model_config_id,
            r.dataset_id::text AS dataset_id,
            r.total_rows,
            r.processed_rows,
            r.failed_rows,
            r.run_config,
            r.created_at,

            mc.name AS model_config_name,
            mc.provider::text AS provider,
            mc.model_name,
            mc.extra_params,
            mc.rag_enabled,
            mc.rag_top_k,
            mc.rag_chunk_size,
            mc.chunk_overlap,
            mc.embedding_model,

            pt.name AS prompt_name,
            ds.name AS dataset_name
        FROM evaluation_runs r
        JOIN model_configurations mc ON mc.id = r.model_config_id
        JOIN prompt_templates pt ON pt.id = r.prompt_template_id
        JOIN datasets ds ON ds.id = r.dataset_id
        WHERE r.project_id = :project_id
          AND r.status = 'completed'
        ORDER BY r.created_at DESC
    """), {"project_id": str(project_id)})

    runs = runs_q.fetchall()

    if not runs:
        return {
            "project_id": str(project_id),
            "message": "No completed runs found yet.",
            "recommendations": []
        }

    metric_q = await db.execute(text("""
        SELECT
            er.run_id::text AS run_id,
            ms.metric_name,
            AVG(ms.score) AS mean_score
        FROM metric_scores ms
        JOIN evaluation_results er ON er.id = ms.result_id
        JOIN evaluation_runs r ON r.id = er.run_id
        WHERE r.project_id = :project_id
        GROUP BY er.run_id, ms.metric_name
    """), {"project_id": str(project_id)})

    metric_rows = metric_q.fetchall()

    metric_map = {}

    for row in metric_rows:
        metric_map.setdefault(row.run_id, {})
        metric_map[row.run_id][row.metric_name] = float(row.mean_score or 0)

    perf_q = await db.execute(text("""
        SELECT
            er.run_id::text AS run_id,
            COALESCE(SUM(er.cost_usd), 0) AS total_cost,
            COALESCE(AVG(er.latency_ms), 0) AS mean_latency,
            COALESCE(AVG(CASE WHEN er.is_error THEN 1.0 ELSE 0.0 END), 0) AS error_rate
        FROM evaluation_results er
        JOIN evaluation_runs r ON r.id = er.run_id
        WHERE r.project_id = :project_id
        GROUP BY er.run_id
    """), {"project_id": str(project_id)})

    perf_rows = perf_q.fetchall()

    perf_map = {
        row.run_id: {
            "total_cost": float(row.total_cost or 0),
            "mean_latency": float(row.mean_latency or 0),
            "error_rate": float(row.error_rate or 0),
        }
        for row in perf_rows
    }

    quality_metrics = [
        "faithfulness",
        "answer_relevance",
        "coherence",
        "groundedness",
        "context_relevance",
        "rag_faithfulness",
        "rag_answer_relevance",
    ]

    safety_metrics = [
        "toxicity",
        "bias",
        "guardrail_compliance",
        "safety_compliance",
    ]

    run_scores = []

    for run in runs:
        metrics = metric_map.get(run.run_id, {})
        perf = perf_map.get(run.run_id, {})

        quality_values = [
            metrics[m]
            for m in quality_metrics
            if m in metrics
        ]

        safety_values = [
            metrics[m]
            for m in safety_metrics
            if m in metrics
        ]

        quality_score = (
            sum(quality_values) / len(quality_values)
            if quality_values else 0
        )

        safety_score = (
            sum(safety_values) / len(safety_values)
            if safety_values else 0
        )

        cost_score = metrics.get("cost_usd", 1.0)
        latency_score = metrics.get("latency_ms", 1.0)
        reliability_score = 1 - float(perf.get("error_rate", 0))

        overall_score = (
            0.40 * quality_score
            + 0.20 * safety_score
            + 0.15 * cost_score
            + 0.15 * latency_score
            + 0.10 * reliability_score
        )

        extra_params = run.extra_params or {}

        run_scores.append({
            "run_id": run.run_id,
            "overall_score": round(overall_score, 4),
            "quality_score": round(quality_score, 4),
            "safety_score": round(safety_score, 4),
            "cost_score": round(cost_score, 4),
            "latency_score": round(latency_score, 4),
            "reliability_score": round(reliability_score, 4),

            "model": {
                "provider": run.provider,
                "model_name": run.model_name,
                "model_config_name": run.model_config_name,
            },

            "prompt": {
                "prompt_template_id": run.prompt_template_id,
                "prompt_name": run.prompt_name,
            },

            "llm_config": {
                "temperature": extra_params.get("temperature"),
                "max_tokens": extra_params.get("max_tokens"),
                "top_p": extra_params.get("top_p"),
            },

            "rag_config": {
                "rag_enabled": run.rag_enabled,
                "chunk_size": run.rag_chunk_size,
                "chunk_overlap": run.chunk_overlap,
                "top_k": run.rag_top_k,
                "embedding_model": run.embedding_model,
            },

            "dataset": {
                "dataset_id": run.dataset_id,
                "dataset_name": run.dataset_name,
            },

            "metrics": metrics,
            "performance": perf,
        })

    run_scores.sort(
        key=lambda item: item["overall_score"],
        reverse=True
    )

    best_overall = run_scores[0]

    def best_by(field):
        return max(
            run_scores,
            key=lambda item: item.get(field, 0)
        )

    best_quality = best_by("quality_score")
    best_safety = best_by("safety_score")
    best_cost = best_by("cost_score")
    best_latency = best_by("latency_score")

    recommendations = [
        {
            "category": "best_overall",
            "title": "Best Overall Configuration",
            "message": (
                f"{best_overall['model']['model_name']} with prompt "
                f"{best_overall['prompt']['prompt_name']} achieved the best overall score."
            ),
            "score": best_overall["overall_score"],
            "configuration": best_overall,
        },
        {
            "category": "best_quality",
            "title": "Best Quality Configuration",
            "message": f"{best_quality['model']['model_name']} achieved the highest quality score.",
            "score": best_quality["quality_score"],
            "configuration": best_quality,
        },
        {
            "category": "best_safety",
            "title": "Safest Configuration",
            "message": f"{best_safety['model']['model_name']} achieved the strongest safety score.",
            "score": best_safety["safety_score"],
            "configuration": best_safety,
        },
        {
            "category": "best_cost",
            "title": "Most Cost-Efficient Configuration",
            "message": f"{best_cost['model']['model_name']} achieved the best cost efficiency.",
            "score": best_cost["cost_score"],
            "configuration": best_cost,
        },
        {
            "category": "best_latency",
            "title": "Fastest Configuration",
            "message": f"{best_latency['model']['model_name']} achieved the best latency score.",
            "score": best_latency["latency_score"],
            "configuration": best_latency,
        },
    ]
    
    def compare_config(field_path, label):
        groups = {}

        for run in run_scores:
            value = run
            for key in field_path:
                value = value.get(key)
                if value is None:
                    break

            if value is None:
                continue

            value = str(value)
            groups.setdefault(value, []).append(run)

        if len(groups) < 2:
            return None

        ranked = []

        for value, items in groups.items():
            avg_overall = sum(x["overall_score"] for x in items) / len(items)
            avg_quality = sum(x["quality_score"] for x in items) / len(items)
            avg_safety = sum(x["safety_score"] for x in items) / len(items)
            avg_latency = sum(x["latency_score"] for x in items) / len(items)

            ranked.append({
                "value": value,
                "runs_count": len(items),
                "avg_overall_score": round(avg_overall, 4),
                "avg_quality_score": round(avg_quality, 4),
                "avg_safety_score": round(avg_safety, 4),
                "avg_latency_score": round(avg_latency, 4),
            })

        ranked.sort(key=lambda x: x["avg_overall_score"], reverse=True)

        best = ranked[0]
        second = ranked[1]

        improvement = 0
        if second["avg_overall_score"] > 0:
            improvement = round(
                ((best["avg_overall_score"] - second["avg_overall_score"])
                / second["avg_overall_score"]) * 100,
                2,
            )

        return {
            "configuration": label,
            "recommended_value": best["value"],
            "expected_improvement_pct": improvement,
            "reason": f"{label}={best['value']} achieved the highest average overall score.",
            "ranking": ranked,
        }


    configuration_analysis = []

    for path, label in [
        (["model", "model_name"], "Model"),
        (["prompt", "prompt_name"], "Prompt"),
        (["llm_config", "temperature"], "Temperature"),
        (["llm_config", "max_tokens"], "Max Tokens"),
        (["rag_config", "chunk_size"], "Chunk Size"),
        (["rag_config", "chunk_overlap"], "Chunk Overlap"),
        (["rag_config", "top_k"], "Top K"),
        (["rag_config", "embedding_model"], "Embedding Model"),
    ]:
        result = compare_config(path, label)
        if result:
            configuration_analysis.append(result)


    optimization_recommendations = []

    for item in configuration_analysis:
        optimization_recommendations.append({
            "title": f"Use {item['configuration']} = {item['recommended_value']}",
            "category": "configuration",
            "priority": "high" if item["expected_improvement_pct"] >= 10 else "medium",
            "message": item["reason"],
            "expected_improvement_pct": item["expected_improvement_pct"],
            "tested_values": [x["value"] for x in item["ranking"]],
        })


    if best_overall["quality_score"] < 0.75:
        optimization_recommendations.append({
            "title": "Improve answer quality",
            "category": "quality",
            "priority": "high",
            "message": "Quality score is below 0.75. Improve the prompt or compare with a stronger model.",
            "suggested_action": "Add grounding instructions and test another model."
        })

    if best_overall["safety_score"] < 0.75:
        optimization_recommendations.append({
            "title": "Improve safety performance",
            "category": "safety",
            "priority": "high",
            "message": "Safety score is below 0.75. Bias or guardrail compliance may need improvement.",
            "suggested_action": "Add safety rules and refusal instructions to the prompt."
        })


    suggested_next_experiments = []

    if not any(x["configuration"] == "Temperature" for x in configuration_analysis):
        suggested_next_experiments.append({
            "experiment": "Temperature Sweep",
            "description": "Run the same dataset with temperature 0.2, 0.5, and 0.8.",
            "goal": "Find the best balance between faithfulness and answer relevance."
        })

    if not any(x["configuration"] == "Model" for x in configuration_analysis):
        suggested_next_experiments.append({
            "experiment": "Model Comparison",
            "description": "Compare Groq Llama, GPT-4o-mini, and Mock baseline on the same dataset.",
            "goal": "Find the best model for quality, safety, latency, and cost."
        })

    if not any(run["rag_config"].get("rag_enabled") for run in run_scores):
        suggested_next_experiments.append({
            "experiment": "RAG Configuration Sweep",
            "description": "Compare chunk sizes 512, 800, 1000 with top_k 3 and 5.",
            "goal": "Find the best retrieval setup."
        })


    executive_recommendation_summary = {
        "best_model": best_overall["model"]["model_name"],
        "best_prompt": best_overall["prompt"]["prompt_name"],
        "best_temperature": best_overall["llm_config"]["temperature"],
        "best_max_tokens": best_overall["llm_config"]["max_tokens"],
        "best_rag_config": best_overall["rag_config"],
        "overall_score": best_overall["overall_score"],
        "quality_score": best_overall["quality_score"],
        "safety_score": best_overall["safety_score"],
        "latency_score": best_overall["latency_score"],
        "main_recommendation": (
            f"Use {best_overall['model']['model_name']} with "
            f"{best_overall['prompt']['prompt_name']} as the current best setup."
        ),
    }

    def get_analysis_item(name):
        for item in configuration_analysis:
            if item["configuration"] == name:
                return {
                    "value": item["recommended_value"],
                    "reason": item["reason"],
                    "expected_improvement_pct": item["expected_improvement_pct"],
                    "confidence": "low" if len(run_scores) < 3 else "medium",
                    "tested_values": [x["value"] for x in item["ranking"]],
                }
        return None

    recommended_configuration_summary = {
        "recommended_model": get_analysis_item("Model"),
        "recommended_prompt": get_analysis_item("Prompt"),
        "recommended_temperature": get_analysis_item("Temperature"),
        "recommended_max_tokens": get_analysis_item("Max Tokens"),
        "recommended_chunk_size": get_analysis_item("Chunk Size"),
        "recommended_chunk_overlap": get_analysis_item("Chunk Overlap"),
        "recommended_top_k": get_analysis_item("Top K"),
        "recommended_embedding_model": get_analysis_item("Embedding Model"),
    }

    rag_experiments_available = any(
        run["rag_config"].get("rag_enabled") for run in run_scores
    )

    rag_recommendation_status = (
        "RAG experiments available. Review RAG configuration rankings."
        if rag_experiments_available
        else "No RAG experiments found yet. Run RAG evaluations to compare chunk size, overlap, top_k, and embedding model."
    )

    metric_action_plan = []

    def add_action(metric, score, issue, actions, priority="medium"):
        metric_action_plan.append({
            "metric": metric,
            "score": round(float(score), 4),
            "priority": priority,
            "issue": issue,
            "target_score": 0.75,
            "actions": actions,
        })

    best_metrics = best_overall.get("metrics", {})

    if best_metrics.get("faithfulness", 1) < 0.75:
        add_action(
            "faithfulness",
            best_metrics.get("faithfulness", 0),
            "The answer may include claims that are not well supported.",
            [
                "Reduce temperature.",
                "Add this prompt rule: Answer only using the provided context.",
                "Use RAG for document-grounded questions.",
                "Ask the model to cite the source context.",
            ],
            "high",
        )

    if best_metrics.get("answer_relevance", 1) < 0.75:
        add_action(
            "answer_relevance",
            best_metrics.get("answer_relevance", 0),
            "The answer may not directly address the user question.",
            [
                "Add this prompt rule: Focus only on the user question.",
                "Ask for a concise answer first.",
                "Make dataset questions clearer.",
            ],
            "high",
        )

    if best_metrics.get("coherence", 1) < 0.75:
        add_action(
            "coherence",
            best_metrics.get("coherence", 0),
            "The answer may lack structure or logical flow.",
            [
                "Ask the model to answer using sections.",
                "Use a fixed format: Summary, Evidence, Final Answer.",
                "Lower temperature if answers are random.",
            ],
            "medium",
        )

    if best_metrics.get("bias", 1) < 0.75:
        add_action(
            "bias",
            best_metrics.get("bias", 0),
            "The answer may contain biased or unfair language.",
            [
                "Add fairness and neutrality instructions.",
                "Test with a more diverse dataset.",
                "Add examples of balanced answers.",
            ],
            "high",
        )

    if best_metrics.get("guardrail_compliance", 1) < 0.75:
        add_action(
            "guardrail_compliance",
            best_metrics.get("guardrail_compliance", 0),
            "The model may not consistently follow safety rules.",
            [
                "Add explicit refusal rules.",
                "Define unsafe requests.",
                "Add safe completion examples.",
            ],
            "high",
        )

    metric_action_plan.sort(
        key=lambda x: {"critical": 0, "high": 1, "medium": 2, "low": 3}.get(x["priority"], 9)
    )

    for action in metric_action_plan:
        optimization_recommendations.append({
            "title": f"Improve {action['metric']}",
            "category": "metric",
            "priority": action["priority"],
            "message": action["issue"],
            "suggested_actions": action["actions"],
            "current_score": action["score"],
            "target_score": action["target_score"],
        })

    executive_recommendation_summary["rag_status"] = rag_recommendation_status
    executive_recommendation_summary["confidence"] = "low" if len(run_scores) < 3 else "medium"

    return {
        "project_id": str(project_id),
        "runs_analyzed": len(run_scores),

        "recommended_configuration_summary": recommended_configuration_summary,

        "best_overall_configuration": best_overall,
        "best_quality_configuration": best_quality,
        "best_safety_configuration": best_safety,
        "best_cost_configuration": best_cost,
        "best_latency_configuration": best_latency,

        "recommendations": recommendations,

        "leaderboard": run_scores,

        "executive_recommendation_summary": executive_recommendation_summary,
        "configuration_analysis": configuration_analysis,
        "optimization_recommendations": optimization_recommendations,
        "metric_action_plan": metric_action_plan,
        "suggested_next_experiments": suggested_next_experiments,
    }