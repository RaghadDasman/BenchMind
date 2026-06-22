"""
LangChain LLM service
======================
Generation layer for the evaluation pipeline, built on LangChain ChatModels.

Why:  PRD Section 11 mandates LangChain as a CORE library.
      LangChain provides: prompt templates, chain execution, streaming,
      token counting, and unified model switching across providers.

Used by: app/workers/tasks.py (the Celery evaluation pipeline). For
         RAG-enabled model configs it is driven by app/services/rag_service.py.
"""

from __future__ import annotations
import os
import time
from typing import Any

import structlog
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception

log = structlog.get_logger()


# Markers of a TRANSIENT failure worth retrying (rate-limit / overload / network
# / 5xx). A permanent failure (bad key, 400, model-not-found) is NOT retried —
# retrying it just burns the rate-limit budget and delays the inevitable error.
_TRANSIENT_MARKERS = (
    "rate limit", "ratelimit", "429", "too many requests", "overloaded",
    "timeout", "timed out", "connection", "connect error", "reset by peer",
    "temporarily", "service unavailable", "500", "502", "503", "504",
)


def _is_transient(exc: BaseException) -> bool:
    """True if the exception looks retryable. Errs toward NOT retrying so a
    permanent error surfaces immediately rather than after 3 doomed attempts."""
    status = getattr(getattr(exc, "response", None), "status_code", None)
    if status in (408, 429, 500, 502, 503, 504):
        return True
    msg = str(exc).lower()
    return any(m in msg for m in _TRANSIENT_MARKERS)


