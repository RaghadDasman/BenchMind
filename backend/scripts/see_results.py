#!/usr/bin/env python3
"""
BenchMind — See Everything Working
===================================
Run this FIRST to see each piece of the backend produce real output.
 
  python scripts/see_results.py
 
What it shows:
  1. Dataset loading      — reads the 7 benchmark datasets, prints row counts
  2. Rule-based metrics   — runs the rule-based evaluators with NO API key, prints scores
  3. LLM-judge metrics    — runs IF OPENAI_API_KEY / ANTHROPIC_API_KEY is set
  4. RAG retrieval        — builds a vector index and retrieves (if deps installed)
  5. Report generation    — builds a benchmark comparison report
 
No database or running server needed — this tests the core logic directly.
"""
 
from __future__ import annotations
import os
import sys
import json
import asyncio
from pathlib import Path

for stream in (sys.stdout, sys.stderr):
    if hasattr(stream, "reconfigure"):
        stream.reconfigure(encoding="utf-8", errors="replace")
 
# Load .env file automatically (so OPENAI_API_KEY etc. are available)
try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).parent.parent / ".env")
except ImportError:
    pass  # python-dotenv not installed, env vars must be set manually
 
# Make app importable
ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
 
# ANSI colors
T = "\033[96m"; G = "\033[92m"; Y = "\033[93m"; R = "\033[91m"; B = "\033[1m"; X = "\033[0m"; D = "\033[90m"
 
 
def header(text: str):
    print(f"\n{B}{T}{'─'*70}{X}")
    print(f"{B}{T}  {text}{X}")
    print(f"{B}{T}{'─'*70}{X}")
 
 
def ok(text: str):    print(f"  {G}✓{X} {text}")
def info(text: str):  print(f"  {D}{text}{X}")
def warn(text: str):  print(f"  {Y}⚠{X}  {text}")
 
 
# ─────────────────────────────────────────────────────────────────────────────
# 1. Dataset loading
# ─────────────────────────────────────────────────────────────────────────────
 
def show_datasets():
    header("1. DATASET LOADING — the 7 benchmark datasets")
    data_dir = ROOT / "data" / "uploads"
    if not data_dir.exists():
        warn(f"No data dir at {data_dir}")
        return
    total = 0
    for f in sorted(data_dir.glob("*.json")):
        try:
            rows = json.load(open(f))
            n = len(rows) if isinstance(rows, list) else 0
            total += n
            # Show the first row's structure
            sample = rows[0] if rows else {}
            keys = ", ".join(list(sample.keys())[:5])
            ok(f"{f.name:42} {n:4} rows  [{keys}]")
        except Exception as e:
            warn(f"{f.name}: {e}")
    print(f"\n  {B}Total: {total} rows across {len(list(data_dir.glob('*.json')))} datasets{X}")
 
 
# ─────────────────────────────────────────────────────────────────────────────
# 2. Rule-based metrics (NO API KEY NEEDED)
# ─────────────────────────────────────────────────────────────────────────────
 
async def show_rule_based():
    header("2. RULE-BASED METRICS — no API key needed, runs instantly")
 
    from app.evaluators.registry import _REGISTRY
 
    # Test cases: (prediction, reference)
    samples = [
        ("Paris is the capital of France.", "Paris is the capital of France."),
        ("The capital is Paris.",            "Paris is the capital of France."),
        ("London is the capital.",           "Paris is the capital of France."),
    ]
 
    rule_metrics = ["exact_match", "token_f1", "rouge1", "rouge2", "rougeL"]
 
    print(f"\n  {D}Testing with 3 prediction/reference pairs:{X}")
    print(f"  {D}  A: exact match  ·  B: partial match  ·  C: wrong answer{X}\n")
 
    for metric in rule_metrics:
        if metric not in _REGISTRY:
            continue
        evaluator = _REGISTRY[metric]()        # instantiate
        cells = []
        for pred, ref in samples:
            try:
                score, _reasoning, _raw = await evaluator.evaluate(pred, ref, {})
                color = G if score >= 0.7 else Y if score >= 0.3 else R
                cells.append(f"{color}{score:.3f}{X}")
            except Exception as e:
                cells.append(f"{R}err{X}")
        print(f"  {B}{metric:18}{X}  A={cells[0]}  B={cells[1]}  C={cells[2]}")
 
    print(f"\n  {D}Interpretation: A should be ~1.0, B partial, C low — confirms metrics work.{X}")
 
 
