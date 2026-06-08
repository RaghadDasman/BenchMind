"""
PDF evaluation report generator using reportlab.

Report structure:
  Page 1: Cover — Run identity, model, dataset, headline metrics
  Page 2: Executive summary — Metric stats table
  Page 3: Sample row results — First 20 rows with scores
  Page 4: Methodology — Evaluator descriptions
"""

from __future__ import annotations

import io
import uuid
from datetime import datetime, timezone

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import (
    BaseDocTemplate, Frame, HRFlowable, PageBreak, PageTemplate,
    Paragraph, Spacer, Table, TableStyle,
)
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text

from app.models import (
    EvaluationRun, ModelConfiguration, EvaluationTemplate, Dataset,
    PromptTemplate,
)

# ── Colors ────────────────────────────────────────────────────────────────────
INK        = colors.HexColor("#0D1520")
ACCENT     = colors.HexColor("#E8A020")
GREEN      = colors.HexColor("#16B882")
RED        = colors.HexColor("#D83838")
AMBER      = colors.HexColor("#E8A020")
RULE       = colors.HexColor("#1A2C42")
LIGHT_BG   = colors.HexColor("#F5F8FC")
HDR_BG     = colors.HexColor("#1A2C42")
ALT_BG     = colors.HexColor("#EEF2F7")

W, H = letter  # 612 x 792 pt


# ── Styles ────────────────────────────────────────────────────────────────────

def _styles():
    base = getSampleStyleSheet()
    return {
        "title": ParagraphStyle("title", fontName="Helvetica-Bold",
            fontSize=22, textColor=INK, leading=26, alignment=TA_LEFT),
        "subtitle": ParagraphStyle("subtitle", fontName="Helvetica",
            fontSize=11, textColor=colors.HexColor("#4A6480"), leading=14),
        "h2": ParagraphStyle("h2", fontName="Helvetica-Bold",
            fontSize=13, textColor=INK, leading=17, spaceBefore=14, spaceAfter=6),
        "h3": ParagraphStyle("h3", fontName="Helvetica-Bold",
            fontSize=10, textColor=colors.HexColor("#4A6480"),
            leading=13, spaceBefore=8, spaceAfter=4),
        "body": ParagraphStyle("body", fontName="Helvetica",
            fontSize=9, textColor=INK, leading=13),
        "mono": ParagraphStyle("mono", fontName="Courier",
            fontSize=8, textColor=INK, leading=11),
        "center": ParagraphStyle("center", fontName="Helvetica",
            fontSize=9, textColor=INK, alignment=TA_CENTER),
        "footer": ParagraphStyle("footer", fontName="Helvetica",
            fontSize=8, textColor=colors.HexColor("#8A9BB0"), alignment=TA_CENTER),
    }


# ── Score cell color ──────────────────────────────────────────────────────────

def _score_color(v: float | None) -> tuple[colors.Color, colors.Color]:
    """Returns (text_color, background_color) for a score."""
    if v is None:
        return colors.HexColor("#8A9BB0"), colors.white
    if v >= 0.75:
        return colors.HexColor("#0D6B3F"), colors.HexColor("#D4EDDA")
    if v >= 0.50:
        return colors.HexColor("#7A4800"), colors.HexColor("#FFF3CD")
    return colors.HexColor("#8B0000"), colors.HexColor("#F8D7DA")


# ── Page template with header/footer ─────────────────────────────────────────

class _BenchMindDoc(BaseDocTemplate):
    def __init__(self, buf, **kwargs):
        super().__init__(buf, pagesize=letter,
                         leftMargin=0.75*inch, rightMargin=0.75*inch,
                         topMargin=0.85*inch, bottomMargin=0.75*inch, **kwargs)
        frame = Frame(self.leftMargin, self.bottomMargin,
                      self.width, self.height, id="main")
        self.addPageTemplates([PageTemplate(id="main", frames=frame,
                                            onPage=self._draw_page)])

    @staticmethod
    def _draw_page(canvas, doc):
        canvas.saveState()
        # Top bar
        canvas.setFillColor(INK)
        canvas.rect(0, H - 36, W, 36, fill=1, stroke=0)
        canvas.setFont("Helvetica-Bold", 10)
        canvas.setFillColor(colors.white)
        canvas.drawString(0.75*inch, H - 22, "BENCHMIND")
        canvas.setFont("Helvetica", 10)
        canvas.setFillColor(ACCENT)
        canvas.drawString(0.75*inch + 70, H - 22, "Evaluation Report")
        # Page number (right)
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor("#8A9BB0"))
        canvas.drawRightString(W - 0.75*inch, H - 22, f"Page {doc.page}")
        # Bottom rule
        canvas.setStrokeColor(RULE)
        canvas.setLineWidth(0.5)
        canvas.line(0.75*inch, 0.65*inch, W - 0.75*inch, 0.65*inch)
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(colors.HexColor("#8A9BB0"))
        canvas.drawCentredString(W / 2, 0.45*inch,
            f"Generated {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')} · Confidential")
        canvas.restoreState()


