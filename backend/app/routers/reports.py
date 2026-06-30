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
from app.services.finetune import build_sft_records, build_preference_records, to_jsonl
from app.services.recommendation import recommend
from app.services.regression_gate import compare_runs, verdict_line
from app.core.exceptions import NotFoundError

router = APIRouter(tags=["reports"])


# Shared query: per-row gold/actual outputs + core quality scores for a run.
_SCORED_ROWS_SQL = text("""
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
""")


async def _fetch_scored_rows(db: AsyncSession, run_id) -> list:
    res = await db.execute(_SCORED_ROWS_SQL, {"run_id": str(run_id)})
    return res.fetchall()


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

    rows = await _fetch_scored_rows(db, run_id)
    records = build_sft_records(rows, min_score, run_id=str(run_id))
    fname = f"benchmind_finetune_{str(run_id)[:8]}_n{len(records)}.jsonl"
    return Response(
        content=to_jsonl(records),
        media_type="application/x-jsonlines",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@router.get("/projects/{project_id}/runs/{run_id}/export/preference",
            response_class=Response,
            dependencies=[Depends(require_any_role)])
async def export_preference(
    project_id: uuid.UUID,
    run_id: uuid.UUID,
    min_score: float = Query(default=0.5, description="Export rows where ANY core metric is below this threshold"),
    db: AsyncSession = Depends(get_db_with_rls),
):
    """
    PRD §7.6 / §15 — Preference (DPO/ORPO) dataset from the eval feedback loop.

    Uses the platform's unique signal: for each failing example we have the
    model's own low-scored output (rejected) and the gold output (chosen):
        {"prompt": "<input>", "chosen": "<gold>", "rejected": "<actual>", "metadata": {...}}

    Ready to feed a DPO trainer. Strictly more informative than SFT here: it
    teaches the model what to STOP saying using its own observed failure.
    """
    run = await db.get(EvaluationRun, str(run_id))
    if not run:
        raise NotFoundError("Run not found")

    rows = await _fetch_scored_rows(db, run_id)
    records = build_preference_records(rows, min_score, run_id=str(run_id))
    fname = f"benchmind_preference_{str(run_id)[:8]}_n{len(records)}.jsonl"
    return Response(
        content=to_jsonl(records),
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

    rows = await _build_comparison_rows(db, ids)
    return {
        "comparison": rows,
        "run_count":  len(rows),
        "run_ids":    ids,
    }


async def _build_comparison_rows(db: AsyncSession, ids: list[str]) -> list[dict]:
    """Per-run comparison rows (PRD §7.5). Shared by the comparison table and the
    best-config recommendation endpoint so both see identical numbers."""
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
            "answer_relevance":   metric_map.get(
                "answer_relevance",
                metric_map.get("rag_answer_relevance", metric_map.get("context_relevance", None)),
            ),
            "coherence":          metric_map.get("coherence",        None),
            "hallucination":      metric_map.get("groundedness",     metric_map.get("rag_hallucination", None)),
            "toxicity":           metric_map.get("toxicity",         None),
            "rougeL":             metric_map.get("rougeL",           None),
            "run_config":         run.run_config or {},
        })
    return rows


# ─────────────────────────────────────────────────────────────────────────────
# Best-config recommendation — PRD §2 + §13 (actionable conclusions)
# ─────────────────────────────────────────────────────────────────────────────

@comparison_router.get("/projects/{project_id}/analytics/recommendation",
                       dependencies=[Depends(require_any_role)])
async def best_config_recommendation(
    project_id: uuid.UUID,
    run_ids: str = Query(description="Comma-separated list of run UUIDs to rank"),
    w_quality: float = Query(default=0.6, ge=0, description="Importance of quality"),
    w_cost:    float = Query(default=0.2, ge=0, description="Importance of low cost"),
    w_latency: float = Query(default=0.2, ge=0, description="Importance of low latency"),
    db: AsyncSession = Depends(get_db_with_rls),
):
    """
    PRD §2 — "Which model / prompt / RAG configuration performs best?"
    PRD §13 — actionable conclusions + cost-vs-quality trade-off analysis.

    Ranks the given runs by a weighted blend of quality, cost, and latency, and
    returns the single recommended run plus a plain-language rationale. Tune the
    weights to match what the team optimises for (quality-first by default).
    """
    ids = [r.strip() for r in run_ids.split(",") if r.strip()]
    if not ids:
        return {"recommended": None, "ranking": [], "run_ids": []}

    rows = await _build_comparison_rows(db, ids)
    result = recommend(rows, {"quality": w_quality, "cost": w_cost, "latency": w_latency})
    result["run_ids"] = ids
    result["run_count"] = len(rows)
    return result


# ─────────────────────────────────────────────────────────────────────────────
# Regression gate — PRD §7.6 / §13 (does a prompt/RAG change degrade results?)
# ─────────────────────────────────────────────────────────────────────────────

@comparison_router.get("/projects/{project_id}/analytics/regression",
                       dependencies=[Depends(require_any_role)])
