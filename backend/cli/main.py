"""
BenchMind CLI — PRD Section 12: API or CLI interface
=====================================================
Provides command-line access to all platform operations.

Install dependencies:
  pip install typer rich httpx

Usage examples:
  python -m cli.main login user@example.com
  python -m cli.main dataset list <project-id>
  python -m cli.main dataset import <project-id> <dataset-id> --file data/uploads/xsum_summarization_100.json
  python -m cli.main run create <project-id> -d <dataset-id> -m <model-id> -p <prompt-id> -t <template-id>
  python -m cli.main run status <project-id> <run-id>
  python -m cli.main results show <project-id> <run-id>
  python -m cli.main results export <project-id> <run-id> --format xlsx
  python -m cli.main compare <project-id> "run-id-1,run-id-2"
  python -m cli.main experiment list <project-id>

Environment variables (alternative to login):
  BENCHMIND_URL   = http://localhost:8000   (default)
  BENCHMIND_TOKEN = <your-jwt-token>
"""

from __future__ import annotations
import os
import json
from pathlib import Path

try:
    import typer
    import httpx
    from rich.console import Console
    from rich.table import Table
    from rich.panel import Panel
    from rich import print as rprint
except ImportError:
    print("Missing CLI dependencies. Run: pip install typer rich httpx")
    exit(1)

app     = typer.Typer(name="benchmind", help="BenchMind LLM Evaluation Platform", add_completion=False)
console = Console()

CONFIG_PATH = Path.home() / ".benchmind" / "config.json"
PREFIX      = "/api/v1"


# ─────────────────────────────────────────────────────────────────────────────
# Config helpers
# ─────────────────────────────────────────────────────────────────────────────

def _get_config() -> dict:
    if CONFIG_PATH.exists():
        try:
            return json.loads(CONFIG_PATH.read_text())
        except Exception:
            pass
    return {
        "base_url": os.getenv("BENCHMIND_URL", "http://localhost:8000"),
        "token":    os.getenv("BENCHMIND_TOKEN", ""),
    }


def _client(cfg: dict) -> httpx.Client:
    return httpx.Client(
        base_url=cfg["base_url"],
        headers={"Authorization": f"Bearer {cfg['token']}"},
        timeout=60.0,
    )


def _check(resp: httpx.Response) -> dict | list:
    if resp.status_code >= 400:
        try:
            detail = resp.json().get("detail", resp.text)
        except Exception:
            detail = resp.text
        console.print(f"[red]Error {resp.status_code}:[/red] {detail}")
        raise typer.Exit(1)
    return resp.json()


# ─────────────────────────────────────────────────────────────────────────────
# Auth
# ─────────────────────────────────────────────────────────────────────────────

@app.command()
def login(
    email:    str = typer.Argument(..., help="Your BenchMind email"),
    password: str = typer.Option(..., prompt=True, hide_input=True),
    url:      str = typer.Option("http://localhost:8000", help="API base URL"),
):
    """Log in and save credentials to ~/.benchmind/config.json."""
    r = httpx.post(f"{url}{PREFIX}/auth/login",
                   json={"email": email, "password": password}, timeout=15)
    data = _check(r)
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(json.dumps({"base_url": url, "token": data["access_token"]}, indent=2))
    console.print(f"[green]✓ Logged in as {email}[/green]")
    console.print(f"  Config saved to {CONFIG_PATH}")


# ─────────────────────────────────────────────────────────────────────────────
# Dataset subcommands
# ─────────────────────────────────────────────────────────────────────────────

dataset_app = typer.Typer(help="Dataset management commands")
app.add_typer(dataset_app, name="dataset")


@dataset_app.command("list")
def dataset_list(project_id: str = typer.Argument(..., help="Project UUID")):
    """List all datasets in a project."""
    cfg = _get_config()
    with _client(cfg) as c:
        data = _check(c.get(f"{PREFIX}/projects/{project_id}/datasets/"))
    items = data if isinstance(data, list) else data.get("items", [])
    t = Table(title=f"Datasets — project {project_id[:8]}")
    for col in ("name", "task_type", "row_count", "id"):
        t.add_column(col, no_wrap=(col == "id"))
    for d in items:
        t.add_row(d.get("name","—"), d.get("task_type","—"),
                  str(d.get("row_count","—")), d.get("id","—"))
    console.print(t)


@dataset_app.command("import")
def dataset_import(
    project_id:  str  = typer.Argument(..., help="Project UUID"),
    dataset_id:  str  = typer.Argument(..., help="Dataset UUID"),
    file:        Path = typer.Option(..., "--file", "-f", exists=True, help="JSON file to import"),
):
    """Import rows from a JSON file into an existing dataset."""
    cfg = _get_config()
    with _client(cfg) as c:
        with open(file, "rb") as fh:
            data = _check(c.post(
                f"{PREFIX}/projects/{project_id}/datasets/{dataset_id}/import/json",
                files={"file": (file.name, fh, "application/json")},
            ))
    console.print(f"[green]✓ Imported {data.get('rows_imported','?')} rows[/green]")
    if data.get("rows_skipped"):
        console.print(f"  [yellow]Skipped: {data['rows_skipped']} rows (validation errors)[/yellow]")


