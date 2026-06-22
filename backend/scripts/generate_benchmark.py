"""
Generate REAL multi-model benchmark results (PRD §12 deliverable) — replaces the
old hand-written SIMULATED sample_results/benchmark_comparison.json with numbers
that are actually computed by running models on the real benchmark datasets.

Self-contained: calls models directly via LangChainService (no API server / Celery
needed). Uses RULE-BASED metrics only (ROUGE / token-F1 / exact-match /
supporting-facts-F1) so there are NO judge API calls — every score is
deterministic, free, and real. Latency and cost are measured from the actual
generation calls (cost via the real pricing table).

  $env:PYTHONPATH="."; python scripts/generate_benchmark.py
"""
from __future__ import annotations
import ast, asyncio, json, os, sys, time
from datetime import datetime, timezone
from pathlib import Path
from statistics import fmean
from types import SimpleNamespace

for s in (sys.stdout, sys.stderr):
    if hasattr(s, "reconfigure"):
        s.reconfigure(encoding="utf-8", errors="replace")

from app.models import LLMProvider
from app.services.langchain_service import LangChainService
from app.evaluators.registry import get_evaluators
from app.services.cost import compute_cost

ROOT = Path(__file__).resolve().parent.parent
UPLOADS = ROOT / "data" / "uploads"
OUT = ROOT / "data" / "sample_results" / "benchmark_comparison.json"

SAMPLE = int(os.getenv("BENCH_SAMPLE", "5"))     # rows per dataset (small = free/fast)
CALL_DELAY = float(os.getenv("BENCH_DELAY", "1.5"))

# real, free models to compare (+ mock = zero-cost baseline)
MODELS = [
    ("groq", "llama-3.1-8b-instant"),
    ("groq", "llama-3.3-70b-versatile"),
    ("mock", "mock"),
]

# (file, task_type, prompt_prefix, rule-based metrics to apply)
DATASETS = [
    ("xsum_summarization_100.json", "SUMMARIZATION",
     "Summarize the following document in one sentence:\n\n",
     ["rougeL", "rouge1", "token_f1"]),
    ("hotpot_qa_distractor_100.json", "QA_MULTIHOP",
     "Answer the question concisely:\n\n",
     ["token_f1", "exact_match", "supporting_facts_f1"]),
]


def _cfg(provider, model):
    return SimpleNamespace(
        provider=getattr(LLMProvider, provider), model_name=model,
        extra_params={"temperature": 0.0, "max_tokens": 256},
        api_key_ref=None, seed=42, base_url=None)


def _meta(row):
    md = row.get("metadata")
    if isinstance(md, str):
        try: return ast.literal_eval(md)
        except Exception: return {}
    return md or {}


async def run_model(provider, model, rows, prefix, metric_names):
    llm = LangChainService(_cfg(provider, model))
    evaluators = get_evaluators([{"metric": m} for m in metric_names])
    per_metric = {m: [] for m in metric_names}
    latencies, costs = [], []
    for r in rows:
        await asyncio.sleep(CALL_DELAY)
        t0 = time.monotonic()
        resp = await llm.ainvoke(prefix + (r.get("input") or "")[:3000])
        latencies.append(int((time.monotonic() - t0) * 1000))
        tin, tout = resp.get("input_tokens", 0), resp.get("output_tokens", 0)
        costs.append(compute_cost(provider, model, tin, tout))
        ctx = {**_meta(r), "input": r.get("input", "")}
        pred = resp.get("content", "")
        for ev in evaluators:
            sc, _, _ = await ev.evaluate(pred, r.get("expected_output"), ctx)
            if sc is not None:                       # exclude not-evaluable (real only)
                per_metric[ev.metric_name].append(float(sc))
    metrics = {m: round(fmean(v), 4) for m, v in per_metric.items() if v}
    metrics["latency_ms"] = round(fmean(latencies)) if latencies else 0
    metrics["cost_usd"] = round(sum(costs), 6)
    return metrics


async def main():
    print(f"Generating REAL benchmark — {SAMPLE} rows/dataset, models={[m for _,m in MODELS]}")
    runs = []
    rid = 0
    for fname, task, prefix, metric_names in DATASETS:
        rows = json.loads((UPLOADS / fname).read_text(encoding="utf-8"))[:SAMPLE]
        for provider, model in MODELS:
            rid += 1
            print(f"  run {rid}: {model} on {fname} ...")
            metrics = await run_model(provider, model, rows, prefix, metric_names)
            runs.append({
                "run_id": f"real-{rid:03d}", "model": model, "provider": provider,
                "dataset": fname.replace(".json", ""), "task_type": task,
                "total_rows": len(rows), "metrics": metrics,
            })

    # data-derived insights (no hardcoded numbers)
    real_runs = [r for r in runs if r["provider"] != "mock"]
    def best(metric, lo=False):
        cand = [r for r in real_runs if metric in r["metrics"]]
        if not cand: return None
        r = (min if lo else max)(cand, key=lambda x: x["metrics"][metric])
        return f"{r['model']} ({metric}={r['metrics'][metric]})"

    insights = {
        "cheapest_run":   best("cost_usd", lo=True),
        "fastest_run":    best("latency_ms", lo=True),
        "best_rougeL":    best("rougeL"),
        "method": "REAL — computed by running the models on the datasets above "
                  "(rule-based metrics, measured latency, priced cost). No judge calls.",
    }

    out = {
        "_meta": {
            "description": "REAL multi-model benchmark (PRD §12) — computed by running models.",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "sample_rows_per_dataset": SAMPLE,
            "metrics_kind": "rule-based (deterministic, free) + measured latency/cost",
            "note": "Regenerate: python scripts/generate_benchmark.py",
        },
        "experiment": "groq-8b-vs-70b-vs-mock",
        "runs": runs,
        "insights": insights,
    }
    OUT.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\n  Wrote REAL results -> {OUT}")
    for r in runs:
        print(f"   {r['model']:26} {r['dataset'][:22]:22} {r['metrics']}")


if __name__ == "__main__":
    asyncio.run(main())