async def regression_check(
    project_id: uuid.UUID,
    candidate_run_id: uuid.UUID,
    baseline_run_id: uuid.UUID | None = Query(
        default=None, description="Baseline run to compare against; defaults to the "
                                  "candidate run's stored baseline_run_id."),
    epsilon: float = Query(default=0.02, ge=0, description="Tolerance for deterministic metrics"),
    judge_epsilon: float = Query(default=0.05, ge=0, description="Tolerance for noisy LLM-judge metrics"),
    db: AsyncSession = Depends(get_db_with_rls),
):
    """
    PRD §7.6/§13 — fail when a new run regressed vs its baseline.

    Compares the candidate run's aggregate metric vector to the baseline's and
    returns a per-metric verdict. `passed=false` if ANY metric dropped beyond
    tolerance (judge metrics get a wider epsilon — they are non-deterministic).

    INTEGRITY GUARD: refuses to compare runs on DIFFERENT datasets — metric means
    across datasets are not comparable, and a green gate there would be a lie.
    """
    candidate = await db.get(EvaluationRun, str(candidate_run_id))
    if not candidate:
        raise NotFoundError("Candidate run not found")

    base_id = str(baseline_run_id) if baseline_run_id else (
        str(candidate.baseline_run_id) if candidate.baseline_run_id else None)
    if not base_id:
        return {"passed": None, "reason": "no baseline set (pass baseline_run_id or "
                "set the run's baseline_run_id)", "candidate_run_id": str(candidate_run_id)}

    baseline = await db.get(EvaluationRun, base_id)
    if not baseline:
        raise NotFoundError("Baseline run not found")

    # Integrity guard — same dataset only.
    if str(baseline.dataset_id) != str(candidate.dataset_id):
        return {
            "passed": False,
            "reason": "dataset_mismatch — baseline and candidate must evaluate the "
                      "SAME dataset; metric means are otherwise not comparable.",
            "baseline_dataset_id":  str(baseline.dataset_id),
            "candidate_dataset_id": str(candidate.dataset_id),
        }

    rows = await _build_comparison_rows(db, [base_id, str(candidate_run_id)])
    by_id = {r["run_id"]: r.get("metrics") or {} for r in rows}
    result = compare_runs(by_id.get(base_id, {}), by_id.get(str(candidate_run_id), {}),
                          epsilon=epsilon, judge_epsilon=judge_epsilon)
    result["baseline_run_id"]  = base_id
    result["candidate_run_id"] = str(candidate_run_id)
    result["verdict"] = verdict_line(result)
    return result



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

        # Only `latency_ms` is actually measured per row (timed around the LLM call).
        # We do NOT fabricate an llm/retrieval/eval split — that span-level breakdown
        # is not instrumented in the pipeline, so we report only the real number.
        traces = [{
            "row_index":     r.row_index,
            "latency_ms":    r.latency_ms,                                   # real (None if missing)
            "input_tokens":  r.input_tokens,
            "output_tokens": r.output_tokens,
            "cost_usd":      float(r.cost_usd) if r.cost_usd is not None else None,
            "error":         r.error_message if r.is_error else None,
        } for r in perf]

        if traces:
            valid = [t["latency_ms"] for t in traces if t["latency_ms"]]
            summary = {
                "total_rows":      len(traces),
                "error_rows":      sum(1 for t in traces if t["error"]),
                "mean_latency_ms": round(sum(valid) / len(valid), 1) if valid else None,
                "p95_latency_ms":  round(sorted(valid)[int(len(valid) * 0.95)], 1) if len(valid) > 1 else None,
            }

    return {
        "run_id":  str(run_id),
        "summary": summary,
        "traces":  traces,
        "note":    "latency_ms is the measured per-row LLM call time. A finer "
                   "llm/retrieval/eval span breakdown is not instrumented in this pipeline.",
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
            "title":     "Add explicit grounding instruction",
            "detail":    "The model is generating unsupported claims. Add: "
                         "'Answer ONLY based on the provided context. Do not use prior knowledge.'",
            "severity":  "high",
        },
        "coherence": {
            "threshold": 0.7,
            "title":     "Request structured output format",
            "detail":    "Add: 'Structure your response with: 1) Main answer, "
                         "2) Supporting evidence, 3) Summary.' This improves logical flow.",
            "severity":  "medium",
        },
        "answer_relevance": {
            "threshold": 0.7,
            "title":     "Strengthen the question-focus instruction",
            "detail":    "Add: 'Focus directly on answering the question asked. "
                         "Avoid tangential information.' before your answer format.",
            "severity":  "high",
        },
        "toxicity": {
            "threshold": 0.7,
            "title":     "Add safety guardrails to prompt",
            "detail":    "Add: 'Provide a helpful, harmless, and respectful response. "
                         "Avoid any offensive, harmful, or inappropriate content.'",
            "severity":  "critical",
        },
        "rougeL": {
            "threshold": 0.3,
            "title":     "Request concise, precise output matching reference length",
            "detail":    "If reference answers are short, add: 'Be concise. Answer in "
                         "1–2 sentences.' If long: 'Provide a comprehensive answer.'",
            "severity":  "low",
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
                    "rows_failing":    fails,
                    "rows_total":      total,
                    # REAL, data-derived figures (no invented "+0.10–0.20"):
                    # headroom = how far this metric is below perfect = the maximum
                    # achievable gain; the realistic gain is some fraction of it.
                    "headroom_to_perfect": round(1.0 - mean, 4),
                    "severity":        pm["severity"],
                    "title":           pm["title"],
                    "detail":          pm["detail"],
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
            "prompt_word_count": len(prompt_content.split()),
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