def _estimate_tokens(text: str) -> int:
    """C5: best-effort token count when the provider returns no usage metadata
    (Ollama / HuggingFace / custom endpoints). Uses tiktoken's cl100k_base when
    available, else a ~4-chars-per-token heuristic. Approximate but FAR better
    than silently recording 0 tokens → $0 cost."""
    if not text:
        return 0
    try:
        import tiktoken
        return len(tiktoken.get_encoding("cl100k_base").encode(text))
    except Exception:
        return max(1, len(text) // 4)


class LangChainService:
    """
    Unified LangChain wrapper for all LLM providers.
    Returns a normalized response dict consumed by the evaluation pipeline.
    """

    def __init__(self, model_cfg):
        self.cfg = model_cfg
        self._llm = None

    # ── Model factory ──────────────────────────────────────────────────
    def _build_llm(self):
        from app.models import LLMProvider
        provider = self.cfg.provider
        extra    = self.cfg.extra_params or {}
        api_key  = os.getenv(self.cfg.api_key_ref or "", "")

        # ── PRD §7.3 Reproducibility: provider-aware plan ───────────────
        # OpenAI / Groq / Ollama accept `seed`. Anthropic / HuggingFace do not,
        # so when a seed is requested we force temperature=0 (best-effort
        # determinism) and record the honest guarantee. See services/reproducibility.
        from app.services.reproducibility import plan as _repro_plan
        seed = getattr(self.cfg, "seed", None)
        _repro = _repro_plan(
            provider.value if hasattr(provider, "value") else str(provider),
            seed,
            extra.get("temperature", 0.0),
        )
        self.repro = _repro  # exposed so the run snapshot can record the guarantee
        seed_kwargs = {"seed": _repro["seed_applied"]} if _repro["seed_applied"] is not None else {}
        _temp = _repro["effective_temperature"]

        # ── Zero-cost mock provider (dry-run benchmarking) ─────────────
        # Use provider="mock" or model_name="mock" for $0 evaluation. ainvoke()
        # echoes the caller-supplied `reference` (the gold answer) as the
        # prediction, so the deterministic metrics (ROUGE / exact_match /
        # token_f1) compute REAL scores at zero cost. See ainvoke() (C6).
        if provider == LLMProvider.mock or self.cfg.model_name == "mock":
            return None   # handled in ainvoke()

        if provider == LLMProvider.groq:
            # Groq: free tier (14,400 req/day) — OpenAI-compatible endpoint
            from langchain_openai import ChatOpenAI
            from app.config import get_settings as _gs
            groq_key = api_key or os.getenv("GROQ_API_KEY", "") or _gs().groq_api_key
            kwargs = {
                "model": self.cfg.model_name,
                "api_key": groq_key,                              # مفتاح Groq (لا OpenAI)
                "base_url": "https://api.groq.com/openai/v1",     # نقطة Groq المتوافقة مع OpenAI
                "temperature": _temp,
                "max_tokens": extra.get("max_tokens", 1024),
            }

            if _repro["seed_applied"] is not None:
                kwargs["seed"] = _repro["seed_applied"]

            return ChatOpenAI(**kwargs)

        if provider == LLMProvider.openai:
            from langchain_openai import ChatOpenAI
            from app.config import get_settings as _gs
            # Fall back to settings (.env) like the Groq branch — pydantic reads
            # .env into Settings, NOT os.environ, so os.getenv alone misses it.
            return ChatOpenAI(
                model=self.cfg.model_name,
                api_key=api_key or os.getenv("OPENAI_API_KEY", "") or _gs().openai_api_key,
                temperature=_temp,
                max_tokens=extra.get("max_tokens", 1024),
                seed=_repro["seed_applied"],
            )
        elif provider == LLMProvider.anthropic:
            from langchain_anthropic import ChatAnthropic
            from app.config import get_settings as _gs
            return ChatAnthropic(
                model=self.cfg.model_name,
                api_key=api_key or os.getenv("ANTHROPIC_API_KEY", "") or _gs().anthropic_api_key,
                temperature=_temp,
                max_tokens=extra.get("max_tokens", 1024),
            )
        elif provider == LLMProvider.huggingface:
            from langchain_community.llms import HuggingFaceHub
            return HuggingFaceHub(
                repo_id=self.cfg.model_name,
                huggingfacehub_api_token=api_key or os.getenv("HUGGINGFACEHUB_API_TOKEN", ""),
                model_kwargs=extra,
            )
        else:
            # Custom / Ollama via OpenAI-compatible endpoint
            from langchain_openai import ChatOpenAI
            return ChatOpenAI(
                model=self.cfg.model_name,
                api_key=api_key or "ollama",
                base_url=self.cfg.base_url or "http://localhost:11434/v1",
                temperature=_temp,
                seed=_repro["seed_applied"],
            )

    def _get_llm(self):
        if self._llm is None:
            self._llm = self._build_llm()
        return self._llm

    # ── Core completion ────────────────────────────────────────────────
    @retry(
        reraise=True,                                   # surface the real error after retries
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=20),
        retry=retry_if_exception(_is_transient),        # ONLY retry transient failures
    )
    async def _ainvoke_once(self, prompt: str) -> dict[str, Any]:
        """One LLM call. RAISES on failure so tenacity (above) can actually retry
        transient errors — the previous design caught here and returned an error
        dict, which made the @retry a no-op (tenacity never saw an exception)."""
        from langchain_core.messages import HumanMessage
        llm = self._get_llm()
        # Measure the SUCCESSFUL call alone — inside the retry, so backoff sleeps
        # and failed attempts are NOT counted. (Bug fix: the outer wrapper timed
        # the whole retry loop, re-contaminating the C4 "clean inference" metric.)
        _c0 = time.monotonic()
        result = await llm.ainvoke([HumanMessage(content=prompt)])
        call_latency_ms = int((time.monotonic() - _c0) * 1000)
        usage  = getattr(result, "usage_metadata", None) or {}
        in_tok  = usage.get("input_tokens",  usage.get("prompt_tokens",     0)) or 0
        out_tok = usage.get("output_tokens", usage.get("completion_tokens", 0)) or 0
        # C5: provider gave no usage → estimate locally so cost isn't a silent $0.
        tokens_estimated = False
        if in_tok == 0:
            in_tok = _estimate_tokens(prompt)
            tokens_estimated = True
        if out_tok == 0:
            out_tok = _estimate_tokens(result.content or "")
            tokens_estimated = True
        return {
            "content":          result.content,
            "input_tokens":     in_tok,
            "output_tokens":    out_tok,
            "tokens_estimated": tokens_estimated,
            "call_latency_ms":  call_latency_ms,   # successful call only (no backoff)
            "model":            self.cfg.model_name,
            "error":            False,
            "error_message":    None,
        }

    async def ainvoke(self, prompt: str, reference: str | None = None) -> dict[str, Any]:
        """
        Invoke the LLM and return a normalized response dict. Transient failures
        (429 / 5xx / network) are retried with exponential backoff via
        `_ainvoke_once`; only a final, exhausted or permanent failure is recorded
        as an error row.

        `reference` is used ONLY by the mock provider (C6): a zero-cost dry-run
        echoes the gold answer so the deterministic metrics (ROUGE / exact_match /
        token_f1) score a real 1.0 and the whole metric path is exercised. Without
        it the old mock returned "[MOCK]" → every deterministic metric ≈ 0, so the
        dry-run validated nothing despite the docstring claiming otherwise.
        """
        llm = self._get_llm()

        if llm is None:
            return {
                "content":       reference if reference is not None else "[MOCK]",
                "input_tokens":  0,
                "output_tokens": 0,
                "latency_ms":    0,
                "model":         "mock",
                "error":         False,
                "error_message": None,
            }

        t0 = time.monotonic()
        try:
            out = await self._ainvoke_once(prompt)
            # latency_ms = CLEAN inference time (the successful call only). wall_ms
            # = end-to-end incl. retries/backoff, kept for observability.
            out["wall_ms"] = int((time.monotonic() - t0) * 1000)
            out["latency_ms"] = out.get("call_latency_ms", out["wall_ms"])
            return out
        except Exception as exc:
            latency = int((time.monotonic() - t0) * 1000)
            log.exception(
                "langchain_invoke_failed",
                error=str(exc),
                error_type=type(exc).__name__,
                transient=_is_transient(exc),
                model=self.cfg.model_name,
                provider=getattr(self.cfg.provider, "value", str(self.cfg.provider)),
                api_key_ref=getattr(self.cfg, "api_key_ref", None),
            )
            return {
                "content":       None,
                "input_tokens":  0,
                "output_tokens": 0,
                "latency_ms":    latency,
                "model":         self.cfg.model_name,
                "error":         True,
                "error_message": str(exc),
            }

    # ── Prompt template chain ──────────────────────────────────────────
    async def invoke_chain(
        self,
        template: str,
        variables: dict[str, str],
    ) -> dict[str, Any]:
        """
        Execute a LangChain prompt template chain.
        Template uses {variable} syntax (LangChain standard).

        Example:
            result = await svc.invoke_chain(
                "Summarize: {document}\nSummary:",
                {"document": row.input}
            )
        """
        from langchain_core.prompts import ChatPromptTemplate
        from langchain_core.output_parsers import StrOutputParser
        prompt = ChatPromptTemplate.from_template(template)
        chain  = prompt | self._get_llm() | StrOutputParser()
        t0     = time.monotonic()
        output = await chain.ainvoke(variables)
        return {
            "content":    output,
            "latency_ms": int((time.monotonic() - t0) * 1000),
            "error":      False,
        }
