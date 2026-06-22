# BenchMind — Model Evaluation Report

**Platform:** BenchMind — LLM Evaluation Platform
**Benchmark:** Multi-hop QA (HotpotQA, distractor) · **100 questions** · open-book (full context)
**Models compared:** OpenAI `gpt-4o-mini` vs Groq `llama-3.1-8b-instant`
**Metrics:** trusted deterministic only (Exact-Match, Token-F1, ROUGE-L)

> Methodology — two independent stages: **(1) model benchmarking** with fixed full
> context (isolates the model from retrieval error), and **(2) retrieval-pipeline
> evaluation** (separate, model-free — see end). They are not mixed.

## Stage 1 — Model comparison (full-context, n = 100)

| Metric | GPT-4o-mini | Llama-3.1-8B | Winner |
|--------|:-----------:|:------------:|:------:|
| **Exact-Match** | **0.710** | 0.650 | GPT-4o-mini |
| **Token-F1** | **0.807** | 0.756 | GPT-4o-mini |
| **ROUGE-L** | **0.807** | 0.757 | GPT-4o-mini |
| Cost / 1K answers | $0.197 | **$0.068** | 8B (~3×) |
| Error rate | 0% | 0% | tie |

### 🏆 Recommendation: **`llama-3.1-8b-instant`** (best value)

Overall **0.83** (quality 60 / cost 40). GPT-4o-mini has **higher quality but only
by ~3–6 points**; the 8B delivers **~95% of the quality at ~⅓ the cost**, so the
recommender picks it up to a quality weight of ~80%. Choose GPT-4o-mini only when
quality is paramount and cost is no object.

### ⚠️ Latency is reported but NOT used to rank (free-tier confound)

8B's measured per-call latency in this run was high (~13 s) — but that reflects
**Groq free-tier throttling under sustained 1.7K-token-prompt load**, not the
model's speed: an isolated 8B call is **~0.7 s**. GPT-4o-mini (paid) was not
throttled (~1 s). Because latency here measures *infrastructure tier*, not the
model, it is excluded from the verdict (weight 0) and flagged on the chart.

## Stage 2 — Retrieval-pipeline quality (model-free, n = 100)

Does the retriever surface the *right* docs? Ground truth = HotpotQA
`supporting_facts` (2 gold docs hidden among 8 distractors). Uses the platform's
real retriever (`rag_service`, local embeddings) — no LLM involved.

| k | recall@k | hit@k | full@k (both gold) |
|:-:|:--------:|:-----:|:------------------:|
| 1 | 0.44 | 0.88 | 0.00 |
| 2 | 0.70 | 0.96 | 0.43 |
| **3** | **0.76** | **0.98** | **0.54** |
| 5 | 0.85 | 0.99 | 0.70 |

**Read:** single-doc retrieval is strong (**hit@3 = 0.98**); the weak point is
**multi-hop** (**full@3 = 0.54** — both gold docs together), because the 2nd doc
is reached via a *bridge entity*, not the question text. Raw: `retrieval_eval.json`.

## Stage 3 — which retrieval strategy actually helps the model? (measured, n = 50)

Don't theorise — integrate the chosen 8B on each strategy and measure ANSWER
accuracy (not retrieval recall). `rag_strategies.json`:

| strategy | Exact-Match | Token-F1 | latency | cost/1k |
|----------|:-----------:|:--------:|:-------:|:-------:|
| **top-3** | 0.600 | 0.699 | **2,650 ms** | **$0.020** |
| top-5 | 0.620 | 0.728 | 5,927 ms | $0.034 |
| rerank-3 (cross-encoder) | 0.580 | 0.669 | 3,245 ms | $0.020 |

**Decision: ship `top-3`.** The data overturned both intuitions:
- top-5's EM "win" is **1 question on n=50** (within ±0.07 noise) — no real gain,
  yet it costs +67% and is ~2× slower. Higher retrieval recall did **not** convert
  to higher answer accuracy.
- **Re-ranking HURT** (lowest EM/F1). A query-relevance cross-encoder demotes the
  multi-hop *bridge* doc (which is not query-relevant by construction) and promotes
  query-similar distractors. Re-ranking helps single-hop, hurts multi-hop.

So top-3 gives tied-best accuracy at the lowest cost and latency. A true
multi-hop lift needs an **iterative retriever** (retrieve → read → re-query on the
bridge entity), not more chunks or relevance re-ranking — a future step, measured
the same way before adoption.

## Charts (`pro_plots/`)

| File | Chart |
|------|-------|
| `01`–`02` | KPI cards + quality-metric comparison |
| `03` | Latency & cost (latency carries a free-tier caveat) |
| `04`–`06` | Score distributions · per-question heatmap · capability radar |
| `07` | Backend test-suite summary (284 tests) |

## Files
- Per-row: `run_gpt4omini.csv`, `run_8b.csv` (100 rows); `results.csv` (combined).
- Aggregates: `analytics.json`. Retrieval: `retrieval_eval.json`.
- Regenerate: `make_client_results.py` (models), `eval_retrieval.py` (retrieval),
  `make_pro_charts.py` (charts). All read/write `client_results/` — never hand-edited.

> AI-integrity: the verdict rests only on **trusted** signals (deterministic
> quality + measured cost). LLM-judge metrics and the free-tier-confounded latency
> are reported, not used to decide. Sample = full 100-row dataset.