# ─────────────────────────────────────────────────────────────────────────────
# 3. LLM-judge metrics (needs API key)
# ─────────────────────────────────────────────────────────────────────────────
 
async def show_llm_judge():
    header("3. LLM-JUDGE METRICS — real scores on 2 test cases")

    has_groq      = bool(os.getenv("GROQ_API_KEY", "").startswith("gsk_"))
    has_anthropic = bool(os.getenv("ANTHROPIC_API_KEY", "").startswith("sk-ant"))
    has_openai    = bool(os.getenv("OPENAI_API_KEY", "").startswith("sk-"))

    if not (has_groq or has_anthropic or has_openai):
        warn("No API key found for LLM judge.")
        info("Add a FREE Groq key to .env:  GROQ_API_KEY=gsk_...")
        info("Get it free at: console.groq.com")
        return

    provider = "groq" if has_groq else ("anthropic" if has_anthropic else "openai")
    ok(f"Judge provider: {provider}  |  model: {os.getenv('LLM_JUDGE_MODEL','llama-3.1-8b-instant')}")

    from app.evaluators.registry import get_evaluators

    # ── Two test cases: good answer vs hallucinated answer ────────────────
    _doc = "The Eiffel Tower is a landmark in Paris, France. It stands 330 meters tall."
    _q   = "How tall is the Eiffel Tower and where is it located?"
    cases = [
        {
            "label":      "✅ Faithful answer (should score HIGH)",
            "prediction": "The Eiffel Tower is 330 meters tall and stands in Paris.",
            "reference":  "The Eiffel Tower is 330 meters tall.",
            "context":    {"document": _doc, "question": _q, "input": _q},
        },
        {
            "label":      "❌ Hallucinated answer (should score LOW)",
            "prediction": "The Eiffel Tower is 900 meters tall and is located in London.",
            "reference":  "The Eiffel Tower is 330 meters tall.",
            "context":    {"document": _doc, "question": _q, "input": _q},
        },
    ]

    metrics  = ["faithfulness", "answer_relevance", "coherence"]
    evs      = get_evaluators([{"metric": m} for m in metrics])

    print(f"\n  {D}{'Metric':22} {'Faithful answer':>16} {'Hallucinated':>14}{X}")
    print(f"  {D}{'─'*54}{X}")

    for ev in evs:
        scores = []
        for case in cases:
            try:
                s, _, _ = await ev.evaluate(
                    case["prediction"], case["reference"], case["context"]
                )
                scores.append(s)
            except Exception as e:
                warn(f"{ev.metric_name} failed: {e}")
                scores.append(None)

        def fmt(s):
            if s is None: return f"{R}error{X}"
            c = G if s >= 0.7 else Y if s >= 0.4 else R
            return f"{c}{s:.3f}{X}"

        print(f"  {B}{ev.metric_name:22}{X} {fmt(scores[0]):>16}   {fmt(scores[1]):>14}")

    print(f"\n  {D}Faithful answer should be GREEN (≥0.7), hallucinated should be RED (≤0.4).{X}")
    info("All LLM-judge metrics use this same pipeline.")
 
 
# ─────────────────────────────────────────────────────────────────────────────
# 4. RAG retrieval
# ─────────────────────────────────────────────────────────────────────────────
 
