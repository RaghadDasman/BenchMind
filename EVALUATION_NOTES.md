# Evaluation Methodology — Known Limitations & Guidance

AI-engineering rigor (SDA §13: *proper experimental design*) means being explicit
about what the metrics can and cannot tell you. These are **design-level caveats**
(not bugs — the numbers are computed correctly) that anyone reading a BenchMind
report should keep in mind.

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
- **Self-consistency** — set `JUDGE_SELF_CONSISTENCY_SAMPLES > 1`; the judge is sampled
  N times and aggregated by **median** (robust to outliers), with `std` reported in the
  metric's `raw_output.self_consistency` so you can see judge uncertainty. Default 1
  (zero extra cost) — opt in when accuracy matters more than tokens.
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

## 4. Benchmark contamination
Public benchmarks (TruthfulQA, HotpotQA, XSum, HH-RLHF) are very likely **in the
training data** of the models being evaluated → scores are **optimistic** and not a
clean measure of generalization. **Guidance:** for decision-making, also evaluate on a
small held-out set of your own, recent or private examples.

## 5. Efficiency scores are normalized, not raw
`latency_score` / `cost_efficiency` are 0–1 quality scores (1 = fast/cheap). The **raw**
milliseconds and dollars are in the run analytics (`mean_latency_ms`, `total_cost_usd`).
The normalization ceilings (`latency_ceiling_ms`, `cost_ceiling_usd`) are configurable —
lower them for cheap/fast providers (e.g. Groq) so the scores stay discriminative.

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
