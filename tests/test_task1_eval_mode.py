"""Task 1: evaluation mode, pipeline switch, LLM fallback flag and debug trace."""

import asyncio

import pytest
from fastapi.testclient import TestClient

from api.core.config import Settings, settings
from api.services import llm_service, rag_service
from api.services.trace import (
    PipelineTrace,
    current_trace,
    end_trace,
    record_chunks,
    record_llm_call,
    record_tool_call,
    start_trace,
    timed,
)


class _FakeDB:
    async def rollback(self):
        return None


# ── PIPELINE / USE_LANGGRAPH resolution ──────────────────────────────────────


def test_active_pipeline_defaults_to_langgraph():
    assert Settings(_env_file=None).active_pipeline == "langgraph"


def test_use_langgraph_false_still_means_rag():
    assert Settings(_env_file=None, USE_LANGGRAPH=False).active_pipeline == "rag"


@pytest.mark.parametrize("value", ["langgraph", "rag", "zeroshot", " RAG "])
def test_pipeline_overrides_use_langgraph(value):
    s = Settings(_env_file=None, USE_LANGGRAPH=True, PIPELINE=value)
    assert s.active_pipeline == value.strip().lower()


def test_invalid_pipeline_rejected():
    with pytest.raises(ValueError):
        _ = Settings(_env_file=None, PIPELINE="bogus").active_pipeline


def test_production_defaults_unchanged():
    s = Settings(_env_file=None)
    assert s.EVAL_MODE is False
    assert s.LLM_FALLBACK_ENABLED is True


# ── zero-shot prompt ─────────────────────────────────────────────────────────


def test_zeroshot_template_has_no_grounding_rules():
    z = rag_service.ZEROSHOT_PROMPT_TEMPLATE
    for marker in rag_service.GROUNDING_RULE_MARKERS:
        assert marker not in z
        # every marker really is a grounding rule of the RAG prompt
        assert marker in rag_service.SYSTEM_PROMPT_TEMPLATE
    assert "{context}" not in z and "{history}" in z and "{question}" in z
    # persona, formatting and language rules are kept verbatim
    for kept in (
        "You are *Coligo*, an independent Tamil Nadu Engineering Admissions",
        "Bold: use *single asterisks*",
        "Keep responses concise: 6–10 lines max.",
        "reply warmly and naturally in Tamil/Tanglish",
        "Community categories: OC, BC, BCM, MBC, SC, SCA, ST.",
    ):
        assert kept in z and kept in rag_service.SYSTEM_PROMPT_TEMPLATE
    assert z.format(history="", question="q")


# ── trace helpers ────────────────────────────────────────────────────────────


def test_trace_helpers_are_noops_without_trace():
    assert current_trace() is None
    record_llm_call("m")
    record_tool_call("t", {}, "out")
    record_chunks("dense", [1], [0])
    with timed("generate"):
        pass


def test_trace_records_everything():
    trace, token = start_trace("rag")
    try:
        record_llm_call("model-a")
        record_llm_call(None)
        record_tool_call("search", {"q": 1}, "x" * 900)
        record_chunks("hybrid", [7, 8], [0, 3], [0.5, 0.25])
        with timed("embed"):
            pass
    finally:
        end_trace(token)
    d = trace.to_dict()
    assert d["model_used"] == "model-a" and d["llm_calls"] == 2
    assert len(d["tools_called"][0]["output_preview"]) == 500
    assert d["retrieval"] == {
        "mode": "hybrid",
        "chunk_ids": [7, 8],
        "chunk_indexes": [0, 3],
        "scores": [0.5, 0.25],
    }
    assert set(d["timings_ms"]) == {
        "rewrite",
        "embed",
        "retrieve",
        "tools",
        "generate",
        "verify",
        "total",
    }
    assert current_trace() is None


# ── handle_rag_query: error guard, EVAL_MODE, zeroshot ──────────────────────


def test_pipeline_exception_becomes_safe_reply(monkeypatch):
    async def boom(*a, **k):
        raise RuntimeError("provider down")

    monkeypatch.setattr(rag_service, "_run_pipeline", boom)
    answer, sources, trace = asyncio.run(rag_service.handle_rag_query(_FakeDB(), "hi"))
    assert answer == rag_service.SAFE_ERROR_REPLY
    assert sources == []
    assert trace.error == "RuntimeError: provider down"
    assert trace.timings_ms["total"] >= 0


