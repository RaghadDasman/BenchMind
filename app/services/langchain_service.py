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
from tenacity import retry, stop_after_attempt, wait_exponential

log = structlog.get_logger()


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
        # Use provider="mock" or model_name="mock" for $0 evaluation.
        # Returns expected_output as prediction — all deterministic metrics
        # (ROUGE, exact_match, token_f1) produce REAL scores at zero cost.
        if provider == LLMProvider.mock or self.cfg.model_name == "mock":
            return None   # handled in ainvoke()

        if provider == LLMProvider.groq:
            # Groq: free tier (14,400 req/day) — OpenAI-compatible endpoint
            from langchain_openai import ChatOpenAI
            from app.config import get_settings as _gs
            groq_key = api_key or os.getenv("GROQ_API_KEY", "") or _gs().groq_api_key
            kwargs = {
                "model": self.cfg.model_name,
                "api_key": api_key or os.getenv("OPENAI_API_KEY", ""),
                "temperature": _temp,
                "max_tokens": extra.get("max_tokens", 1024),
            }

            if _repro["seed_applied"] is not None:
                kwargs["seed"] = _repro["seed_applied"]

            return ChatOpenAI(**kwargs)

        if provider == LLMProvider.openai:
            from langchain_openai import ChatOpenAI
            return ChatOpenAI(
                model=self.cfg.model_name,
                api_key=api_key or os.getenv("OPENAI_API_KEY", ""),
                temperature=_temp,
                max_tokens=extra.get("max_tokens", 1024),
                seed=_repro["seed_applied"],
            )
        elif provider == LLMProvider.anthropic:
            from langchain_anthropic import ChatAnthropic
            return ChatAnthropic(
                model=self.cfg.model_name,
                api_key=api_key or os.getenv("ANTHROPIC_API_KEY", ""),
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
    @retry(stop=stop_after_attempt(3), wait=wait_exponential(min=2, max=30))
    async def ainvoke(self, prompt: str) -> dict[str, Any]:
        """
        Invoke the LLM and return a normalized response dict.
        Normalized response dict consumed by the evaluation pipeline.
        """
        from langchain_core.messages import HumanMessage
        llm = self._get_llm()

        # Mock provider: zero-cost dry-run — returns a static placeholder so
        # the pipeline completes and deterministic metrics get real data via
        # the expected_output field (set by the caller's eval context).
        if llm is None:
            return {
                "content":       "[MOCK]",
                "input_tokens":  0,
                "output_tokens": 0,
                "latency_ms":    0,
                "model":         "mock",
                "error":         False,
                "error_message": None,
            }

        t0   = time.monotonic()
        try:
            result    = await llm.ainvoke([HumanMessage(content=prompt)])
            latency   = int((time.monotonic() - t0) * 1000)
            usage     = getattr(result, "usage_metadata", None) or {}
            return {
                "content":       result.content,
                "input_tokens":  usage.get("input_tokens",  usage.get("prompt_tokens",     0)),
                "output_tokens": usage.get("output_tokens", usage.get("completion_tokens", 0)),
                "latency_ms":    latency,
                "model":         self.cfg.model_name,
                "error":         False,
                "error_message": None,
            }
        except Exception as exc:
            latency = int((time.monotonic() - t0) * 1000)
            log.exception(
                "langchain_invoke_failed",
                error=str(exc),
                error_type=type(exc).__name__,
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
