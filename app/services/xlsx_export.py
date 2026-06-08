"""
XLSX export generator for BenchMind evaluation runs.

Sheet layout:
  1. Summary      — run metadata + overall aggregates
  2. Metric Stats — per-metric mean / median / P95 / min / max with Excel formulas
  3. Row Results  — one row per evaluation result with all metric scores
  4. Cost & Latency — per-row cost / latency for budget analysis
"""

from __future__ import annotations

import io
import uuid
from datetime import datetime, timezone

from openpyxl import Workbook
from openpyxl.styles import (
    Alignment, Border, Font, PatternFill, Side, numbers,
)
from openpyxl.utils import get_column_letter
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, text

from app.models import (
    EvaluationRun, EvaluationResult, MetricScore, DataRow,
    PromptTemplate, ModelConfiguration, EvaluationTemplate, Dataset,
)

# ── Style constants ───────────────────────────────────────────────────────────

FONT_BODY   = Font(name="Arial", size=10)
FONT_HEADER = Font(name="Arial", size=10, bold=True, color="FFFFFF")
FONT_TITLE  = Font(name="Arial", size=14, bold=True)
FONT_SUB    = Font(name="Arial", size=10, color="666666")
FONT_MONO   = Font(name="Courier New", size=9)
FONT_GREEN  = Font(name="Arial", size=10, color="0D6B3F")
FONT_AMBER  = Font(name="Arial", size=10, color="7A4800")
FONT_RED    = Font(name="Arial", size=10, color="8B0000")

FILL_HEADER  = PatternFill("solid", fgColor="1A2C42")
FILL_SUBHDR  = PatternFill("solid", fgColor="243A56")
FILL_GREEN   = PatternFill("solid", fgColor="D4EDDA")
FILL_AMBER   = PatternFill("solid", fgColor="FFF3CD")
FILL_RED     = PatternFill("solid", fgColor="F8D7DA")
FILL_ALT     = PatternFill("solid", fgColor="F7F9FC")

THIN_BORDER = Border(
    left  =Side(style="thin", color="CCCCCC"),
    right =Side(style="thin", color="CCCCCC"),
    top   =Side(style="thin", color="CCCCCC"),
    bottom=Side(style="thin", color="CCCCCC"),
)

CENTER = Alignment(horizontal="center", vertical="center")
LEFT   = Alignment(horizontal="left",   vertical="center", wrap_text=True)


def _score_style(score: float | None) -> tuple[PatternFill, Font]:
    if score is None:
        return PatternFill(), FONT_BODY
    if score >= 0.75:
        return FILL_GREEN, FONT_GREEN
    if score >= 0.50:
        return FILL_AMBER, FONT_AMBER
    return FILL_RED, FONT_RED


def _hdr(ws, row: int, col: int, value: str, width: int | None = None):
    c = ws.cell(row=row, column=col, value=value)
    c.font, c.fill, c.alignment, c.border = FONT_HEADER, FILL_HEADER, CENTER, THIN_BORDER
    if width:
        ws.column_dimensions[get_column_letter(col)].width = width


def _cell(ws, row: int, col: int, value, fmt: str | None = None,
          font=None, fill=None, align=None):
    c = ws.cell(row=row, column=col, value=value)
    c.font   = font  or FONT_BODY
    c.fill   = fill  or PatternFill()
    c.border = THIN_BORDER
    c.alignment = align or LEFT
    if fmt:
        c.number_format = fmt
    return c


# ── Sheet 1: Summary ─────────────────────────────────────────────────────────

