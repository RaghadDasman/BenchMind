"""
BERTScore evaluator — semantic generation-quality metric (addresses the ROUGE /
MiniLM weakness for summarization & QA).

ROUGE measures lexical overlap (a correct paraphrase scores low) and MiniLM
cosine truncates ~256 tokens. BERTScore matches contextual token embeddings
between candidate and reference, so it rewards meaning-preserving rewrites and
handles longer text better.

Returns the BERTScore F1 (0–1). Heavy model is lazily loaded on first use and
run in a thread pool; if the lib/model is unavailable it degrades gracefully
(returns 0.0 with a clear reason) instead of crashing the run.
"""
from __future__ import annotations

import structlog
from app.evaluators.registry import BaseEvaluator

log = structlog.get_logger()

# Lighter than the roberta-large default (~1.4GB) so it runs on modest machines.
_BERTSCORE_MODEL = "distilbert-base-uncased"


class BERTScoreEvaluator(BaseEvaluator):
    metric_name = "bertscore"

    async def evaluate(self, prediction, reference, context):
        if not reference:
            return None, "not evaluable (no reference provided)", {}
        if not prediction:
            return None, "not evaluable (empty prediction)", {}

        import asyncio
        from functools import partial

        def _run(cand: str, ref: str) -> dict:
            from bert_score import score as bert_score_fn
            P, R, F1 = bert_score_fn(
                [cand], [ref], model_type=_BERTSCORE_MODEL,
                lang="en", rescale_with_baseline=False, verbose=False,
            )
            return {"precision": float(P[0]), "recall": float(R[0]), "f1": float(F1[0])}

        try:
            loop = asyncio.get_event_loop()
            res = await loop.run_in_executor(None, partial(_run, prediction, reference))
        except ImportError:
            log.warning("bertscore_not_installed")
            return None, "bert-score not installed (not evaluable)", {}
        except Exception as exc:
            log.warning("bertscore_failed", error=str(exc))
            return None, f"bertscore error (not evaluable): {exc}", {}

        f1 = round(max(0.0, min(1.0, res["f1"])), 4)
        return f1, f"BERTScore F1={f1:.4f}", {
            "model": _BERTSCORE_MODEL,
            "precision": round(res["precision"], 4),
            "recall": round(res["recall"], 4),
            "f1": f1,
        }
