"""
Regenerate client_results/ from a REAL, larger benchmark run.

Self-contained (no API server / Celery — same proven path as
scripts/generate_benchmark.py): runs llama-3.3-70b vs llama-3.1-8b on a QA
dataset, computes the TRUSTED deterministic metrics (exact_match, token_f1) for
free + coherence (LLM-judge, single-sample, REPORT-ONLY), measures latency, and
prices cost from the real table.

Writes per-row CSVs + analytics.json in the existing client_results format, so
the downstream charts (make_pro_charts.py) and RESULTS_SUMMARY.md stay data-true.

  $env:PYTHONPATH="."
  $env:BENCH_SAMPLE="100"      # rows per model (default 100 = full dataset)
  python make_client_results.py
"""
from __future__ import annotations
import ast, asyncio, csv, json, os, sys, time
from pathlib import Path
from statistics import fmean, median

for s in (sys.stdout, sys.stderr):
    if hasattr(s, "reconfigure"):
        s.reconfigure(encoding="utf-8", errors="replace")

# coherence judge: single sample for the benchmark (it's report-only) — avoids
# 3x judge calls and free-tier rate-limit storms. Set BEFORE importing settings.
os.environ.setdefault("LLM_JUDGE_SELF_CONSISTENCY_SAMPLES", "1")

from types import SimpleNamespace
from app.models import LLMProvider
from app.services.langchain_service import LangChainService
from app.evaluators.registry import get_evaluators
from app.services.cost import compute_cost

ROOT = Path(__file__).resolve().parent
UPLOADS = ROOT / "data" / "uploads"
OUT = ROOT / (os.getenv("BENCH_OUT", "client_results"))
OUT.mkdir(parents=True, exist_ok=True)

SAMPLE = int(os.getenv("BENCH_SAMPLE", "100"))
CALL_DELAY = float(os.getenv("BENCH_DELAY", "0.4"))
DATASET = os.getenv("BENCH_DATASET", "hotpot_qa_distractor_100.json")
# "open_book" (default): feed HotpotQA's own context (gold docs + distractors) —
# the faithful reading-comprehension setting the dataset is built for, identical
# for both models so the comparison isolates the model. "closed_book": question
# only (parametric memory) — much harder, deflated scores.
MODE = os.getenv("BENCH_MODE", "open_book")
CTX_CHARS = int(os.getenv("BENCH_CTX_CHARS", "6000"))
# HotpotQA gold answers are terse entities ("Delhi"). Force a terse output so the
# format matches the reference and exact_match / token_f1 are discriminative.
TERSE = ("Answer with ONLY the answer itself — a name, entity, number, or short "
         "phrase. No explanation, no full sentence.")


def _build_context(row) -> str:
    """Concatenate HotpotQA's 10 context paragraphs (gold + distractors)."""
    ctx = _meta(row).get("context", {})
    if not isinstance(ctx, dict):
        return ""
    titles, sent_lists = ctx.get("title", []), ctx.get("sentences", [])
    parts = []
    for i, sents in enumerate(sent_lists):
        title = titles[i] if i < len(titles) else ""
        parts.append(f"{title}: {' '.join(sents)}".strip())
    return "\n".join(parts)[:CTX_CHARS]


def _build_prompt(row) -> str:
    q = (row.get("input") or "")[:1500]
    if MODE == "open_book":
        ctx = _build_context(row)
        if ctx:
            return (f"{TERSE}\nUse ONLY the context below to answer.\n\n"
                    f"Context:\n{ctx}\n\nQuestion: {q}\nAnswer:")
    return f"{TERSE}\n\nQuestion: {q}\nAnswer:"
# TRUSTED deterministic metrics only — free, reproducible, NO judge API calls, so
# the 100-sample run is fast and immune to free-tier rate limits. The LLM-judge
# coherence metric is omitted on purpose: it is report-only (does not decide the
# winner, §6) and rate-limits hard at scale on the free tier — letting it block a
# credible large-sample benchmark would be exactly the mistake §6 warns against.
METRICS = ["exact_match", "token_f1", "rougeL"]

# (tag, model_name, provider) — tag drives run_<tag>.csv and the analytics key.
MODELS = [
    ("gpt4omini", "gpt-4o-mini",          "openai"),
    ("8b",        "llama-3.1-8b-instant", "groq"),
]
# Comma-separated tags to ACTUALLY run; any other configured model reuses its
# existing run_<tag>.csv (so a clean prior run isn't burned re-running). Empty=all.
RUN_ONLY = [t for t in os.getenv("BENCH_RUN_ONLY", "").split(",") if t]


def _cfg(model, provider):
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


def _pct(vals, p):
    if not vals: return 0.0
    s = sorted(vals)
    return float(s[min(len(s) - 1, int(round(p * (len(s) - 1))))])


def _summary(name, vals):
    return {"metric_name": name, "mean": fmean(vals), "median": median(vals),
            "p95": _pct(vals, 0.95), "min": min(vals), "max": max(vals), "count": len(vals)}