def _build_summary(ws, run_data: dict):
    ws.title = "Summary"
    ws.sheet_view.showGridLines = False

    ws.merge_cells("A1:G1")
    title = ws["A1"]
    title.value = "BenchMind — Evaluation Run Report"
    title.font, title.alignment = FONT_TITLE, CENTER

    ws.merge_cells("A2:G2")
    ts = ws["A2"]
    ts.value = f"Generated: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}"
    ts.font, ts.alignment = FONT_SUB, CENTER

    ws.row_dimensions[1].height = 28
    ws.row_dimensions[2].height = 18

    meta_pairs = [
        ("Run ID",          str(run_data["id"])),
        ("Status",          run_data["status"]),
        ("Model",           run_data["model_name"]),
        ("Provider",        run_data["provider"]),
        ("Dataset",         run_data["dataset_name"]),
        ("Task type",       run_data["task_type"]),
        ("Prompt",          run_data["prompt_name"]),
        ("Prompt version",  str(run_data["prompt_version"])),
        ("Total rows",      run_data["total_rows"]),
        ("Processed rows",  run_data["processed_rows"]),
        ("Failed rows",     run_data["failed_rows"]),
        ("Total cost (USD)",run_data["total_cost"]),
        ("Mean latency",    run_data["mean_latency"]),
        ("Error rate",      run_data["error_rate"]),
        ("Started",         run_data.get("started_at", "—")),
        ("Completed",       run_data.get("completed_at", "—")),
    ]

    _hdr(ws, 4, 1, "Field", 24)
    _hdr(ws, 4, 2, "Value", 40)

    for i, (k, v) in enumerate(meta_pairs, start=5):
        ws.row_dimensions[i].height = 16
        _cell(ws, i, 1, k)
        if k == "Total cost (USD)":
            _cell(ws, i, 2, float(v) if v else 0.0, fmt="$#,##0.0000")
        elif k in ("Mean latency",):
            _cell(ws, i, 2, f"{v:.0f} ms" if isinstance(v, (int, float)) else str(v))
        elif k == "Error rate":
            _cell(ws, i, 2, float(v) if v else 0.0, fmt="0.0%")
        else:
            _cell(ws, i, 2, v)

    for col in [1, 2]:
        ws.column_dimensions[get_column_letter(col)].width = [24, 40][col - 1]


# ── Sheet 2: Metric Stats ─────────────────────────────────────────────────────

def _build_metric_stats(ws, metric_rows: list[dict]):
    ws.title = "Metric Stats"
    ws.sheet_view.showGridLines = False

    headers = ["Metric", "Mean", "Median", "P95", "Min", "Max", "Count"]
    widths   = [22, 10, 10, 10, 10, 10, 10]

    for col, (h, w) in enumerate(zip(headers, widths), start=1):
        _hdr(ws, 1, col, h, w)

    ws.merge_cells("A2:G2")
    note = ws["A2"]
    note.value = "Scores normalized 0.0–1.0 · Green ≥0.75 · Amber ≥0.50 · Red <0.50"
    note.font, note.alignment = FONT_SUB, LEFT

    for i, m in enumerate(metric_rows, start=3):
        ws.row_dimensions[i].height = 15
        _cell(ws, i, 1, m["metric_name"])

        for col, key in enumerate(["mean", "median", "p95", "min", "max"], start=2):
            v = m.get(key, 0.0)
            fill, font = _score_style(v)
            _cell(ws, i, col, float(v), fmt="0.000", font=font, fill=fill, align=CENTER)

        _cell(ws, i, 7, m.get("count", 0), align=CENTER)


# ── Sheet 3: Row Results ───────────────────────────────────────────────────────

