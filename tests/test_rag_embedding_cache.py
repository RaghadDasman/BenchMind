"""C3 — the embedding model must be loaded ONCE per process, not rebuilt on
every index build (which previously happened per row for HotpotQA RAG)."""
import types

import app.services.rag_service as rag


def test_embedding_model_is_cached(monkeypatch):
    rag._EMBED_CACHE.clear()
    builds = {"n": 0}

    class _FakeHF:
        def __init__(self, model_name=None):
            builds["n"] += 1
            self.model_name = model_name

    # Patch the lazy import target so no real model downloads.
    import sys
    fake_mod = types.ModuleType("llama_index.embeddings.huggingface")
    fake_mod.HuggingFaceEmbedding = _FakeHF
    monkeypatch.setitem(sys.modules, "llama_index.embeddings.huggingface", fake_mod)

    cfg = types.SimpleNamespace(embedding_provider="huggingface",
                               openai_api_key=None, embedding_model="BAAI/bge-small-en-v1.5")

    m1 = rag._get_embed_model(cfg)
    m2 = rag._get_embed_model(cfg)
    m3 = rag._get_embed_model(cfg)

    assert m1 is m2 is m3            # same cached instance
    assert builds["n"] == 1          # constructed exactly once across 3 calls


def test_retrieve_is_offloaded_to_thread():
    # rag_complete must await asyncio.to_thread(self.retrieve, ...) so the
    # synchronous vector search never blocks the event loop.
    import inspect
    src = inspect.getsource(rag.RAGService.rag_complete)
    assert "asyncio.to_thread(self.retrieve" in src
