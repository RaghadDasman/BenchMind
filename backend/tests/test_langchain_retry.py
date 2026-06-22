"""C1 — proves the LLM retry is REAL (was dead: the old code swallowed the
exception before tenacity could see it, so @retry never fired)."""
import asyncio
import types

import pytest

from app.services.langchain_service import LangChainService, _is_transient


class _Resp:
    def __init__(self, content, status):
        self.content = content
        self.usage_metadata = {"input_tokens": 1, "output_tokens": 2}


class _FlakyLLM:
    """Raises a transient error `fail_times` times, then succeeds."""
    def __init__(self, fail_times, exc):
        self.calls = 0
        self.fail_times = fail_times
        self.exc = exc

    async def ainvoke(self, _messages):
        self.calls += 1
        if self.calls <= self.fail_times:
            raise self.exc
        return types.SimpleNamespace(content="ok", usage_metadata={"input_tokens": 1, "output_tokens": 2})


def _svc(llm):
    cfg = types.SimpleNamespace(provider=types.SimpleNamespace(value="groq"),
                                model_name="llama-3.1-8b-instant", api_key_ref=None)
    s = LangChainService(cfg)
    s._llm = llm          # bypass the real factory
    return s


@pytest.fixture(autouse=True)
def _no_real_sleep(monkeypatch):
    # Skip the exponential backoff waits so the test is instant.
    async def _instant(*_a, **_k):
        return None
    monkeypatch.setattr(asyncio, "sleep", _instant)


# ── classification ────────────────────────────────────────────────────────────

def test_transient_markers():
    assert _is_transient(Exception("Error code: 429 rate limit reached"))
    assert _is_transient(Exception("Connection timeout"))
    assert not _is_transient(Exception("invalid api key"))
    assert not _is_transient(Exception("model_not_found"))


# ── retry behaviour ───────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_retries_then_succeeds_on_transient():
    llm = _FlakyLLM(fail_times=2, exc=Exception("429 Too Many Requests"))
    out = await _svc(llm).ainvoke("hi")
    assert out["error"] is False and out["content"] == "ok"
    assert llm.calls == 3                       # 2 failures + 1 success = real retries

@pytest.mark.asyncio
async def test_gives_up_after_three_transient_attempts():
    llm = _FlakyLLM(fail_times=99, exc=Exception("503 service unavailable"))
    out = await _svc(llm).ainvoke("hi")
    assert out["error"] is True and "503" in out["error_message"]
    assert llm.calls == 3                       # capped at stop_after_attempt(3)

@pytest.mark.asyncio
async def test_permanent_error_not_retried():
    llm = _FlakyLLM(fail_times=99, exc=Exception("invalid api key"))
    out = await _svc(llm).ainvoke("hi")
    assert out["error"] is True
    assert llm.calls == 1                       # permanent → fail fast, no wasted retries

@pytest.mark.asyncio
async def test_latency_recorded_on_success():
    llm = _FlakyLLM(fail_times=0, exc=Exception("x"))
    out = await _svc(llm).ainvoke("hi")
    assert out["error"] is False and "latency_ms" in out