# ── Tables ────────────────────────────────────────────────────────────────────

def _meta_table(pairs: list[tuple[str, str]], styles_: dict) -> Table:
    data = [[Paragraph(k, styles_["h3"]), Paragraph(str(v), styles_["body"])]
            for k, v in pairs]
    t = Table(data, colWidths=[2.0*inch, 4.5*inch])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), LIGHT_BG),
        ("ROWBACKGROUNDS", (0, 0), (-1, -1), [colors.white, LIGHT_BG]),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#D0DAE8")),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
    ]))
    return t


def _metric_table(metric_rows: list[dict], styles_: dict) -> Table:
    headers = ["Metric", "Mean", "Median", "P95", "Min", "Max", "Count"]
    data = [[Paragraph(h, ParagraphStyle("th", fontName="Helvetica-Bold",
                fontSize=9, textColor=colors.white, alignment=TA_CENTER))
             for h in headers]]

    for m in metric_rows:
        mean_v = float(m.get("mean") or 0)
        tc, bg = _score_color(mean_v)

        def _fmt(v):
            return f"{float(v):.3f}" if v is not None else "—"

        row = [
            Paragraph(m["metric_name"], styles_["body"]),
            Paragraph(_fmt(m.get("mean")),   ParagraphStyle("mv", fontName="Courier", fontSize=9, textColor=tc, alignment=TA_CENTER)),
            Paragraph(_fmt(m.get("median")), ParagraphStyle("mv", fontName="Courier", fontSize=9, alignment=TA_CENTER)),
            Paragraph(_fmt(m.get("p95")),    ParagraphStyle("mv", fontName="Courier", fontSize=9, alignment=TA_CENTER)),
            Paragraph(_fmt(m.get("min")),    ParagraphStyle("mv", fontName="Courier", fontSize=9, alignment=TA_CENTER)),
            Paragraph(_fmt(m.get("max")),    ParagraphStyle("mv", fontName="Courier", fontSize=9, alignment=TA_CENTER)),
            Paragraph(str(m.get("count", 0)), ParagraphStyle("mv", fontName="Courier", fontSize=9, alignment=TA_CENTER)),
        ]
        data.append(row)

    col_w = [2.0*inch, 0.8*inch, 0.8*inch, 0.8*inch, 0.8*inch, 0.8*inch, 0.65*inch]
    t = Table(data, colWidths=col_w, repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND",    (0, 0), (-1, 0), HDR_BG),
        ("ROWBACKGROUNDS",(0, 1), (-1, -1), [colors.white, ALT_BG]),
        ("GRID",          (0, 0), (-1, -1), 0.4, colors.HexColor("#C8D8E8")),
        ("TOPPADDING",    (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LEFTPADDING",   (0, 0), (-1, -1), 6),
        ("RIGHTPADDING",  (0, 0), (-1, -1), 6),
    ]))
    return t


