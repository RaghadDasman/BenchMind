"""
Retrieval-quality evaluation — INDEPENDENT of any LLM (PRD §7.2 RAG eval).

Separate stage from model benchmarking (per the agreed methodology): here we do
NOT compare models — we ask one question only: does the retriever surface the
RIGHT documents? Ground truth = HotpotQA `supporting_facts.title` (the 2 gold
docs that actually contain the answer), hidden among 8 distractor docs.

Uses the platform's real retriever (services.rag_service, with the C3 cached
embedding model), so this also proves the RAG path genuinely consumes the context.

Metrics (averaged over questions, at several k):
  recall@k     — fraction of the gold docs that appear in the top-k retrieved
  hit@k        — at least one gold doc in top-k
  full@k       — BOTH gold docs in top-k (the strict multi-hop bar)

  $env:PYTHONPATH="."; python eval_retrieval.py
"""
from __future__ import annotations
import json, os, sys
from pathlib import Path
from statistics import fmean

for s in (sys.stdout, sys.stderr):
    if hasattr(s, "reconfigure"):
        s.reconfigure(encoding="utf-8", errors="replace")

from app.services.rag_service import RAGService

UPLOADS = Path("data/uploads")
DATASET = os.getenv("BENCH_DATASET", "hotpot_qa_distractor_100.json")
SAMPLE = int(os.getenv("BENCH_SAMPLE", "100"))
K_LIST = [1, 2, 3, 5]
K_MAX = 10  # retrieve all chunks, then evaluate ranking at each k


def _unique_in_order(titles):
    seen = []
    for t in titles:
        if t and t not in seen:
            seen.append(t)
    return seen


def main():
    data = json.loads((UPLOADS / DATASET).read_text(encoding="utf-8"))[:SAMPLE]
    rag = RAGService(top_k=K_MAX)
    recall = {k: [] for k in K_LIST}
    hit = {k: [] for k in K_LIST}
    full = {k: [] for k in K_LIST}
    n = 0
    print(f"=== Retrieval eval: {len(data)} questions · {DATASET} · "
          f"embedder=local (no LLM) ===", flush=True)
    for i, row in enumerate(data):
        md = row.get("metadata", {})
        sf = md.get("supporting_facts", {})
        gold = set(sf.get("title", []) if isinstance(sf, dict) else [])
        if not gold:
            continue
        index = rag.build_index_from_hotpot_metadata(md)
        res = rag.retrieve(index, row.get("input", ""))
        ranked = _unique_in_order(res["source_titles"])
        for k in K_LIST:
            topk = set(ranked[:k])
            found = len(gold & topk)
            recall[k].append(found / len(gold))
            hit[k].append(1.0 if found else 0.0)
            full[k].append(1.0 if gold <= topk else 0.0)
        n += 1
        if (i + 1) % 20 == 0:
            print(f"  {i+1}/{len(data)}", flush=True)

    print(f"\n=== RETRIEVAL QUALITY (n={n}, gold=2 docs/question among 10) ===", flush=True)
    print(f"{'k':>3} | {'recall@k':>9} | {'hit@k':>7} | {'full@k (both)':>13}")
    out = {}
    for k in K_LIST:
        r, h, f = fmean(recall[k]), fmean(hit[k]), fmean(full[k])
        out[k] = {"recall": round(r, 4), "hit": round(h, 4), "full": round(f, 4)}
        print(f"{k:>3} | {r:>9.3f} | {h:>7.3f} | {f:>13.3f}")

    Path("client_results").mkdir(exist_ok=True)
    (Path("client_results") / "retrieval_eval.json").write_text(
        json.dumps({"n": n, "dataset": DATASET, "gold_docs_per_q": 2,
                    "embedder": "local sentence-transformer", "by_k": out},
                   indent=2), encoding="utf-8")
    print("\nwrote client_results/retrieval_eval.json", flush=True)


if __name__ == "__main__":
    main()