# ─────────────────────────────────────────────────────────────────────────────
# Run subcommands
# ─────────────────────────────────────────────────────────────────────────────

run_app = typer.Typer(help="Evaluation run management")
app.add_typer(run_app, name="run")


@run_app.command("create")
def run_create(
    project_id:  str = typer.Argument(..., help="Project UUID"),
    dataset_id:  str = typer.Option(..., "--dataset-id",  "-d", help="Dataset UUID"),
    model_id:    str = typer.Option(..., "--model-id",    "-m", help="Model config UUID"),
    prompt_id:   str = typer.Option(..., "--prompt-id",   "-p", help="Prompt template UUID"),
    template_id: str = typer.Option(..., "--template-id", "-t", help="Eval template UUID"),
    experiment:  str = typer.Option("",  "--experiment",  "-e", help="Experiment name (for grouping)"),
    tags:        str = typer.Option("",  "--tags",             help="Comma-separated tags"),
):
    """Create and start an evaluation run."""
    cfg     = _get_config()
    payload: dict = {
        "dataset_id":          dataset_id,
        "model_config_id":     model_id,
        "prompt_template_id":  prompt_id,
        "eval_template_id":    template_id,
    }
    if experiment:
        payload["experiment_name"] = experiment
    if tags:
        payload["tags"] = [t.strip() for t in tags.split(",") if t.strip()]
    with _client(cfg) as c:
        data = _check(c.post(f"{PREFIX}/projects/{project_id}/runs/", json=payload))
    console.print(f"[green]✓ Run created[/green]")
    console.print(f"  ID:     {data['id']}")
    console.print(f"  Status: {data['status']}")
    if experiment:
        console.print(f"  Experiment: {experiment}")


@run_app.command("list")
def run_list(
    project_id: str = typer.Argument(..., help="Project UUID"),
    experiment: str = typer.Option("", "--experiment", "-e", help="Filter by experiment name"),
    limit:      int = typer.Option(20, "--limit",  "-n"),
):
    """List evaluation runs in a project."""
    cfg    = _get_config()
    params = {"limit": limit}
    if experiment:
        params["experiment_name"] = experiment
    with _client(cfg) as c:
        data = _check(c.get(f"{PREFIX}/projects/{project_id}/runs/", params=params))
    items = data if isinstance(data, list) else data.get("items", [])
    t = Table(title=f"Runs — project {project_id[:8]}")
    for col in ("id", "status", "experiment", "model", "dataset", "rows", "created"):
        t.add_column(col)
    for r in items:
        t.add_row(
            r.get("id","")[:8],
            r.get("status",""),
            r.get("experiment_name","") or "—",
            r.get("model_name","—"),
            r.get("dataset_name","—"),
            str(r.get("total_rows","")),
            (r.get("created_at","")[:10] if r.get("created_at") else "—"),
        )
    console.print(t)


@run_app.command("status")
def run_status(
    project_id: str = typer.Argument(..., help="Project UUID"),
    run_id:     str = typer.Argument(..., help="Run UUID"),
):
    """Show live progress of an evaluation run."""
    cfg = _get_config()
    with _client(cfg) as c:
        data = _check(c.get(f"{PREFIX}/projects/{project_id}/runs/{run_id}/progress"))
    pct  = data.get("progress_pct", 0)
    done = int(pct / 5)
    bar  = "█" * done + "░" * (20 - done)
    console.print(Panel(
        f"Status: [bold]{data['status']}[/bold]\n"
        f"[{bar}] {pct:.1f}%\n"
        f"Processed: {data.get('processed_rows',0)} / {data.get('total_rows',0)} rows\n"
        f"{'[red]Error: ' + str(data.get('error_message','')) + '[/red]' if data.get('error_message') else ''}",
        title=f"Run {run_id[:8]}"
    ))


# ─────────────────────────────────────────────────────────────────────────────
# Results subcommands
# ─────────────────────────────────────────────────────────────────────────────

results_app = typer.Typer(help="Results and reporting commands")
app.add_typer(results_app, name="results")


@results_app.command("show")
def results_show(
    project_id: str = typer.Argument(..., help="Project UUID"),
    run_id:     str = typer.Argument(..., help="Run UUID"),
):
    """Show aggregate metric results — the PRD Section 7.5 comparison table."""
    cfg = _get_config()
    with _client(cfg) as c:
        data = _check(c.get(f"{PREFIX}/projects/{project_id}/runs/{run_id}/analytics"))
    t = Table(title=f"Results — run {run_id[:8]}")
    for col in ("metric", "mean", "median", "p95", "min", "max", "count"):
        t.add_column(col, justify="right" if col != "metric" else "left")
    for m in data.get("metric_summaries", []):
        t.add_row(
            m["metric_name"],
            f"{m['mean']:.4f}", f"{m['median']:.4f}", f"{m['p95']:.4f}",
            f"{m['min']:.4f}", f"{m['max']:.4f}", str(m["count"]),
        )
    console.print(t)
    console.print(
        f"\n  Total cost:    [bold]${data.get('total_cost_usd', 0):.6f}[/bold]\n"
        f"  Mean latency:  [bold]{data.get('mean_latency_ms', 0):.0f}ms[/bold]  "
        f"(P95: {data.get('p95_latency_ms', 0):.0f}ms)\n"
        f"  Error rate:    [bold]{data.get('error_rate', 0)*100:.1f}%[/bold]"
    )


