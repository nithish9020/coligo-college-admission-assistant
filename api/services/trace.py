"""Request-scoped pipeline trace used for the `/chat` debug object and evaluation.

A `PipelineTrace` is placed in a ContextVar at the start of `handle_rag_query`.
Deep code (embedding, LLM calls, tools, retrieval, verifier) records into it via
`current_trace()` without any change to function signatures. When no trace is
active every helper is a no-op, so production code paths behave exactly as before.

ContextVars are copied into asyncio tasks and `asyncio.to_thread`, but the copy
refers to the *same* trace object, so mutations made inside LangGraph nodes and
worker threads are visible to the caller.
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any

TIMING_KEYS = ("rewrite", "embed", "retrieve", "tools", "generate", "verify", "total")
TOOL_OUTPUT_PREVIEW_CHARS = 500


@dataclass
class PipelineTrace:
    pipeline: str
    path: str | None = None
    model_used: str | None = None
    llm_calls: int = 0
    llm_tokens: int = 0
    tools_called: list[dict[str, Any]] = field(default_factory=list)
    retrieval_mode: str | None = None
    chunk_ids: list[int] = field(default_factory=list)
    chunk_indexes: list[int] = field(default_factory=list)
    scores: list[float] = field(default_factory=list)
    rewritten_query: str | None = None
    verifier_enabled: bool = False
    ungrounded_numbers: list[str] = field(default_factory=list)
    verifier_action: str | None = None
    timings_ms: dict[str, float] = field(
        default_factory=lambda: dict.fromkeys(TIMING_KEYS, 0.0)
    )
    error: str | None = None
    # LLM failures the app handled itself (fallback text, raw query, ...).
    llm_errors: list[str] = field(default_factory=list)
    # What the web chat draws below the answer, by kind (see web cards.tsx).
    cards: dict[str, Any] = field(default_factory=dict)

    def add_time(self, stage: str, ms: float) -> None:
        self.timings_ms[stage] = round(self.timings_ms.get(stage, 0.0) + ms, 2)

    def to_dict(self) -> dict[str, Any]:
        return {
            "pipeline": self.pipeline,
            "path": self.path,
            "model_used": self.model_used,
            "llm_calls": self.llm_calls,
            "llm_tokens": self.llm_tokens,
            "tools_called": self.tools_called,
            "retrieval": {
                "mode": self.retrieval_mode,
                "chunk_ids": self.chunk_ids,
                "chunk_indexes": self.chunk_indexes,
                "scores": self.scores,
            },
            "rewritten_query": self.rewritten_query,
            "verifier": {
                "enabled": self.verifier_enabled,
                "ungrounded_numbers": self.ungrounded_numbers,
                "action": self.verifier_action,
            },
            "timings_ms": dict(self.timings_ms),
            "error": self.error,
            "llm_errors": self.llm_errors,
        }


_CURRENT: ContextVar[PipelineTrace | None] = ContextVar("pipeline_trace", default=None)


def current_trace() -> PipelineTrace | None:
    return _CURRENT.get()


def start_trace(pipeline: str) -> tuple[PipelineTrace, Any]:
    """Install a fresh trace; returns (trace, token) — pass token to `end_trace`."""
    trace = PipelineTrace(pipeline=pipeline)
    token = _CURRENT.set(trace)
    return trace, token


def end_trace(token: Any) -> None:
    _CURRENT.reset(token)


@contextmanager
def timed(stage: str) -> Iterator[None]:
    """Add elapsed wall time (ms) to `stage` of the active trace, if any."""
    start = time.perf_counter()
    try:
        yield
    finally:
        trace = _CURRENT.get()
        if trace is not None:
            trace.add_time(stage, (time.perf_counter() - start) * 1000)


def record_llm_call(model: str | None, tokens: int | None = None) -> None:
    trace = _CURRENT.get()
    if trace is None:
        return
    trace.llm_calls += 1
    if tokens:
        trace.llm_tokens += int(tokens)
    if model:
        trace.model_used = model


def record_llm_error(stage: str, error: Exception) -> None:
    """Note an LLM failure that is swallowed by a fallback at `stage`."""
    trace = _CURRENT.get()
    if trace is not None:
        trace.llm_errors.append(f"{stage}: {str(error)[:300]}")


def add_card(kind: str, data: dict[str, Any]) -> None:
    """Show a card with this answer. A later card of the same kind replaces it."""
    trace = _CURRENT.get()
    if trace is not None:
        trace.cards[kind] = data


def record_tool_call(name: str, args: Any, output: Any) -> None:
    trace = _CURRENT.get()
    if trace is None:
        return
    trace.tools_called.append(
        {
            "name": name,
            "args": args,
            "output_preview": str(output)[:TOOL_OUTPUT_PREVIEW_CHARS],
        }
    )


def record_chunks(
    mode: str,
    chunk_ids: list[int],
    chunk_indexes: list[int],
    scores: list[float] | None = None,
) -> None:
    trace = _CURRENT.get()
    if trace is None:
        return
    trace.retrieval_mode = mode
    trace.chunk_ids.extend(chunk_ids)
    trace.chunk_indexes.extend(chunk_indexes)
    if scores:
        trace.scores.extend(round(float(s), 6) for s in scores)