def _fake_llm(monkeypatch, reply="Zero-shot answer"):
    calls = []

    async def fake(prompt):
        calls.append(prompt)
        return reply

    monkeypatch.setattr(rag_service, "generate_response_from_llm", fake)
    return calls


def test_faq_shortcut_used_in_production(monkeypatch):
    monkeypatch.setattr(settings, "EVAL_MODE", False)
    monkeypatch.setattr(settings, "PIPELINE", "zeroshot")
    calls = _fake_llm(monkeypatch)
    _, _, trace = asyncio.run(
        rag_service.handle_rag_query(_FakeDB(), "how to calculate cutoff")
    )
    assert trace.path == "faq" and calls == []


def test_eval_mode_skips_faq_and_cache(monkeypatch):
    monkeypatch.setattr(settings, "EVAL_MODE", True)
    monkeypatch.setattr(settings, "PIPELINE", "zeroshot")
    rag_service.set_cached_rag_response("how to calculate cutoff", "cached", [])
    calls = _fake_llm(monkeypatch)
    try:
        answer, sources, trace = asyncio.run(
            rag_service.handle_rag_query(_FakeDB(), "how to calculate cutoff")
        )
    finally:
        rag_service.clear_rag_response_cache()
    assert trace.path == "zeroshot" and trace.pipeline == "zeroshot"
    assert answer == "Zero-shot answer" and sources == []
    assert len(calls) == 1 and "CONTEXT (source documents" not in calls[0]


# ── LLM_FALLBACK_ENABLED ─────────────────────────────────────────────────────


def _failing_primary(monkeypatch):
    async def primary_fails(prompt, provider_override=None):
        raise RuntimeError("groq 503")

    async def gemini_ok(prompt, candidate_models=None):
        return "from gemini"

    monkeypatch.setattr(settings, "LLM_PROVIDER", "groq")
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(llm_service, "_generate_with_openai_compatible", primary_fails)
    monkeypatch.setattr(llm_service, "_generate_with_gemini", gemini_ok)


def test_llm_fallback_enabled_switches_model(monkeypatch):
    _failing_primary(monkeypatch)
    monkeypatch.setattr(settings, "LLM_FALLBACK_ENABLED", True)
    assert asyncio.run(llm_service.generate_response_from_llm("p")) == "from gemini"


def test_llm_fallback_disabled_raises(monkeypatch):
    _failing_primary(monkeypatch)
    monkeypatch.setattr(settings, "LLM_FALLBACK_ENABLED", False)
    with pytest.raises(RuntimeError, match="groq 503"):
        asyncio.run(llm_service.generate_response_from_llm("p"))


def test_agent_model_has_no_fallback_when_disabled(monkeypatch):
    from api.services.agent import llm_factory

    monkeypatch.setattr(settings, "GROQ_API_KEY", "test-key")
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(settings, "LLM_PROVIDER", "groq")
    monkeypatch.setattr(settings, "LLM_FALLBACK_ENABLED", True)
    assert type(llm_factory.get_agent_chat_model()).__name__ == "RunnableWithFallbacks"
    monkeypatch.setattr(settings, "LLM_FALLBACK_ENABLED", False)
    assert type(llm_factory.get_agent_chat_model()).__name__ == "ChatOpenAI"


# ── /chat debug field ────────────────────────────────────────────────────────


def _client(monkeypatch):
    from api.core.database import get_db
    from api.main import app
    from api.routers import chat as chat_router

    async def fake_handle(db, message, session_key=None, system_calculated_cutoff=None):
        trace = PipelineTrace(pipeline="rag", path="rag")
        return "answer", ["doc.pdf"], trace

    async def no_db():
        yield None

    monkeypatch.setattr(chat_router, "handle_rag_query", fake_handle)
    app.dependency_overrides[get_db] = no_db
    return app, TestClient(app)


def test_chat_debug_absent_by_default(monkeypatch):
    app, client = _client(monkeypatch)
    try:
        body = client.post("/chat", json={"message": "hello"}).json()
    finally:
        app.dependency_overrides.clear()
    assert body["response"] == "answer" and body["debug"] is None


def test_chat_debug_returned_when_requested(monkeypatch):
    app, client = _client(monkeypatch)
    try:
        body = client.post("/chat", json={"message": "hello", "debug": True}).json()
    finally:
        app.dependency_overrides.clear()
    assert body["debug"]["pipeline"] == "rag"
    assert {"path", "model_used", "llm_calls", "tools_called", "retrieval"} <= set(
        body["debug"]
    )