@results_app.command("export")
def results_export(
    project_id: str  = typer.Argument(..., help="Project UUID"),
    run_id:     str  = typer.Argument(..., help="Run UUID"),
    format:     str  = typer.Option("csv", "--format", "-f",
                                    help="csv | xlsx | pdf | plots | finetune"),
    output:     Path = typer.Option(None, "--output", "-o", help="Output file path"),
):
    """Export run results: CSV per-sample, XLSX workbook, PDF report, plots ZIP, or JSONL for fine-tuning."""
    cfg = _get_config()
    ext_map = {"csv": "csv", "xlsx": "xlsx", "pdf": "pdf", "plots": "zip", "finetune": "jsonl"}
    url_map = {
        "csv":      f"{PREFIX}/projects/{project_id}/runs/{run_id}/report/csv",
        "xlsx":     f"{PREFIX}/projects/{project_id}/runs/{run_id}/export/xlsx",
        "pdf":      f"{PREFIX}/projects/{project_id}/runs/{run_id}/export/pdf",
        "plots":    f"{PREFIX}/projects/{project_id}/runs/{run_id}/report/plots",
        "finetune": f"{PREFIX}/projects/{project_id}/runs/{run_id}/export/finetune",
    }
    if format not in url_map:
        console.print(f"[red]Unknown format. Choose: {', '.join(url_map)}[/red]")
        raise typer.Exit(1)
    with _client(cfg) as c:
        resp = c.get(url_map[format])
    if resp.status_code >= 400:
        console.print(f"[red]Error {resp.status_code}: {resp.text}[/red]")
        raise typer.Exit(1)
    out = output or Path(f"benchmind_{run_id[:8]}.{ext_map[format]}")
    out.write_bytes(resp.content)
    console.print(f"[green]✓ Saved {format} report → {out}[/green]  ({len(resp.content):,} bytes)")


# ─────────────────────────────────────────────────────────────────────────────
# Compare
# ─────────────────────────────────────────────────────────────────────────────

@app.command()
def compare(
    project_id: str = typer.Argument(..., help="Project UUID"),
    run_ids:    str = typer.Argument(..., help="Comma-separated run UUIDs to compare"),
):
    """Multi-run comparison table — PRD Section 7.5 (Model | Faithfulness | Relevance | Cost | Latency)."""
    cfg = _get_config()
    with _client(cfg) as c:
        data = _check(c.get(
            f"{PREFIX}/projects/{project_id}/analytics/comparison",
            params={"run_ids": run_ids},
        ))
    rows = data.get("comparison", [])
    if not rows:
        console.print("[yellow]No results found for these run IDs.[/yellow]")
        return
    t = Table(title="Model Comparison — PRD §7.5")
    for col in ("model", "dataset", "faithfulness", "relevance", "coherence", "hallucination", "cost", "latency"):
        t.add_column(col, justify="right" if col not in ("model", "dataset") else "left")

    def fmt(v):
        return f"{v:.3f}" if isinstance(v, (int, float)) else ("—" if v is None else str(v))

    for r in rows:
        t.add_row(
            r.get("model_name", "—"), r.get("dataset", "—"),
            fmt(r.get("faithfulness")),    fmt(r.get("answer_relevance")),
            fmt(r.get("coherence")),       fmt(r.get("hallucination")),
            r.get("cost_tier", "—"),       r.get("latency_tier", "—"),
        )
    console.print(t)


# ─────────────────────────────────────────────────────────────────────────────
# Experiment tracking subcommands
# ─────────────────────────────────────────────────────────────────────────────

experiment_app = typer.Typer(help="Experiment tracking (W&B-style grouping)")
app.add_typer(experiment_app, name="experiment")


@experiment_app.command("list")
def experiment_list(project_id: str = typer.Argument(..., help="Project UUID")):
    """List all experiment groups and their aggregate results."""
    cfg = _get_config()
    with _client(cfg) as c:
        data = _check(c.get(f"{PREFIX}/projects/{project_id}/experiments"))
    t = Table(title=f"Experiments — project {project_id[:8]}")
    for col in ("experiment", "runs", "best_faithfulness", "best_model", "latest_run"):
        t.add_column(col)
    for e in data.get("experiments", []):
        t.add_row(
            e.get("experiment_name", "—"),
            str(e.get("run_count", 0)),
            f"{e.get('best_faithfulness', 0):.3f}" if e.get("best_faithfulness") is not None else "—",
            e.get("best_model", "—"),
            e.get("latest_run", "—")[:10] if e.get("latest_run") else "—",
        )
    console.print(t)


if __name__ == "__main__":
    app()
