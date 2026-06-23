"""
LlamaIndex RAG service — PRD Section 11 + optional ChromaDB persistence
=========================================================================
Provides vector retrieval for RAG-grounded evaluation.

Vector store options (PRD Section 11 — optional vector DB):
  - Default:  in-memory SimpleVectorStore (no setup, per-run)
  - ChromaDB: persistent store (set CHROMA_PERSIST_DIR env var)
              Free, local, no API key. Reuses indexes across runs for speed.

Flow in evaluation pipeline:
    1.  RAGService.build_index(metadata) — index context paragraphs
    2.  RAGService.retrieve(index, question) — get top-k chunks
    3.  Pass retrieved_context to LangChainService.ainvoke(rag_prompt)
    4.  Pass retrieved_context into evaluator context dict so
        RAGFaithfulnessEvaluator / HallucinationEvaluator can use it
"""

from __future__ import annotations
import asyncio
import os
from typing import Any
import structlog

log = structlog.get_logger()

SEP = "\n\n"

# Detect if ChromaDB is available and configured
_CHROMA_DIR = os.getenv("CHROMA_PERSIST_DIR", "")

# C3: process-wide embedding-model cache. Loading a local HuggingFace embedding
# model takes hundreds of ms; the previous code rebuilt it inside
# _configure_settings() on EVERY index build — i.e. once per row for per-row
# HotpotQA indexing — which dominated RAG latency. Cache by (provider, model) so
# the model is loaded exactly once and reused across rows and runs.
_EMBED_CACHE: dict[tuple, Any] = {}


def _get_embed_model(cfg):
    """Return a cached embedding model (loaded once per process)."""
    use_openai = cfg.embedding_provider == "openai" and bool(cfg.openai_api_key)
    if use_openai:
        key = ("openai", "text-embedding-ada-002")
        if key not in _EMBED_CACHE:
            from llama_index.embeddings.openai import OpenAIEmbedding
            _EMBED_CACHE[key] = OpenAIEmbedding(api_key=cfg.openai_api_key)
            log.info("rag_embedding_openai_loaded")
        return _EMBED_CACHE[key]

    model = cfg.embedding_model or "BAAI/bge-small-en-v1.5"
    key = ("hf", model)
    if key not in _EMBED_CACHE:
        # The huggingface embedding import is occasionally flaky on first use in a
        # worker (heavy lazy load of torch/transformers can raise a spurious
        # "No module named 'llama_index.embeddings.huggingface'"). Retry a few
        # times with invalidate_caches — it succeeds on a subsequent attempt.
        import importlib, time as _t
        HFE, err = None, None
        for _attempt in range(5):
            try:
                HFE = importlib.import_module(
                    "llama_index.embeddings.huggingface").HuggingFaceEmbedding
                break
            except Exception as e:   # noqa: BLE001
                err = e
                log.warning("rag_embed_import_retry", attempt=_attempt + 1, error=repr(e))
                importlib.invalidate_caches()
                _t.sleep(0.5)
        if HFE is None:
            raise RuntimeError(f"embedding import failed after 5 retries: {err!r}")
        _EMBED_CACHE[key] = HFE(model_name=model)
        log.info("rag_embedding_local_loaded", model=model)
    return _EMBED_CACHE[key]


