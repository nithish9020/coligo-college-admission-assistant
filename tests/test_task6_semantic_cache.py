"""Task 6: entity-guarded semantic cache."""

import asyncio

import pytest

from api.core.config import settings
from api.services import rag_service
from api.services.semantic_cache import (
    SemanticCache,
    cosine,
    parse_slots,
    semantic_cache,
    semantic_cache_mode,
)

# ── slot parser ──────────────────────────────────────────────────────────────


def test_bcm_is_not_read_as_bc():
    assert parse_slots("SKCET CSE cutoff for BCM")["community"] == ("BCM",)
    assert parse_slots("SKCET CSE cutoff for BC")["community"] == ("BC",)
    assert parse_slots("SCA vs SC")["community"] == ("SC", "SCA")


def test_branch_longest_match():
    assert parse_slots("computer science and business systems")["branch"] == ("CSBS",)
    assert parse_slots("computer science cutoff")["branch"] == ("CSE",)
    assert parse_slots("AI&DS and AIML")["branch"] == ("AIDS", "AIML")
    assert parse_slots("IT cutoff")["branch"] == ("IT",)
    assert parse_slots("does it have a hostel")["branch"] == ()


def test_year_college_metric():
    slots = parse_slots("PSG CSE OC cutoff 2024-2025 and rank")
    assert slots["college"] == ("psg college of technology",)
    assert slots["year"] == ("2024-2025",)
    assert slots["metric"] == ("cutoff", "rank")
    assert parse_slots("cutoff 2024-25")["year"] == ("2024-2025",)
    assert parse_slots("hostel fee")["metric"] == ("fees", "hostel")


def test_paraphrases_have_equal_slots():
    a = parse_slots("SKCET CSE cutoff for BC")
    b = parse_slots("What is the BC cutoff for CSE at SKCET?")
    assert a == b


def test_cosine():
    assert cosine([1, 0], [1, 0]) == pytest.approx(1.0)
    assert cosine([1, 0], [0, 1]) == pytest.approx(0.0)
    assert cosine([0, 0], [1, 1]) == 0.0


# ── lookup semantics ─────────────────────────────────────────────────────────

V1 = [1.0, 0.0, 0.0]
V_NEAR = [0.99, 0.1, 0.0]  # cosine ~0.995 to V1
V_FAR = [0.0, 1.0, 0.0]


def _filled():
    cache = SemanticCache()
    cache.store(
        "SKCET CSE cutoff for BC",
        V1,
        parse_slots("SKCET CSE cutoff for BC"),
        "ctx",
        "BC answer",
        ["kb.pdf"],
    )
    return cache


def test_plain_mode_poisoned_by_near_duplicate():
    cache = _filled()
    hit = cache.lookup(
        V_NEAR, parse_slots("SKCET CSE cutoff for BCM"), "ctx", "plain", 0.93
    )
    assert hit is not None and hit.entry.answer == "BC answer"  # wrong answer served


def test_entity_mode_blocks_different_slots():
    cache = _filled()
    assert (
        cache.lookup(
            V_NEAR, parse_slots("SKCET CSE cutoff for BCM"), "ctx", "entity", 0.93
        )
        is None
    )


def test_entity_mode_hits_paraphrase():
    cache = _filled()
    slots = parse_slots("What is the BC cutoff for CSE at SKCET?")
    hit = cache.lookup(V_NEAR, slots, "ctx", "entity", 0.93)
    assert hit is not None and hit.similarity > 0.99


def test_threshold_context_and_off():
    cache = _filled()
    slots = parse_slots("SKCET CSE cutoff for BC")
    assert cache.lookup(V_FAR, slots, "ctx", "plain", 0.93) is None
    assert cache.lookup(V1, slots, "other-student", "plain", 0.93) is None
    assert cache.lookup(V1, slots, "ctx", "off", 0.93) is None


def test_mode_validation(monkeypatch):
    monkeypatch.setattr(settings, "SEMANTIC_CACHE", "fuzzy")
    with pytest.raises(ValueError):
        semantic_cache_mode()


def test_default_is_off():
    from api.core.config import Settings

    assert Settings(_env_file=None).SEMANTIC_CACHE == "off"


# ── pipeline integration (fake embeddings and LLM) ──────────────────────────


class _FakeDB:
    async def rollback(self):
        return None


def test_pipeline_serves_entity_cache_hit_and_blocks_poisoning(monkeypatch):
    vectors = {
        "skcet cse cutoff for bc": V1,
        "what is the bc cutoff for cse at skcet?": V_NEAR,
        "skcet cse cutoff for bcm": V_NEAR,
    }

    async def fake_embed(texts):
        return [vectors[t.lower()] for t in texts]

    calls = []

    async def fake_llm(prompt):
        calls.append(prompt)
        return f"answer {len(calls)}"

    monkeypatch.setattr(rag_service, "get_embeddings", fake_embed)
    monkeypatch.setattr(rag_service, "generate_response_from_llm", fake_llm)
    monkeypatch.setattr(rag_service, "normalize_query", lambda q: q.lower())
    monkeypatch.setattr(settings, "PIPELINE", "zeroshot")
    monkeypatch.setattr(settings, "EVAL_MODE", True)
    monkeypatch.setattr(settings, "SEMANTIC_CACHE", "entity")
    semantic_cache.clear()
    try:

        def ask(q):
            return asyncio.run(rag_service.handle_rag_query(_FakeDB(), q))

        a1, _, t1 = ask("SKCET CSE cutoff for BC")
        a2, _, t2 = ask("What is the BC cutoff for CSE at SKCET?")
        a3, _, t3 = ask("SKCET CSE cutoff for BCM")
    finally:
        semantic_cache.clear()
    assert t1.path == "zeroshot" and a1 == "answer 1"
    assert t2.path == "semantic_cache" and a2 == "answer 1"
    assert t3.path == "zeroshot" and a3 == "answer 2"
