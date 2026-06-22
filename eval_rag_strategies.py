"""
Stage 3 — pick the best RETRIEVAL STRATEGY by end-to-end ANSWER accuracy.

The "measure, don't guess" experiment: integrate the chosen model (Groq 8B) on
top of each retrieval strategy and compare the metric that actually matters —
answer Exact-Match / Token-F1 — not retrieval recall.

Strategies (one index build + one top-10 retrieve per question; derived from it):
  top3     — feed the top-3 retrieved chunks
  top5     — feed the top-5 (more recall, more noise)
  rerank3  — retrieve 10, RE-RANK with a local cross-encoder, feed best 3
             (targets multi-hop precision without a 2nd LLM call)

Model-free retrieval + local cross-encoder = no extra API cost beyond the 8B
answer calls. Subset (BENCH_SAMPLE rows) keeps it token-frugal on the free tier.

  $env:PYTHONPATH="."; python eval_rag_strategies.py
"""
from __future__ import annotations
import asyncio, json, os, sys
from pathlib import Path
from statistics import fmean
from types import SimpleNamespace

for s in (sys.stdout, sys.stderr):
    if hasattr(s, "reconfigure"):
        s.reconfigure(encoding="utf-8", errors="replace")

from app.models import LLMProvider
from app.services.rag_service import RAGService
from app.services.langchain_service import LangChainService
from app.services.cost import compute_cost
from app.evaluators.registry import ExactMatchEvaluator, TokenF1Evaluator
from sentence_transformers import CrossEncoder

UPLOADS = Path("data/uploads")
DATASET = os.getenv("BENCH_DATASET", "hotpot_qa_distractor_100.json")
SAMPLE = int(os.getenv("BENCH_SAMPLE", "40"))
DELAY = float(os.getenv("BENCH_DELAY", "0.3"))
STRATEGIES = ["top3", "top5", "rerank3"]

TERSE = ("Answer with ONLY the answer itself — a name, entity, number, or short "
         "phrase. No explanation, no full sentence.\nUse ONLY the context.")


def _cfg():
    return SimpleNamespace(provider=LLMProvider.groq, model_name="llama-3.1-8b-instant",
                           extra_params={"temperature": 0.0, "max_tokens": 64},
                           api_key_ref=None, seed=42, base_url=None)


def _prompt(chunks, q):
    ctx = "\n".join(c["text"] for c in chunks)
    return f"{TERSE}\n\nContext:\n{ctx}\n\nQuestion: {q}\nAnswer:"


async def main():
    data = json.loads((UPLOADS / DATASET).read_text(encoding="utf-8"))[:SAMPLE]
    rag = RAGService(top_k=10)
    reranker = CrossEncoder("cross-encoder/ms-marco-MiniLM-L-6-v2")
    llm = LangChainService(_cfg())
    em_ev, f1_ev = ExactMatchEvaluator(), TokenF1Evaluator()

    agg = {s: {"em": [], "f1": [], "lat": [], "cost": []} for s in STRATEGIES}
    print(f"=== RAG strategy bake-off: 8B · {len(data)} Qs · {DATASET} ===", flush=True)

    for i, row in enumerate(data):
        q, gold = row.get("input", ""), row.get("expected_output")
        index = rag.build_index_from_hotpot_metadata(row.get("metadata", {}))
        chunks10 = rag.retrieve(index, q)["chunks"]          # ranked top-10
        ranked = reranker.rank(q, [c["text"] for c in chunks10], top_k=3) \
            if chunks10 else []
        rerank3 = [chunks10[r["corpus_id"]] for r in ranked]

        variants = {"top3": chunks10[:3], "top5": chunks10[:5], "rerank3": rerank3}
        for strat, chunks in variants.items():
            if not chunks:
                continue
            await asyncio.sleep(DELAY)
            resp = await llm.ainvoke(_prompt(chunks, q), reference=gold)
            pred = resp.get("content") or ""
            em, _, _ = await em_ev.evaluate(pred, gold, {})
            f1, _, _ = await f1_ev.evaluate(pred, gold, {})
            if em is not None: agg[strat]["em"].append(em)
            if f1 is not None: agg[strat]["f1"].append(f1)
            agg[strat]["lat"].append(resp.get("latency_ms") or 0)
            agg[strat]["cost"].append(compute_cost(
                "groq", "llama-3.1-8b-instant",
                resp.get("input_tokens", 0), resp.get("output_tokens", 0)))
        if (i + 1) % 10 == 0:
            print(f"  {i+1}/{len(data)}", flush=True)

    print(f"\n=== RESULT (8B answer accuracy by retrieval strategy, n={len(data)}) ===", flush=True)
    print(f"{'strategy':>9} | {'Exact-Match':>11} | {'Token-F1':>8} | {'lat(ms)':>7} | {'cost/1k':>8}")
    summary = {}
    for s in STRATEGIES:
        a = agg[s]
        em, f1 = fmean(a["em"]), fmean(a["f1"])
        lat = round(fmean(a["lat"]))
        cost1k = round(sum(a["cost"]) / len(a["cost"]) * 1000, 4)
        summary[s] = {"exact_match": round(em, 4), "token_f1": round(f1, 4),
                      "mean_latency_ms": lat, "cost_per_1k": cost1k}
        print(f"{s:>9} | {em:>11.3f} | {f1:>8.3f} | {lat:>7} | ${cost1k:>7.4f}")

    # winner = best EM, tiebreak F1
    best = max(STRATEGIES, key=lambda s: (summary[s]["exact_match"], summary[s]["token_f1"]))
    print(f"\n🏆 BEST strategy: {best}  (EM={summary[best]['exact_match']}, "
          f"F1={summary[best]['token_f1']})", flush=True)
    Path("client_results").mkdir(exist_ok=True)
    (Path("client_results") / "rag_strategies.json").write_text(
        json.dumps({"n": len(data), "model": "llama-3.1-8b-instant",
                    "by_strategy": summary, "winner": best}, indent=2), encoding="utf-8")
    print("wrote client_results/rag_strategies.json", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
