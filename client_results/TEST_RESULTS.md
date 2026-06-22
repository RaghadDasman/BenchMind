# BenchMind — Automated Test Results

**Result:** ✅ **284 / 284 tests passed** · 0 failures · 23 test modules · ~17s

| Module | Tests | Status |
|--------|:-----:|:------:|
| Core Evaluators | 35 | ✅ pass |
| Data Transformers | 31 | ✅ pass |
| API Integration | 25 | ✅ pass |
| Judge Calibration | 24 | ✅ pass |
| Extended Evaluators | 18 | ✅ pass |
| Agent Trajectory | 16 | ✅ pass |
| Auth & JWT | 15 | ✅ pass |
| **Metric Trust Gating** | 14 | ✅ pass |
| **Best-Config Recommendation** | 13 | ✅ pass |
| Fine-tune Export | 11 | ✅ pass |
| **Regression Gate** | 11 | ✅ pass |
| Cost & Pricing | 10 | ✅ pass |
| Judge Parsing | 10 | ✅ pass |
| Metric Diagnostics | 10 | ✅ pass |
| BLEU Plugin | 7 | ✅ pass |
| Prompt Optimization | 6 | ✅ pass |
| Reproducibility | 6 | ✅ pass |
| **LLM Retry (transient-error)** | 5 | ✅ pass |
| **Token Fallback & Mock** | 5 | ✅ pass |
| Data Contamination | 4 | ✅ pass |
| Judge Self-Consistency | 4 | ✅ pass |
| **Golden Regression** | 2 | ✅ pass |
| **RAG Embedding Cache** | 2 | ✅ pass |

**New since last report (+52 tests):** metric-trust gating (EVALUATION_NOTES §6),
the automated best-config recommendation, the trust-gated regression gate, a
golden metric-vector regression test, real transient-error retries, token-count
fallback, and the RAG embedding-cache fix.

> Run with `pytest` over the full backend suite. Every subsystem (auth,
> evaluators, RAG, judge calibration, cost, reproducibility, exports,
> recommendation, regression gate, trust gating) is covered and green.