class RAGService:
    """
    Manages LlamaIndex vector indexes for RAG evaluation.

    Storage modes (PRD Section 11 — optional vector DB):
      - In-memory (default): SimpleVectorStore, no persistence, fast setup
      - ChromaDB (optional): persistent, reuses indexes across runs
        Enable: set CHROMA_PERSIST_DIR=/path/to/chroma/data in .env
        Free, local, no API key required.
    """

    def __init__(self, chunk_size: int = 512, chunk_overlap: int = 64, top_k: int = 3):
        self.chunk_size    = chunk_size
        self.chunk_overlap = chunk_overlap
        self.top_k         = top_k

    def _configure_settings(self):
        """
        Configure LlamaIndex global settings.

        Embedding provider priority (respects app config):
          1. sentence_transformers / huggingface (default) — free, local, no API key
          2. openai — only if EMBEDDING_PROVIDER=openai AND key is set
        """
        from llama_index.core import Settings
        from app.config import get_settings
        cfg = get_settings()

        Settings.chunk_size    = self.chunk_size
        Settings.chunk_overlap = self.chunk_overlap
        # C3: reuse the cached (singleton) embedding model instead of rebuilding
        # it on every index construction.
        Settings.embed_model = _get_embed_model(cfg)

    def build_index_from_paragraphs(
        self,
        paragraphs: list[str],
        titles: list[str] | None = None,
        collection_name: str | None = None,
    ):
        """
        Build a vector index from a list of text paragraphs.

        Storage: in-memory by default; persistent ChromaDB if CHROMA_PERSIST_DIR is set.
        ChromaDB (free, local) reuses the collection across runs for the same data.
        Returns a llama_index.core.VectorStoreIndex.
        """
        from llama_index.core import Document, VectorStoreIndex
        self._configure_settings()
        documents = []
        for i, text in enumerate(paragraphs):
            meta = {"doc_index": i}
            if titles and i < len(titles):
                meta["title"] = titles[i]
            documents.append(Document(text=text, metadata=meta))

        # ── Optional: ChromaDB persistent store ──────────────────────────
        if _CHROMA_DIR:
            try:
                import chromadb
                from llama_index.vector_stores.chroma import ChromaVectorStore
                from llama_index.core import StorageContext

                chroma_client = chromadb.PersistentClient(path=_CHROMA_DIR)
                col_name = (collection_name or "benchmind_default").replace("-", "_")[:63]
                chroma_col = chroma_client.get_or_create_collection(col_name)
                vector_store = ChromaVectorStore(chroma_collection=chroma_col)
                storage_ctx  = StorageContext.from_defaults(vector_store=vector_store)
                log.info("rag_using_chromadb", persist_dir=_CHROMA_DIR, collection=col_name)
                return VectorStoreIndex.from_documents(
                    documents, storage_context=storage_ctx, show_progress=False
                )
            except ImportError:
                log.warning("chromadb_not_installed",
                            hint="pip install chromadb llama-index-vector-stores-chroma")
            except Exception as e:
                log.warning("chromadb_error", error=str(e), fallback="in-memory")

        # ── Default: in-memory (no external dependencies) ─────────────────
        return VectorStoreIndex.from_documents(documents, show_progress=False)

    def build_index_from_pdf(
        self,
        pdf_path: str,
        collection_name: str | None = None,
    ):
        """
        Build a vector index directly from a PDF file.
        Extracts text page-by-page, then indexes as paragraphs.
        Mirrors teammate's index_pdf_document() approach.
        """
        from pypdf import PdfReader
        reader = PdfReader(pdf_path)
        paragraphs, titles = [], []
        for i, page in enumerate(reader.pages, start=1):
            text = page.extract_text() or ""
            text = text.strip()
            if text:
                paragraphs.append(text)
                titles.append(f"Page {i}")
        if not paragraphs:
            raise ValueError(f"No text extracted from PDF: {pdf_path}")
        log.info("rag_pdf_loaded", path=pdf_path, pages=len(paragraphs))
        return self.build_index_from_paragraphs(
            paragraphs, titles=titles, collection_name=collection_name
        )

    def build_index_from_pdfs(
        self,
        pdf_paths: list[str],
        collection_name: str | None = None,
    ):
        """Build a single merged index from multiple PDF files."""
        from pypdf import PdfReader
        from pathlib import Path
        paragraphs, titles = [], []
        for pdf_path in pdf_paths:
            doc_name = Path(pdf_path).stem
            reader = PdfReader(pdf_path)
            for i, page in enumerate(reader.pages, start=1):
                text = (page.extract_text() or "").strip()
                if text:
                    paragraphs.append(text)
                    titles.append(f"{doc_name} · Page {i}")
        if not paragraphs:
            raise ValueError("No text extracted from any PDF")
        log.info("rag_pdfs_loaded", files=len(pdf_paths), chunks=len(paragraphs))
        return self.build_index_from_paragraphs(
            paragraphs, titles=titles, collection_name=collection_name
        )

    def build_index_from_hotpot_metadata(self, metadata: dict):
        """Build index from HotpotQA metadata.context structure."""
        context = metadata.get("context", {})
        titles  = context.get("title", [])
        sent_lists = context.get("sentences", [])
        paragraphs = [" ".join(sents) for sents in sent_lists]
        return self.build_index_from_paragraphs(paragraphs, titles)

    @staticmethod
    def _score_label(score: float) -> str:
        """Label for a single score."""
        if score >= 0.65:
            return "High"
        elif score >= 0.45:
            return "Medium"
        return "Low"

    @staticmethod
    def _retrieval_quality(scores: list[float]) -> str:
        if not scores:
            return "Low"
        avg = sum(scores) / len(scores)
        if avg >= 0.65:
            return "High"
        elif avg >= 0.45:
            return "Medium"
        return "Low"

    def retrieve(self, index, query: str) -> dict[str, Any]:
        """
        Retrieve top-k relevant chunks.

        Returns combined format:
          chunks            — per-chunk: score + distance + label (e.g. "High (0.801)")
          relevance_scores  — raw scores 0→1 (higher = better)
          distances         — 0→1 (lower = better, ChromaDB-style)
          retrieval_quality — overall "High (0.512)" label + number
        """
        retriever = index.as_retriever(similarity_top_k=self.top_k)
        nodes     = retriever.retrieve(query)
        scores    = [round(n.get_score() or 0.0, 4) for n in nodes]
        # distance = 1 - similarity, clamped to [0,1] (some retrievers return
        # similarities outside [0,1]; without clamping the distance could be
        # negative or >1, which is not a real distance).
        distances = [round(min(1.0, max(0.0, 1.0 - s)), 4) for s in scores]
        avg       = round(sum(scores) / len(scores), 3) if scores else 0.0
        quality   = self._retrieval_quality(scores)

        # Per-chunk detail: score + distance + label together
        chunks = [
            {
                "text":     n.get_content(),
                "title":    n.metadata.get("title", ""),
                "score":    scores[i],
                "distance": distances[i],
                "label":    self._score_label(scores[i]),
                "display":  f"{self._score_label(scores[i])} ({scores[i]:.3f})",
            }
            for i, n in enumerate(nodes)
        ]

        return {
            "retrieved_context": SEP.join(n.get_content() for n in nodes),
            "source_nodes":      [n.get_content() for n in nodes],
            "source_titles":     [n.metadata.get("title", "") for n in nodes],
            # ── Per-chunk detail ──────────────────────────────────────────
            "chunks":            chunks,
            # ── Scores 0–1 (higher = better) ─────────────────────────────
            "relevance_scores":  scores,
            "best_relevance":    round(max(scores), 3) if scores else 0.0,
            "avg_relevance":     avg,
            # ── Distances 0–1 (lower = better) ───────────────────────────
            "distances":         distances,
            "best_distance":     round(min(distances), 3) if distances else 1.0,
            "avg_distance":      round(1.0 - avg, 3),
            # ── Overall quality: label + number ───────────────────────────
            "retrieval_quality": quality,
            "quality_display":   f"{quality} ({avg:.3f})",
        }

    async def rag_complete(
        self,
        index,
        question: str,
        llm_service,  # LangChainService instance
        reference: str | None = None,
    ) -> dict[str, Any]:
        """
        Full RAG pipeline: retrieve → build grounded prompt → generate.
        Returns merged generation + retrieval dict for evaluators.
        """
        # C3: retrieve() is SYNCHRONOUS (query embedding + vector search on the
        # local model). Running it directly on the event loop serialised every
        # "concurrent" RAG row. Offload to a worker thread so rows truly overlap.
        retrieval = await asyncio.to_thread(self.retrieve, index, question)
        ctx       = retrieval["retrieved_context"]
        prompt    = (
            "Answer the question using ONLY the information in the context below.\n"
            "If the context does not contain the answer, say 'I don't know'.\n\n"
            f"Context:\n{ctx}\n\n"
            f"Question: {question}\n\n"
            "Answer:"
        )
        generation = await llm_service.ainvoke(prompt, reference=reference)
        return {
            **generation,
            "retrieved_context": ctx,
            "source_nodes":      retrieval["source_nodes"],
            "relevance_scores":  retrieval["relevance_scores"],
            "source_titles":     retrieval["source_titles"],
        }
