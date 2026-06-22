"""
Lightweight observability tracing — PRD: Observability gap
============================================================
Provides LangSmith-style tracing without any external service or API key.
Stores traces in PostgreSQL. Free, self-hosted, no third-party dependency.

Trace captures per row:
  - LLM call timing (pre/post inference)
  - Token counts (input / output)
  - Retrieval timing for RAG (chunks retrieved, similarity scores)
  - Evaluator execution (which metrics ran, how long each took)
  - Error traces (full stacktrace if a row fails)

Usage:
  GET /api/v1/projects/{pid}/runs/{run_id}/traces
  GET /api/v1/projects/{pid}/runs/{run_id}/traces/{result_id}
"""

from __future__ import annotations
import time
from contextlib import contextmanager
from dataclasses import dataclass, field, asdict
from typing import Any
import structlog

log = structlog.get_logger()


@dataclass
class SpanTrace:
    """A single timing span within a row evaluation."""
    name: str
    start: float = field(default_factory=time.perf_counter)
    end: float = 0.0
    metadata: dict = field(default_factory=dict)

    def finish(self, **meta):
        self.end = time.perf_counter()
        self.metadata.update(meta)
        return self

    @property
    def duration_ms(self) -> float:
        return round((self.end - self.start) * 1000, 2)

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "duration_ms": self.duration_ms,
            **self.metadata,
        }


@dataclass
class RowTrace:
    """Complete trace for a single evaluation row."""
    run_id: str
    result_id: str | None = None
    row_index: int = 0
    spans: list[SpanTrace] = field(default_factory=list)
    error: str | None = None

    # Quick summary fields (filled at the end)
    total_ms: float = 0.0
    llm_ms: float = 0.0
    retrieval_ms: float = 0.0
    eval_ms: float = 0.0
    token_count: int = 0

    def add_span(self, name: str, **meta) -> SpanTrace:
        span = SpanTrace(name=name, metadata=meta)
        self.spans.append(span)
        return span

    def finalize(self):
        """Compute summary from spans."""
        self.total_ms     = sum(s.duration_ms for s in self.spans)
        self.llm_ms       = sum(s.duration_ms for s in self.spans if "llm" in s.name)
        self.retrieval_ms = sum(s.duration_ms for s in self.spans if "retriev" in s.name)
        self.eval_ms      = sum(s.duration_ms for s in self.spans if "eval" in s.name)

    def to_dict(self) -> dict:
        return {
            "run_id":       self.run_id,
            "result_id":    self.result_id,
            "row_index":    self.row_index,
            "total_ms":     self.total_ms,
            "llm_ms":       self.llm_ms,
            "retrieval_ms": self.retrieval_ms,
            "eval_ms":      self.eval_ms,
            "token_count":  self.token_count,
            "error":        self.error,
            "spans":        [s.to_dict() for s in self.spans],
        }


class RunTracer:
    """
    Collects traces for an entire evaluation run.
    Stored in EvaluationRun.run_config["traces"] to avoid a new DB table.
    """

    def __init__(self, run_id: str):
        self.run_id  = run_id
        self.traces: list[RowTrace] = []
        self._current: RowTrace | None = None

    def start_row(self, row_index: int) -> RowTrace:
        trace = RowTrace(run_id=self.run_id, row_index=row_index)
        self.traces.append(trace)
        self._current = trace
        return trace

    def current(self) -> RowTrace | None:
        return self._current

    def summary(self) -> dict:
        if not self.traces:
            return {}
        total_ms  = [t.total_ms  for t in self.traces if t.total_ms]
        llm_ms    = [t.llm_ms    for t in self.traces if t.llm_ms]
        errors    = [t for t in self.traces if t.error]
        return {
            "total_rows":      len(self.traces),
            "error_rows":      len(errors),
            "mean_total_ms":   round(sum(total_ms)/len(total_ms), 1) if total_ms else 0,
            "mean_llm_ms":     round(sum(llm_ms)/len(llm_ms), 1)    if llm_ms   else 0,
            "p95_total_ms":    round(sorted(total_ms)[int(len(total_ms)*0.95)], 1) if len(total_ms) > 1 else 0,
        }

    def to_list(self) -> list[dict]:
        return [t.to_dict() for t in self.traces]
