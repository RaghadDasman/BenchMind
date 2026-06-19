"""
Embedding similarity service — PRD Section 7.4 (Embedding similarity method)
==============================================================================
Provides cosine similarity over dense embeddings and exposes
EmbeddingSimilarityEvaluator for the registry.

Register in evaluators/registry.py:
    from app.services.embedding_service import EmbeddingSimilarityEvaluator
    _REGISTRY["embedding_similarity"] = EmbeddingSimilarityEvaluator

Install: pip install sentence-transformers
"""

from __future__ import annotations
from typing import Any

import numpy as np
from app.evaluators.registry import BaseEvaluator


def cosine_similarity(a: list[float], b: list[float]) -> float:
    va, vb = np.array(a, dtype=float), np.array(b, dtype=float)
    denom  = np.linalg.norm(va) * np.linalg.norm(vb)
    return float(np.dot(va, vb) / denom) if denom > 0 else 0.0


class EmbeddingService:
    """Wraps sentence-transformers for local embedding computation."""

    def __init__(self, model_name: str = "all-MiniLM-L6-v2"):
        self.model_name = model_name
        self._encoder   = None

    def _get_encoder(self):
        if self._encoder is None:
            try:
                from sentence_transformers import SentenceTransformer
                self._encoder = SentenceTransformer(self.model_name)
            except ImportError:
                raise RuntimeError(
                    "sentence-transformers not installed. "
                    "Run: pip install sentence-transformers"
                )
        return self._encoder

    def encode(self, texts: list[str]) -> list[list[float]]:
        return self._get_encoder().encode(texts, normalize_embeddings=True).tolist()

    def similarity(self, text_a: str, text_b: str) -> float:
        embs = self.encode([text_a, text_b])
        return cosine_similarity(embs[0], embs[1])


_embedding_svc = EmbeddingService()


class EmbeddingSimilarityEvaluator(BaseEvaluator):
    """
    Semantic similarity between prediction and reference.
    Uses cosine similarity over sentence-transformer embeddings.
    Score >= 0.90 = near-identical  |  < 0.50 = semantically different.
    """
    metric_name = "embedding_similarity"

    async def evaluate(
        self,
        prediction: str,
        reference:  str | None,
        context:    dict[str, Any],
    ) -> tuple[float, str | None, dict]:
        if not reference:
            return None, "not evaluable (no reference provided)", {}
        if not prediction:
            return None, "not evaluable (empty prediction)", {}
        try:
            score = round(_embedding_svc.similarity(prediction, reference), 4)
            label = (
                "near-identical"         if score >= 0.90 else
                "semantically similar"   if score >= 0.75 else
                "related"                if score >= 0.50 else
                "semantically different"
            )
            return score, f"cosine={score:.4f} — {label}", {
                "cosine_similarity": score,
                "model":             _embedding_svc.model_name,
            }
        except Exception as exc:
            return 0.0, f"embedding error: {exc}", {}