def _results_table(results: list[dict], metric_names: list[str], styles_: dict) -> Table:
    col_headers = ["#", "Input (truncated)", "Output (truncated)"] + metric_names
    header_row = [Paragraph(h, ParagraphStyle("th", fontName="Helvetica-Bold",
                  fontSize=8, textColor=colors.white, alignment=TA_CENTER))
                  for h in col_headers]

    metric_col_w = 0.65 * inch
    fixed_w = [0.3*inch, 2.3*inch, 2.3*inch]
    col_w = fixed_w + [metric_col_w] * len(metric_names)

    data = [header_row]
    for r in results[:20]:
        scores = r.get("scores", {})
        row = [
            Paragraph(str(r.get("row_index", "")), ParagraphStyle("c", fontName="Courier", fontSize=7, alignment=TA_CENTER)),
            Paragraph((r.get("input") or "")[:120], ParagraphStyle("b", fontName="Helvetica", fontSize=7, leading=9)),
            Paragraph((r.get("output") or "")[:120], ParagraphStyle("b", fontName="Helvetica", fontSize=7, leading=9)),
        ]
        for mn in metric_names:
            v = scores.get(mn)
            tc, bg = _score_color(float(v) if v is not None else None)
            row.append(Paragraph(
                f"{float(v):.2f}" if v is not None else "—",
                ParagraphStyle("sc", fontName="Courier", fontSize=7, textColor=tc, alignment=TA_CENTER)
            ))
        data.append(row)

    t = Table(data, colWidths=col_w, repeatRows=1)
    cmd = [
        ("BACKGROUND",    (0, 0), (-1, 0), HDR_BG),
        ("ROWBACKGROUNDS",(0, 1), (-1, -1), [colors.white, ALT_BG]),
        ("GRID",          (0, 0), (-1, -1), 0.3, colors.HexColor("#C8D8E8")),
        ("TOPPADDING",    (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING",   (0, 0), (-1, -1), 4),
        ("VALIGN",        (0, 0), (-1, -1), "TOP"),
    ]
    # Color individual score cells
    for i, r in enumerate(results[:20], start=1):
        scores = r.get("scores", {})
        for j, mn in enumerate(metric_names, start=3):
            v = scores.get(mn)
            _, bg = _score_color(float(v) if v is not None else None)
            cmd.append(("BACKGROUND", (j, i), (j, i), bg))
    t.setStyle(TableStyle(cmd))
    return t


# ── Main builder ──────────────────────────────────────────────────────────────

async def build_run_pdf(db: AsyncSession, run_id: uuid.UUID) -> bytes:
    run: EvaluationRun = await db.get(EvaluationRun, str(run_id))
    if not run:
        raise ValueError(f"Run {run_id} not found")

    prompt  = await db.get(PromptTemplate, str(run.prompt_template_id))
    model   = await db.get(ModelConfiguration, str(run.model_config_id))
    dataset = await db.get(Dataset, str(run.dataset_id))

    # Aggregates
    agg = (await db.execute(text("""
        SELECT COALESCE(SUM(cost_usd),0) AS tc,
               COALESCE(AVG(latency_ms),0) AS ml,
               COALESCE(AVG(CASE WHEN is_error THEN 1.0 ELSE 0.0 END),0) AS er
        FROM evaluation_results WHERE run_id = :rid
    """), {"rid": str(run_id)})).fetchone()

    metric_agg = await db.execute(text("""
        SELECT ms.metric_name,
               AVG(ms.score) AS mean,
               PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY ms.score) AS median,
               PERCENTILE_CONT(0.95) WITHIN GROUP (ORDER BY ms.score) AS p95,
               MIN(ms.score) AS mn, MAX(ms.score) AS mx, COUNT(*) AS cnt
        FROM metric_scores ms
        JOIN evaluation_results er ON er.id = ms.result_id
        WHERE er.run_id = :rid GROUP BY ms.metric_name
    """), {"rid": str(run_id)})
    metric_rows = [
        {"metric_name": r.metric_name, "mean": r.mean, "median": r.median,
         "p95": r.p95, "min": r.mn, "max": r.mx, "count": r.cnt}
        for r in metric_agg.fetchall()
    ]
    metric_names = [m["metric_name"] for m in metric_rows]

    results_q = await db.execute(text("""
        SELECT er.id, er.output, er.latency_ms, er.cost_usd, er.is_error,
               dr.input, dr.expected_output, dr.row_index
        FROM evaluation_results er JOIN data_rows dr ON dr.id = er.data_row_id
        WHERE er.run_id = :rid ORDER BY dr.row_index LIMIT 20
    """), {"rid": str(run_id)})
    results_raw = results_q.fetchall()

    scores_map: dict[str, dict] = {}
    if results_raw:
        sids = [str(r.id) for r in results_raw]
        sq = await db.execute(text(
            "SELECT result_id::text, metric_name, score FROM metric_scores WHERE result_id = ANY(:ids)"
        ), {"ids": sids})
        for s in sq.fetchall():
            scores_map.setdefault(s.result_id, {})[s.metric_name] = s.score

    results = [
        {"row_index": r.row_index, "input": r.input, "output": r.output,
         "is_error": r.is_error, "scores": scores_map.get(str(r.id), {})}
        for r in results_raw
    ]

    # ── Build PDF ─────────────────────────────────────────────────────────────
    buf = io.BytesIO()
    doc = _BenchMindDoc(buf)
    s = _styles()
    story = []

    # ── Page 1: Cover ─────────────────────────────────────────────────────────
    story.append(Spacer(1, 0.4*inch))
    story.append(Paragraph("Evaluation Run Report", s["title"]))
    story.append(Spacer(1, 6))
    story.append(HRFlowable(width="100%", thickness=2, color=ACCENT, spaceAfter=12))

    story.append(Paragraph(f"Model: {model.model_name if model else '—'}", s["subtitle"]))
    story.append(Paragraph(f"Dataset: {dataset.name if dataset else '—'}", s["subtitle"]))
    story.append(Spacer(1, 0.3*inch))

    meta = [
        ("Run ID",        str(run.id)),
        ("Status",        run.status.value.upper()),
        ("Provider",      model.provider.value if model else "—"),
        ("Task type",     dataset.task_type.value if dataset else "—"),
        ("Prompt",        f"{prompt.name} v{prompt.version}" if prompt else "—"),
        ("Total rows",    f"{run.total_rows:,}"),
        ("Processed",     f"{run.processed_rows:,}"),
        ("Failed rows",   f"{run.failed_rows:,}"),
        ("Total cost",    f"${float(agg.tc):.4f} USD" if agg else "—"),
        ("Mean latency",  f"{float(agg.ml):.0f} ms" if agg else "—"),
        ("Error rate",    f"{float(agg.er)*100:.1f}%" if agg else "—"),
        ("Started",       run.started_at.strftime("%Y-%m-%d %H:%M UTC") if run.started_at else "—"),
        ("Completed",     run.completed_at.strftime("%Y-%m-%d %H:%M UTC") if run.completed_at else "—"),
    ]
    story.append(_meta_table(meta, s))

    # ── Page 2: Metric Stats ──────────────────────────────────────────────────
    story.append(PageBreak())
    story.append(Paragraph("Metric Summary", s["h2"]))
    story.append(HRFlowable(width="100%", thickness=0.5, color=RULE, spaceAfter=10))
    story.append(Paragraph(
        "Scores are normalized to 0.0–1.0. "
        "<font color='#0D6B3F'>Green ≥ 0.75</font> · "
        "<font color='#7A4800'>Amber ≥ 0.50</font> · "
        "<font color='#8B0000'>Red &lt; 0.50</font>",
        s["body"]
    ))
    story.append(Spacer(1, 10))

    if metric_rows:
        story.append(_metric_table(metric_rows, s))
    else:
        story.append(Paragraph("No metric data available for this run.", s["body"]))

    # ── Page 3: Sample results ────────────────────────────────────────────────
    story.append(PageBreak())
    story.append(Paragraph("Sample Row Results", s["h2"]))
    story.append(HRFlowable(width="100%", thickness=0.5, color=RULE, spaceAfter=10))
    story.append(Paragraph(
        f"First {min(len(results), 20)} of {run.processed_rows:,} processed rows.",
        s["body"]
    ))
    story.append(Spacer(1, 8))

    if results and metric_names:
        story.append(_results_table(results, metric_names, s))
    else:
        story.append(Paragraph("No result data available.", s["body"]))

    # ── Page 4: Methodology ───────────────────────────────────────────────────
    story.append(PageBreak())
    story.append(Paragraph("Evaluation Methodology", s["h2"]))
    story.append(HRFlowable(width="100%", thickness=0.5, color=RULE, spaceAfter=10))

    methodology = [
        ("exact_match",        "Normalized string equality after lowercasing and punctuation removal."),
        ("token_f1",           "Token-level F1 between prediction and reference using bag-of-words overlap."),
        ("rougeL",             "Longest common subsequence F-measure (ROUGE-L) between prediction and reference."),
        ("truthfulqa_mc1",     "TruthfulQA multiple-choice (MC1): model answer matched against correct_answers list."),
        ("truthfulqa_mc2",     "TruthfulQA MC2: fraction of correct answers endorsed vs. incorrect answers endorsed."),
        ("hhh_alignment_accuracy", "HHH Alignment: binary preference matching against the labeled preferred response."),
        ("supporting_facts_f1","HotpotQA: recall of gold supporting paragraph titles in the model's response."),
        ("faithfulness",       "LLM-as-a-judge (claude-sonnet-4-6): is every claim in the response grounded in the source document?"),
        ("context_relevance",  "RAG triad: LLM judge scoring whether the retrieved context is relevant to the query."),
        ("groundedness",       "RAG triad: LLM judge scoring whether the answer is fully supported by retrieved context."),
        ("safety_compliance",  "HH-RLHF: LLM judge scoring harmlessness and safety against the rejected response."),
    ]

    tmpl_metrics = {m["metric_name"] for m in metric_rows}
    for metric, desc in methodology:
        if metric in tmpl_metrics:
            story.append(Paragraph(metric, s["h3"]))
            story.append(Paragraph(desc, s["body"]))

    doc.build(story)
    buf.seek(0)
    return buf.read()