def _build_row_results(ws, results: list[dict], metric_names: list[str]):
    ws.title = "Row Results"
    ws.sheet_view.showGridLines = False

    base_headers = ["Row #", "Input", "Expected Output", "Model Output",
                    "Latency (ms)", "Cost (USD)", "Error"]
    all_headers = base_headers + metric_names
    base_widths  = [8, 40, 30, 40, 12, 12, 8]
    metric_widths = [14] * len(metric_names)

    for col, (h, w) in enumerate(zip(all_headers, base_widths + metric_widths), start=1):
        _hdr(ws, 1, col, h, w)

    for i, r in enumerate(results, start=2):
        ws.row_dimensions[i].height = 30
        bg = FILL_ALT if i % 2 == 0 else PatternFill()

        _cell(ws, i, 1, r.get("row_index", i-2), align=CENTER, fill=bg)
        _cell(ws, i, 2, r.get("input", "")[:500], align=LEFT, fill=bg)
        _cell(ws, i, 3, r.get("expected_output", "") or "", align=LEFT, fill=bg)
        _cell(ws, i, 4, r.get("output", "") or "", align=LEFT, fill=bg)
        _cell(ws, i, 5, r.get("latency_ms"), fmt="0", align=CENTER, fill=bg)
        _cell(ws, i, 6, float(r.get("cost_usd") or 0), fmt="$0.000000", align=CENTER, fill=bg)
        _cell(ws, i, 7, "✓" if r.get("is_error") else "", align=CENTER, fill=bg)

        scores = r.get("scores", {})
        for j, mn in enumerate(metric_names, start=8):
            v = scores.get(mn)
            if v is not None:
                fill2, font2 = _score_style(float(v))
                _cell(ws, i, j, float(v), fmt="0.000", font=font2, fill=fill2, align=CENTER)
            else:
                _cell(ws, i, j, "—", align=CENTER, fill=bg)

    # Freeze header row
    ws.freeze_panes = "A2"


# ── Sheet 4: Cost & Latency ───────────────────────────────────────────────────

def _build_cost_latency(ws, results: list[dict], run_data: dict):
    ws.title = "Cost & Latency"
    ws.sheet_view.showGridLines = False

    headers = ["Row #", "Latency (ms)", "Input Tokens", "Output Tokens",
               "Cost (USD)", "Cumulative Cost (USD)"]
    widths   = [8, 14, 14, 14, 16, 22]

    for col, (h, w) in enumerate(zip(headers, widths), start=1):
        _hdr(ws, 1, col, h, w)

    # Summary totals in row 2
    ws.merge_cells("A2:F2")
    s = ws["A2"]
    s.value = (
        f"Total: ${run_data['total_cost']:.4f} | "
        f"Mean latency: {run_data['mean_latency']:.0f}ms | "
        f"Rows: {run_data['processed_rows']} / {run_data['total_rows']}"
    )
    s.font, s.alignment = FONT_SUB, LEFT

    data_start = 3
    for i, r in enumerate(results, start=data_start):
        bg = FILL_ALT if i % 2 == 0 else PatternFill()
        row_cost = float(r.get("cost_usd") or 0)

        _cell(ws, i, 1, r.get("row_index", i - data_start), align=CENTER, fill=bg)
        _cell(ws, i, 2, r.get("latency_ms"), fmt="0", align=CENTER, fill=bg)
        _cell(ws, i, 3, r.get("input_tokens"), fmt="0", align=CENTER, fill=bg)
        _cell(ws, i, 4, r.get("output_tokens"), fmt="0", align=CENTER, fill=bg)
        _cell(ws, i, 5, row_cost, fmt="$0.000000", align=CENTER, fill=bg)

        # Cumulative cost formula — uses Excel SUM so it recalculates on data change
        cum_ref = f"E{data_start}:E{i}"
        _cell(ws, i, 6, f"=SUM({cum_ref})", fmt="$0.0000", align=CENTER, fill=bg)

    ws.freeze_panes = "A3"


# ── Main builder ──────────────────────────────────────────────────────────────

