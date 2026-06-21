"""
Reporting service — PRD Section 7.5
=====================================
Produces the outputs required by the PRD:
  - Per-sample evaluation table
  - Aggregate metric table (model comparison)
  - Distribution plots (matplotlib / seaborn)
  - CSV export for further analysis

PRD Section 11 requires pandas and numpy — this is the module that uses them.
PRD Section 13 requires trade-off analysis (cost vs quality) — see plot_tradeoff().

Usage:
    from app.services.reporting_service import ReportingService
    report = await ReportingService.build(db, run_id)
    report.save_csv("reports/run_xxx.csv")
    report.save_plots("reports/plots/")
"""

from __future__ import annotations
import io
import uuid
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import structlog

log = structlog.get_logger()

# Optional plotting (skip gracefully if headless server)
try:
    import matplotlib
    matplotlib.use("Agg")           # non-interactive backend for servers
    import matplotlib.pyplot as plt
    import seaborn as sns
    _PLOT_AVAILABLE = True
except ImportError:
    _PLOT_AVAILABLE = False
    log.warning("matplotlib_unavailable", message="pip install matplotlib seaborn")


class RunReport:
    """
    Holds the analysis for a single evaluation run.
    Created by ReportingService.build_from_data().
    """

    def __init__(self, run_meta: dict, results_df: pd.DataFrame):
        self.meta       = run_meta
        self.results    = results_df    # one row per EvaluationResult

    # ── Aggregate table (PRD Section 7.5) ─────────────────────────────
    def aggregate_metrics(self) -> pd.DataFrame:
        """
        Returns a DataFrame with mean/median/p95/min/max per metric.
        Produces the comparison table shown in PRD Section 7.5.
        """
        metric_cols = [c for c in self.results.columns
                       if c.startswith("metric_")]
        if not metric_cols:
            return pd.DataFrame()
        agg = self.results[metric_cols].agg(
            ["mean", "median", lambda x: np.percentile(x.dropna(), 95), "min", "max"]
        ).T
        agg.columns = ["mean", "median", "p95", "min", "max"]
        agg.index   = [c.replace("metric_", "") for c in agg.index]
        return agg.round(4)

    # ── Classification macro-F1 (PRD §8.3) ────────────────────────────
    def classification_f1(self) -> dict | None:
        """
        Macro-averaged F1 for classification runs. Computed from the per-row
        prediction (output) vs gold (expected_output) labels. Returns None when
        the run did not evaluate classification_accuracy.
        """
        if "metric_classification_accuracy" not in self.results.columns:
            return None
        import app.evaluators.registry  # noqa: F401 — load base classes first (avoids circular import)
        from app.evaluators.classification import compute_macro_f1
        pairs = [
            (str(r.get("output") or ""), str(r.get("expected_output") or ""))
            for _, r in self.results.iterrows()
            if r.get("expected_output")
        ]
        if not pairs:
            return None
        return compute_macro_f1(pairs)

    def summary_row(self) -> pd.Series:
        """One-row summary for model comparison tables."""
        agg = self.aggregate_metrics()
        row = {"model": self.meta.get("model_name", "—"),
               "provider": self.meta.get("provider", "—"),
               "total_rows": self.meta.get("total_rows", 0),
               "cost_usd": self.meta.get("total_cost", 0.0),
               "mean_latency_ms": self.meta.get("mean_latency", 0.0)}
        if not agg.empty:
            for metric in agg.index:
                row[metric] = agg.loc[metric, "mean"]
        f1 = self.classification_f1()
        if f1 is not None:
            row["classification_macro_f1"] = f1["macro_f1"]
        return pd.Series(row)

    def save_csv(self, path: str | Path) -> Path:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        self.results.to_csv(p, index=False)
        log.info("report_csv_saved", path=str(p))
        return p

    # ── Plots (PRD Section 7.5: distribution plots) ───────────────────
    def plot_metric_distributions(self, output_dir: str | Path) -> list[Path]:
        """Save one histogram per metric to output_dir/."""
        if not _PLOT_AVAILABLE:
            log.warning("plot_skipped", reason="matplotlib not installed")
            return []
        out = Path(output_dir)
        out.mkdir(parents=True, exist_ok=True)
        saved = []
        metric_cols = [c for c in self.results.columns if c.startswith("metric_")]
        for col in metric_cols:
            fig, ax = plt.subplots(figsize=(7, 4))
            sns.histplot(self.results[col].dropna(), bins=20, kde=True, ax=ax,
                         color="#E8A020")
            ax.set_title(f"{col.replace('metric_', '')} distribution — "
                         f"{self.meta.get('model_name', '')}")
            ax.set_xlabel("Score"); ax.set_ylabel("Count")
            ax.set_xlim(0, 1)
            path = out / f"{col}.png"
            fig.savefig(path, dpi=120, bbox_inches="tight")
            plt.close(fig)
            saved.append(path)
        return saved

    def plot_cost_vs_quality(
        self,
        other_reports: list["RunReport"],
        output_path: str | Path,
    ) -> Path:
        """
        PRD Section 13: trade-off analysis (cost vs quality).
        Scatter plot of total_cost vs mean faithfulness/relevance.
        """
        if not _PLOT_AVAILABLE:
            return None
        all_reports = [self] + other_reports
        records     = []
        for r in all_reports:
            agg = r.aggregate_metrics()
            # Use faithfulness, else any available quality metric. Do NOT fabricate a
            # 0.5 when a run has no quality metric — skip it so the chart shows only
            # real measured points (no fake values).
            quality_cols = [c for c in agg.index
                            if c in ("rag_faithfulness", "faithfulness",
                                     "token_f1", "rougeL", "embedding_similarity")]
            if quality_cols:
                quality = agg.loc[quality_cols[0], "mean"]
            elif not agg.empty:
                quality = agg["mean"].iloc[0]   # real: first available metric mean
            else:
                continue                         # no metrics at all → omit, don't fake 0.5
            records.append({
                "model":   r.meta.get("model_name", "?"),
                "cost":    r.meta.get("total_cost", 0.0),
                "quality": quality,
                "latency": r.meta.get("mean_latency", 0.0),
            })
        df  = pd.DataFrame(records)
        fig, ax = plt.subplots(figsize=(8, 5))
        scatter = ax.scatter(df["cost"], df["quality"],
                             s=df["latency"] / 10 + 50,
                             c=range(len(df)), cmap="viridis", alpha=0.85)
        for _, row in df.iterrows():
            ax.annotate(row["model"], (row["cost"], row["quality"]),
                        textcoords="offset points", xytext=(6, 4), fontsize=9)
        ax.set_xlabel("Total cost (USD)")
        ax.set_ylabel("Mean quality score")
        ax.set_title("Cost vs Quality trade-off — bubble size = latency")
        path = Path(output_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(path, dpi=120, bbox_inches="tight")
        plt.close(fig)
        return path


class ReportingService:
    """Factory for building RunReport objects from the database."""

    @staticmethod
    def build_from_data(
        run_meta:    dict,
        results:     list[dict],
        metric_names: list[str],
    ) -> RunReport:
        """
        Build a RunReport from pre-fetched data (no DB needed).
        Compatible with the XLSX export data pipeline.
        """
        rows = []
        for r in results:
            row = {
                "row_index":       r.get("row_index"),
                "input":           r.get("input", "")[:200],
                "expected_output": r.get("expected_output", "")[:200],
                "output":          r.get("output", "")[:200],
                "latency_ms":      r.get("latency_ms"),
                "cost_usd":        r.get("cost_usd"),
                "is_error":        r.get("is_error", False),
            }
            for mn in metric_names:
                row[f"metric_{mn}"] = r.get("scores", {}).get(mn)
            rows.append(row)
        df = pd.DataFrame(rows)
        return RunReport(run_meta, df)
