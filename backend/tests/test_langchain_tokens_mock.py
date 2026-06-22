"""C5 (token fallback) + C6 (mock echoes reference) for the LLM service."""
import types

import pytest

from app.services.langchain_service import LangChainService, _estimate_tokens


# ── C5: token estimation fallback ─────────────────────────────────────────────

def test_estimate_tokens_nonzero_for_text():
    assert _estimate_tokens("hello world this is a sentence") > 0
    assert _estimate_tokens("") == 0


class _NoUsageLLM:
    """Provider that returns NO usage metadata (Ollama/HF style)."""
    async def ainvoke(self, _messages):
        return types.SimpleNamespace(content="a fairly long generated answer here",
                                     usage_metadata=None)


def _svc(llm, model_name="llama-3.1-8b-instant"):
    cfg = types.SimpleNamespace(provider=types.SimpleNamespace(value="custom"),
                                model_name=model_name, api_key_ref=None,
                                extra_params={}, seed=None, base_url=None)
    s = LangChainService(cfg)
    s._llm = llm
    return s


@pytest.mark.asyncio
async def test_tokens_estimated_when_provider_omits_usage():
    out = await _svc(_NoUsageLLM()).ainvoke("count my tokens please")
    assert out["input_tokens"] > 0          # not a silent 0
    assert out["output_tokens"] > 0
    assert out["tokens_estimated"] is True


# ── C6: mock echoes the reference so deterministic metrics are real ───────────

@pytest.mark.asyncio
async def test_mock_echoes_reference():
    svc = _svc(None, model_name="mock")     # llm None → mock path
    out = await svc.ainvoke("anything", reference="the gold answer")
    assert out["content"] == "the gold answer"
    assert out["model"] == "mock" and out["error"] is False


@pytest.mark.asyncio
async def test_mock_without_reference_falls_back():
    out = await _svc(None, model_name="mock").ainvoke("anything")
    assert out["content"] == "[MOCK]"


@pytest.mark.asyncio
async def test_mock_reference_makes_exact_match_perfect():
    # End-to-end intent: mock prediction == reference → exact_match == 1.0
    from app.evaluators.registry import ExactMatchEvaluator
    out = await _svc(None, model_name="mock").ainvoke("q", reference="Paris")
    score, _, _ = await ExactMatchEvaluator().evaluate(out["content"], "Paris", {})
    assert score == 1.0