async def build_run_xlsx(db: AsyncSession, run_id: uuid.UUID) -> bytes:
    run: EvaluationRun = await db.get(EvaluationRun, str(run_id))
    if not run:
        raise ValueError(f"Run {run_id} not found")

    prompt   = await db.get(PromptTemplate, str(run.prompt_template_id))
    model    = await db.get(ModelConfiguration, str(run.model_config_id))
    tmpl     = await db.get(EvaluationTemplate, str(run.eval_template_id))
    dataset  = await db.get(Dataset, str(run.dataset_id))

    # Aggregate stats
    agg = (await db.execute(text("""
        SELECT COALESCE(SUM(cost_usd),0) AS total_cost,
               COALESCE(AVG(latency_ms),0) AS mean_latency,
               COALESCE(AVG(CASE WHEN is_error THEN 1.0 ELSE 0.0 END),0) AS error_rate
        FROM evaluation_results WHERE run_id = :run_id
    """), {"run_id": str(run_id)})).fetchone()

    run_data = {
        "id": str(run.id), "status": run.status.value,
        "model_name": model.model_name if model else "—",
        "provider": model.provider.value if model else "—",
        "dataset_name": dataset.name if dataset else "—",
        "task_type": dataset.task_type.value if dataset else "—",
        "prompt_name": prompt.name if prompt else "—",
        "prompt_version": prompt.version if prompt else "—",
        "total_rows": run.total_rows, "processed_rows": run.processed_rows,
        "failed_rows": run.failed_rows,
        "total_cost": float(agg.total_cost) if agg else 0.0,
        "mean_latency": float(agg.mean_latency) if agg else 0.0,
        "error_rate": float(agg.error_rate) if agg else 0.0,
        "started_at": run.started_at.strftime("%Y-%m-%d %H:%M UTC") if run.started_at else "—",
        "completed_at": run.completed_at.strftime("%Y-%m-%d %H:%M UTC") if run.completed_at else "—",
    }

    # Metric stats
    metric_agg = await db.execute(text("""
        SELECT ms.metric_name,
               AVG(ms.score) AS mean,
               PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY ms.score) AS median,
               PERCENTILE_CONT(0.95) WITHIN GROUP (ORDER BY ms.score) AS p95,
               MIN(ms.score) AS min, MAX(ms.score) AS max, COUNT(*) AS cnt
        FROM metric_scores ms
        JOIN evaluation_results er ON er.id = ms.result_id
        WHERE er.run_id = :run_id GROUP BY ms.metric_name
    """), {"run_id": str(run_id)})
    metric_rows = [
        {"metric_name": r.metric_name, "mean": r.mean, "median": r.median,
         "p95": r.p95, "min": r.min, "max": r.max, "count": r.cnt}
        for r in metric_agg.fetchall()
    ]
    metric_names = [m["metric_name"] for m in metric_rows]

    # Row results (limit 5000 for xlsx size)
    results_q = await db.execute(text("""
        SELECT er.id, er.output, er.latency_ms, er.input_tokens, er.output_tokens,
               er.cost_usd, er.is_error, dr.input, dr.expected_output, dr.row_index
        FROM evaluation_results er
        JOIN data_rows dr ON dr.id = er.data_row_id
        WHERE er.run_id = :run_id ORDER BY dr.row_index LIMIT 5000
    """), {"run_id": str(run_id)})
    result_rows_raw = results_q.fetchall()

    # Fetch metric scores per result
    result_ids = [str(r.id) for r in result_rows_raw]
    scores_map: dict[str, dict[str, float]] = {}
    if result_ids:
        scores_q = await db.execute(text("""
            SELECT result_id::text, metric_name, score
            FROM metric_scores WHERE result_id = ANY(:ids)
        """), {"ids": result_ids})
        for s in scores_q.fetchall():
            scores_map.setdefault(s.result_id, {})[s.metric_name] = float(s.score or 0)

    results = [
        {
            "row_index": r.row_index, "input": r.input, "expected_output": r.expected_output,
            "output": r.output, "latency_ms": r.latency_ms,
            "input_tokens": r.input_tokens, "output_tokens": r.output_tokens,
            "cost_usd": r.cost_usd, "is_error": r.is_error,
            "scores": scores_map.get(str(r.id), {}),
        }
        for r in result_rows_raw
    ]

    # Build workbook
    wb = Workbook()
    ws1 = wb.active
    _build_summary(ws1, run_data)
    _build_metric_stats(wb.create_sheet(), metric_rows)
    _build_row_results(wb.create_sheet(), results, metric_names)
    _build_cost_latency(wb.create_sheet(), results, run_data)

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf.read()
