# Evaluation Methodology — Limitations, Guidance & Enforced Rigor

AI-engineering rigor (SDA §13: *proper experimental design*) means being explicit
about what the metrics can and cannot tell you. **§1–§5** are **design-level caveats**
(not bugs — the numbers are computed correctly) that anyone reading a BenchMind report
should keep in mind. **§6–§10** document the **rigor that is now enforced in code** —
trust gating, the recommendation engine, the regression gate, and the RAG methodology —
so the platform acts on trustworthy signals by construction, not by good intentions.

## 1. Metric redundancy / correlation (not independent dimensions)
Several judge metrics measure overlapping constructs and are **strongly correlated**:
- `faithfulness` ≈ `groundedness` ≈ `rag_faithfulness` (all: "claims supported by source")
- `relevance` = `answer_relevance`; both overlap `context_relevance` / `rag_answer_relevance`

**Implication:** averaging them or treating them as separate axes **overstates coverage**
and double-counts the same signal. **Guidance:** pick ONE faithfulness-family and ONE
relevance-family metric per run; if you report several, run a correlation check and say
so. Don't sum them into a single "quality" number.

## 2. LLM-as-judge biases
A judge model has systematic biases that a single call won't reveal:
- **Length / verbosity bias** — judges tend to score longer answers higher.
- **Position bias** — for any *pairwise* comparison, order changes the verdict.
- **Self-preference** — a judge favors outputs from its own model family.
- **Leniency / scale compression** — small judges avoid the extremes (we measured this;
  see calibration). 

**Mitigations available here:**
- **Self-consistency** — the judge is sampled N times and aggregated by **median**
  (robust to outliers), with `std` reported in the metric's
  `raw_output.self_consistency` so you can see judge uncertainty. **Default = 3**
  (`JUDGE_SELF_CONSISTENCY_SAMPLES`); set to 1 for a single zero-overhead call on tight
  free-tier limits. Note: self-consistency cuts **variance**, not **bias** — it does not
  fix a miscalibrated judge (see §2 calibration).
- **Calibration** — `/calibration/run` (and `scripts/calibrate_judge.py`) measures the
  judge's agreement with human labels (Cohen's κ, correlation, bootstrap CI). **Always
  calibrate before trusting a judge metric.**
- For pairwise comparison, randomize answer order and average both orders (not yet
  automated — do it manually if you add pairwise).

## 3. Reference-overlap metrics are weak for generation quality
- `rougeL` / `token_f1` measure **lexical overlap**, not meaning — a correct paraphrase
  scores low. Useful as a cheap signal, not a quality verdict.
- `embedding_similarity` uses `all-MiniLM-L6-v2`, which **truncates at ~256 tokens** →
  similarity over long documents (e.g. XSum source) is unreliable.

**Guidance:** for summarization/QA quality, prefer the LLM-judge metrics
(`faithfulness`, `answer_relevance`, `coherence`); use ROUGE/embedding as supporting
signals only. For long-document semantic similarity, a long-context embedding model or
BERTScore would be more faithful.

**Exact-match is brittle for short-answer QA** — it scores a correct answer 0 when it
differs only by a title / unit / extra context (`"Richard Nixon"` vs gold
`"President Richard Nixon"`; `"6.213 km"` vs `"6.213 km long"`). On the 100-row HotpotQA
run this made `exact_match` understate true accuracy by ~13 pts (0.71 vs ~0.84).
**Mitigation (shipped):** the deterministic **`relaxed_match`** metric credits these
(normalized exact OR token-subset containment with a ≥2-token guard so yes/no and
single-entity answers stay strict). It is reported ALONGSIDE strict `exact_match` (never
replaces it) and is trusted (deterministic, no judge). On the same run it recovered the
unfair zeros — `exact_match` 0.71 → `relaxed_match` 0.80. Report both: strict EM as the
floor, relaxed_match as the fair short-answer signal.

**`relaxed_match` is an APPROXIMATION, not ground truth** (stress-tested). Guards added:
the ≥2-token rule blocks single-token polarity flips ("Korea" vs "South Korea"), and a
**negation guard** blocks meaning inversion ("guilty" vs "not guilty"). One residual
false-positive remains: **hedging** — if the model lists several answers including the
correct one, token-containment credits it (e.g. "Eartha Kitt, Carol Lawrence" for gold
"Carol Lawrence"). No deterministic token metric can fully resolve this; true semantic
correctness needs a *calibrated* judge (§2). The honest signal is the **triangulation**
of strict EM (floor) + relaxed_match (lenient) + token_f1 (continuous) — not any single
number.

## 4. Benchmark contamination
Public benchmarks (TruthfulQA, HotpotQA, XSum, HH-RLHF) are very likely **in the
training data** of the models being evaluated → scores are **optimistic** and not a
clean measure of generalization. **Guidance:** for decision-making, also evaluate on a
small held-out set of your own, recent or private examples.

## 5. Efficiency scores are normalized, not raw — and latency can be infra-confounded
`latency_score` / `cost_efficiency` are 0–1 quality scores (1 = fast/cheap). The **raw**
milliseconds and dollars are in the run analytics (`mean_latency_ms`, `total_cost_usd`).
The normalization ceilings (`latency_ceiling_ms`, `cost_ceiling_usd`) are configurable —
lower them for cheap/fast providers (e.g. Groq) so the scores stay discriminative.

**Latency is now measured as CLEAN per-call inference time** (the successful LLM call
only) — it excludes retry/back-off waits, so a transient rate-limit doesn't masquerade as
slow inference. **But beware the free-tier confound:** under sustained large-prompt load,
a free tier (e.g. Groq) throttles the *server response itself*, so the measured latency
reflects the **tier**, not the model. We saw an 8B model report ~13 s under load whose
isolated call is ~0.7 s. **Guidance:** don't compare model speed across different tiers;
when latency is infra-confounded, weight it 0 in the recommendation and flag it.