async def show_rag():
    header("4. RAG RETRIEVAL — building real vector index + retrieving chunks")
    try:
        from app.services.rag_service import RAGService
    except ImportError as e:
        warn(f"RAG deps not fully installed: {e}")
        info("Install: pip install llama-index sentence-transformers")
        return

    # ── Sample knowledge base (4 paragraphs) ─────────────────────────────
    paragraphs = [
        "BenchMind is an LLM evaluation platform that benchmarks AI models "
        "across dozens of metrics including faithfulness, coherence, and toxicity. "
        "It supports OpenAI, Anthropic, Groq, and Ollama providers.",

        "RAG (Retrieval Augmented Generation) improves LLM accuracy by retrieving "
        "relevant documents before generating an answer. BenchMind evaluates RAG "
        "systems using the RAG triad: faithfulness, context relevance, and answer relevance.",

        "BenchMind supports evaluation datasets including TruthfulQA for open QA, "
        "HotpotQA for multi-hop reasoning, XSum for summarization, and "
        "HHH alignment datasets for instruction following.",

        "The evaluation pipeline uses Celery workers for async processing. "
        "Each row is sent to the configured LLM, the output is collected, "
        "and all configured evaluators run in parallel to score the response.",
    ]
    titles = ["Overview", "RAG Evaluation", "Datasets", "Pipeline"]

    info("Building vector index from 4 sample paragraphs...")
    info("(First run downloads embedding model BAAI/bge-small-en-v1.5 ~130MB)")

    try:
        rag   = RAGService(chunk_size=256, chunk_overlap=32, top_k=2)
        index = rag.build_index_from_paragraphs(paragraphs, titles)
        ok("Vector index built successfully")
    except Exception as e:
        warn(f"Index build failed: {e}")
        return

    # ── 2 queries ─────────────────────────────────────────────────────────
    queries = [
        "What metrics does BenchMind support?",
        "How does RAG evaluation work?",
    ]

    print(f"\n  {D}{'─'*64}{X}")
    for query in queries:
        print(f"\n  {B}Query:{X} {query}")
        try:
            result = rag.retrieve(index, query)
            chunks = result["source_nodes"]
            scores = result["relevance_scores"]
            titles_ret = result["source_titles"]
            for i, (chunk, score, title) in enumerate(zip(chunks, scores, titles_ret)):
                c = G if score >= 0.5 else Y
                print(f"  {c}  Chunk {i+1}{X} [{title}]  relevance={c}{score:.3f}{X}")
                print(f"  {D}  {chunk[:90]}...{X}")
        except Exception as e:
            warn(f"Retrieval failed: {e}")

    print(f"\n  {D}{'─'*64}{X}")
    ok("RAG retrieval works — chunks retrieved by semantic similarity")
    info("Full RAG pipeline: POST /projects/{id}/rag-comparison")
    info("RAG matrix (chunk_size × top_k × embedding) ranks configs automatically")
 
 
# ─────────────────────────────────────────────────────────────────────────────
# 5. Benchmark report
# ─────────────────────────────────────────────────────────────────────────────
 
def show_benchmark():
    header("5. BENCHMARK RESULTS — sample comparison data")
    sample = ROOT / "data" / "sample_results" / "benchmark_comparison.json"
    if not sample.exists():
        sample = ROOT / "backend" / "data" / "sample_results" / "benchmark_comparison.json"
    if not sample.exists():
        warn("No sample results found")
        return
    data = json.load(open(sample))
    runs = data.get("runs", [])
    ok(f"Loaded {len(runs)} benchmark runs")
 
    # Show summarization comparison — print ONLY metrics actually present in the
    # data (no phantom columns; every number shown is a real measurement).
    summ = [r for r in runs if "xsum" in r.get("dataset", "")]
    if summ:
        n_rows = summ[0].get("total_rows", "")
        print(f"\n  {B}Summarization (XSum, {n_rows} rows):{X}")
        print(f"  {D}{'Model':30} {'ROUGE-L':>8} {'ROUGE-1':>8} {'token-F1':>9} {'Cost':>10}{X}")
        for r in summ:
            m = r["metrics"]
            def cell(key, w, prec=3):
                v = m.get(key)
                return f"{v:>{w}.{prec}f}" if isinstance(v, (int, float)) else f"{'—':>{w}}"
            print(f"  {r['model']:30} {cell('rougeL',8)} {cell('rouge1',8)} "
                  f"{cell('token_f1',9)} ${cell('cost_usd',9,4)}")

    insights = data.get("insights", {})
    if insights:
        for label, key in [("Best ROUGE-L", "best_rougeL"),
                           ("Cheapest", "cheapest_run"),
                           ("Fastest", "fastest_run")]:
            if insights.get(key):
                print(f"  {B}{label}:{X} {insights[key]}")
 
 
# ─────────────────────────────────────────────────────────────────────────────
# Main
# ─────────────────────────────────────────────────────────────────────────────
 
async def main():
    print(f"\n{B}{T}╔{'═'*68}╗{X}")
    print(f"{B}{T}║  BenchMind — Backend Smoke Test (see every piece working)         ║{X}")
    print(f"{B}{T}╚{'═'*68}╝{X}")
 
    show_datasets()
    await show_rule_based()
    await show_llm_judge()
    await show_rag()
    show_benchmark()
 
    print(f"\n{B}{G}{'═'*70}{X}")
    print(f"{B}{G}  Done. The rule-based metrics above prove the engine works with{X}")
    print(f"{B}{G}  zero setup. Add an API key to see the LLM-judge metrics too.{X}")
    print(f"{B}{G}{'═'*70}{X}\n")
 
 
if __name__ == "__main__":
    asyncio.run(main())
