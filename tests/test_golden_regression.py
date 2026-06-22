"""
Golden regression gate for the metrics engine (the open item from the pipeline
audit — see [[project-pipeline-integrity-audit]]).

WHY THIS EXISTS
---------------
Nothing else pins the *output* of the deterministic metrics. A well-meaning
"cleanup" of _normalize(), _token_f1(), the ROUGE config, or a dependency bump
could silently shift every score — and every benchmark built on them — with no
test going red. That is exactly the "change degrades results silently" risk the
PRD §13 (proper experimental design) warns about.

HOW
---
A FIXED canary slice of (prediction, reference) pairs is scored by the
deterministic evaluators and the aggregate vector is asserted against a frozen
GOLDEN snapshot within a tight tolerance. Deterministic only — no LLM, no DB, no
network — so it is reproducible bit-for-bit and runs in milliseconds.

IF THIS TEST FAILS: a metric's numeric behaviour changed. Either the change is a
bug (fix it) or it is intentional (re-derive and update GOLDEN in the same commit
so the new baseline is reviewed, never drifts in unnoticed).
"""
import asyncio

import pytest

from app.evaluators.registry import (
    ExactMatchEvaluator, TokenF1Evaluator, RougeEvaluator,
)

# Frozen canary: a mix of exact / partial / wrong so the vector is non-trivial
# and a logic change actually moves it. Do NOT edit casually — see module docstring.
CANARY: list[tuple[str, str]] = [
    ("Paris",                              "Paris"),                    # exact
    ("The capital of France is Paris.",    "Paris"),                    # partial recall
    ("London",                             "Paris"),                    # wrong
    ("alpha beta gamma delta",             "alpha beta gamma epsilon"), # 3/4 overlap
    ("The quick brown fox",                "A quick brown fox jumps"),  # partial both ways
]

# Frozen expected aggregate (mean over the canary, None excluded). Re-derive with
# scripts intent in the docstring if a metric is INTENTIONALLY changed.
GOLDEN = {
    "exact_match": 0.200000,
    "token_f1":    0.540476,
    "rougeL":      0.540476,
}

TOLERANCE = 1e-4


async def _aggregate() -> dict[str, float]:
    evaluators = [ExactMatchEvaluator(), TokenF1Evaluator(), RougeEvaluator("rougeL")]
    out = {}
    for ev in evaluators:
        scores = []
        for pred, ref in CANARY:
            s, _, _ = await ev.evaluate(pred, ref, {})
            if s is not None:
                scores.append(s)
        out[ev.metric_name] = sum(scores) / len(scores)
    return out


def test_golden_metric_vector_unchanged():
    agg = asyncio.run(_aggregate())
    assert set(agg) == set(GOLDEN), "metric set changed — update GOLDEN deliberately"
    for name, golden in GOLDEN.items():
        assert abs(agg[name] - golden) < TOLERANCE, (
            f"REGRESSION: {name} = {agg[name]:.6f}, golden = {golden:.6f}. "
            f"A metric's numeric behaviour changed — fix the bug or re-derive GOLDEN."
        )


def test_golden_is_reproducible():
    # Same inputs → identical output across runs (no hidden nondeterminism).
    assert asyncio.run(_aggregate()) == asyncio.run(_aggregate())