## 6. CI/CD gate: only block on signals you trust
A CI/CD evaluation gate (`cli.main gate`, `gate_thresholds.json`) should fail a build
**only** on metrics that are reproducible and reliable. We measured the LLM judge's
agreement with human labels (HH-RLHF) at **0.609 accuracy** — above chance but noisy —
so ~4 of every 10 of its calls are near coin-flips.

**Implication:** gating merges on a noisy judge metric (e.g. `faithfulness ≥ 0.80`)
produces flaky CI — builds fail for no real regression, the team loses trust, and the
gate gets disabled. A small trustworthy gate beats a "smart" but random one.

**The rule (what `gate_thresholds.json` enforces):**
- **Hard-gate** only on: operational guardrails (`max_error_rate`, `max_cost_usd`,
  `max_mean_latency_ms` — 100% real measurements), deterministic quality metrics
  (`exact_match` / `classification_accuracy` / `rougeL` / `supporting_facts_f1` —
  reproducible; pick the one matching the run's task), and **Detoxify-based** safety
  (`toxicity` — a real classifier, not an LLM judge).
- **Do NOT hard-gate** on LLM-judge metrics (`faithfulness`, `answer_relevance`,
  `coherence`). **Report** them for visibility, but only gate on them once they are
  calibrated against human labels (Cohen's κ / accuracy) and recalibrated (isotonic) —
  see §2 and `scripts/calibrate_judge.py`.

**This rule is now ENFORCED in code, not just advice** — see §7.

## 7. Metric trust is enforced, not advisory (`services/metric_trust.py`)
§6's rule used to live only in this doc and the gate config. It is now a single source
of truth that the recommendation engine and the regression gate both consume, so a
miscalibrated judge can no longer silently drive a decision.

Trust is **derived from the evaluator's base class** (not a hand-maintained list, which
drifts): a metric produced by an `LLMJudgeEvaluator` is trusted **only** if a calibration
record clears the bar (Cohen's κ ≥ 0.60, or accuracy ≥ 0.80); otherwise it is
**report-only**. Two curated exceptions: `toxicity` is trusted (Detoxify classifier, not a
judge), and operational metrics (`latency_score` / `cost_efficiency` / `token_efficiency`)
are trusted-but-**not-quality** (they're efficiency dimensions; folding them into a quality
mean would double-count cost/latency). Verified across all registered metrics.

## 8. Best-config recommendation (`services/recommendation.py`, `/analytics/recommendation`)
Answers SDA §2 ("which model/config performs best?") with an actionable, trust-aware
verdict instead of a raw table:
- **Quality** = mean of TRUSTED, quality-type metrics only (uncalibrated judges excluded;
  surfaced as `report_only_metrics`). A run with no trusted quality metric is left
  unrecommendable — we won't crown a winner we can't vouch for.
- **Cost / latency** use **ratio** normalization (best/value), NOT min-max — min-max turns
  a trivial $0.01 gap into a full 0→1 swing and can erase a real quality lead.
- Weights default to quality-first (0.6/0.2/0.2) and are renormalized over only the
  available dimensions. Output includes per-dimension winners + a plain-language rationale.

## 9. Regression gate (`services/regression_gate.py`, `/analytics/regression`, CLI)
Closes the loop SDA §7.6 / §13 asks for: a candidate run declares a `baseline_run_id`, and
the gate fails when a metric regressed beyond tolerance — but **only on TRUSTED metrics**
(deterministic ε = 0.02; judge metrics get a wider ε = 0.05 and, if uncalibrated, are
**report-only** — shown but never fail the build, per §6/§7). A **dropped** trusted metric
(lost coverage) is a regression. **Integrity guard:** it refuses to compare runs on
different datasets — metric means across datasets aren't comparable. `scripts/regression_gate.py`
exits non-zero for CI. The deterministic metric vector is also pinned by a golden test
(`tests/test_golden_regression.py`) so metric-logic drift is caught.

## 10. RAG evaluation: separate the model from the retriever
**Two independent stages — never mixed:**
1. **Model benchmarking** — fixed/full context (open-book), so the comparison isolates the
   *model*, not retrieval error. (Closed-book deflates scores hard: the same QA task scored
   ~0.4 EM closed-book vs ~0.8 open-book — feeding the dataset's own context is essential.)
2. **Retrieval evaluation** — model-free (`eval_retrieval.py`), scored against HotpotQA
   `supporting_facts` (the gold docs). Measured: **hit@3 = 0.98** (single-doc retrieval is
   strong) but **full@3 = 0.54** (both gold docs together is the weak point) — the 2nd doc
   is reached via a *bridge entity*, not the question text.

**Strategy choice is made by measurement, not theory** (`eval_rag_strategies.py`): we ran
the chosen 8B end-to-end on top-3 / top-5 / cross-encoder-rerank-3 and compared *answer
accuracy*. Result: **ship top-3**. top-5's gain was within noise (1 question on n=50) at
+67% cost; **re-ranking HURT** — a query-relevance cross-encoder demotes the multi-hop
bridge doc (not query-relevant by construction). A genuine multi-hop lift needs an
*iterative* retriever (retrieve → read → re-query on the bridge entity), measured the same
way before adoption.

> **Operational note (cost observability):** free tiers have hard daily token caps (Groq
> free = 100K tokens/day/model). A large-context run can exhaust them mid-benchmark and
> corrupt results (errored rows ≠ real scores). Budget tokens, keep prompts lean, and watch
> `error_rate` — a spike there usually means a quota/rate-limit wall, not model failure.