async def run_model(tag, model, provider, rows):
    llm = LangChainService(_cfg(model, provider))
    evaluators = get_evaluators([{"metric": m} for m in METRICS])
    per_row, latencies, costs = [], [], []
    per_metric = {m: [] for m in METRICS}
    n_err = 0
    print(f"[{tag}] {model} on {len(rows)} rows ...", flush=True)
    for i, r in enumerate(rows):
        await asyncio.sleep(CALL_DELAY)
        resp = await llm.ainvoke(_build_prompt(r), reference=r.get("expected_output"))
        # CLEAN per-call inference latency (C4) — excludes retry/back-off waits, so
        # free-tier rate-limit throttling doesn't masquerade as slow inference.
        lat = int(resp.get("latency_ms") or 0)
        is_err = bool(resp.get("error"))
        n_err += int(is_err)
        cost = compute_cost(provider, model, resp.get("input_tokens", 0), resp.get("output_tokens", 0))
        latencies.append(lat); costs.append(cost)
        pred = resp.get("content") or ""
        ctx = {**_meta(r), "input": r.get("input", ""), "latency_ms": lat, "cost_usd": cost}
        scores = {}
        for ev in evaluators:
            sc, _, _ = await ev.evaluate(pred, r.get("expected_output"), ctx)
            if sc is not None:
                per_metric[ev.metric_name].append(float(sc))
                scores[ev.metric_name] = round(float(sc), 4)
        per_row.append({
            "row_index": i, "input": (r.get("input") or "")[:500],
            "expected_output": (r.get("expected_output") or "")[:500],
            "output": pred[:500], "latency_ms": lat, "cost_usd": round(cost, 8),
            "is_error": is_err,
            "metric_exact_match": scores.get("exact_match", ""),
            "metric_token_f1": scores.get("token_f1", ""),
            "metric_rougeL": scores.get("rougeL", ""),
        })
        if (i + 1) % 10 == 0:
            print(f"  [{tag}] {i+1}/{len(rows)}", flush=True)

    analytics = {
        "run_id": f"real-{tag.lower()}-{len(rows)}",
        "total_cost_usd": round(sum(costs), 8),
        "mean_latency_ms": fmean(latencies) if latencies else 0,
        "p95_latency_ms": _pct(latencies, 0.95),
        "error_rate": n_err / len(rows) if rows else 0,
        "metric_summaries": [_summary(m, v) for m, v in per_metric.items() if v],
    }
    return per_row, analytics


def _write_csv(path, rows):
    cols = ["row_index", "input", "expected_output", "output", "latency_ms",
            "cost_usd", "is_error", "metric_exact_match", "metric_token_f1", "metric_rougeL"]
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)


def _analytics_from_csv(path, run_id):
    """Rebuild a model's aggregate block by reading its per-row CSV — so a model
    whose CSV is REUSED (not re-run) is still included identically."""
    rows = list(csv.DictReader(open(path, encoding="utf-8")))
    lat = [float(r["latency_ms"]) for r in rows if r["latency_ms"]]
    cost = [float(r["cost_usd"]) for r in rows if r["cost_usd"]]
    n_err = sum(1 for r in rows if str(r["is_error"]).lower() == "true")
    summaries = []
    for col, name in [("metric_exact_match", "exact_match"),
                      ("metric_token_f1", "token_f1"), ("metric_rougeL", "rougeL")]:
        vals = [float(r[col]) for r in rows if r.get(col) not in (None, "")]
        if vals:
            summaries.append(_summary(name, vals))
    return {"run_id": run_id, "total_cost_usd": round(sum(cost), 8),
            "mean_latency_ms": fmean(lat) if lat else 0, "p95_latency_ms": _pct(lat, 0.95),
            "error_rate": n_err / len(rows) if rows else 0, "metric_summaries": summaries}


async def main():
    rows = json.loads((UPLOADS / DATASET).read_text(encoding="utf-8"))[:SAMPLE]
    print(f"=== REAL client benchmark: {len(rows)} rows · {DATASET} · MODE={MODE} · "
          f"models={[m for _, m, _ in MODELS]} ===", flush=True)
    for tag, model, provider in MODELS:
        csv_path = OUT / f"run_{tag}.csv"
        if RUN_ONLY and tag not in RUN_ONLY:
            if csv_path.exists():
                print(f"[{tag}] reuse existing {csv_path.name} (not re-run)", flush=True)
                continue
            print(f"[{tag}] no existing CSV — running despite RUN_ONLY", flush=True)
        per_row, _ = await run_model(tag, model, provider, rows)
        _write_csv(csv_path, per_row)

    # Rebuild analytics.json from the CSVs (covers both run and reused models).
    analytics = {}
    for tag, model, provider in MODELS:
        p = OUT / f"run_{tag}.csv"
        if p.exists():
            analytics[tag] = _analytics_from_csv(p, f"real-{tag}-{SAMPLE}")
    (OUT / "analytics.json").write_text(json.dumps(analytics, ensure_ascii=False), encoding="utf-8")
    print("\n=== DONE ===", flush=True)
    for tag, a in analytics.items():
        ms = {m["metric_name"]: round(m["mean"], 4) for m in a["metric_summaries"]}
        print(f"  {tag}: latency={round(a['mean_latency_ms'])}ms err={round(a['error_rate'],3)} "
              f"cost=${a['total_cost_usd']} {ms}", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
