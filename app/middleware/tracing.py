"""
Observability / Request tracing middleware — PRD Section 9 Advanced
====================================================================
LangSmith-style request tracing without external dependencies.

Adds per-request correlation IDs and structured logging so every
API call, evaluation row, and LLM invocation is traceable.

Usage: mounted automatically in app/main.py
"""
from __future__ import annotations
import time
import uuid
from contextvars import ContextVar

import structlog
from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware

log = structlog.get_logger()

# Context var: current request gets its trace_id injected everywhere
_trace_id: ContextVar[str] = ContextVar("trace_id", default="")


def get_trace_id() -> str:
    return _trace_id.get()


class TracingMiddleware(BaseHTTPMiddleware):
    """
    Attaches a unique X-Trace-ID to every request and logs:
      - Incoming method + path
      - Response status + latency (ms)
      - Any unhandled exceptions with full context

    The trace_id is injected into structlog via contextvars so it
    appears in every log line emitted during that request lifecycle.
    """

    SKIP_PATHS = {"/health", "/api/v1/docs", "/api/v1/redoc", "/api/v1/openapi.json"}

    async def dispatch(self, request: Request, call_next) -> Response:
        # Skip noisy health/docs paths
        if request.url.path in self.SKIP_PATHS:
            return await call_next(request)

        trace_id = str(uuid.uuid4())[:16]
        token = _trace_id.set(trace_id)
        t0 = time.perf_counter()

        structlog.contextvars.bind_contextvars(trace_id=trace_id)

        try:
            response = await call_next(request)
            latency_ms = int((time.perf_counter() - t0) * 1000)
            try:
                log.info(
                    "http_request",
                    method=request.method,
                    path=request.url.path,
                    status=response.status_code,
                    latency_ms=latency_ms,
                )
            except Exception:
                pass
            response.headers["X-Trace-ID"] = trace_id
            return response
        except Exception as exc:
            latency_ms = int((time.perf_counter() - t0) * 1000)
            try:
                log.error(
                    "http_error",
                    method=request.method,
                    path=request.url.path,
                    error=repr(exc)[:200],
                    latency_ms=latency_ms,
                )
            except Exception:
                pass
            raise
        finally:
            structlog.contextvars.unbind_contextvars("trace_id")
            _trace_id.reset(token)
