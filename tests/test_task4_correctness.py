"""Task 4: correctness bugs that would distort the evaluation."""

import asyncio
from types import SimpleNamespace

import pytest

from api.services import embedding_service as es
from api.services.agent.math_evaluator import cutoff_from_text, extract_marks_from_text
from api.services.cutoff_service import (
    UNPARSEABLE,
    format_cutoff_value,
    parse_cutoff_value,
)
from api.services.faq_router import match_instant_faq
from api.services.message_formatter import calculate_tnea_cutoff
from api.services.rag_service import make_answer_cache_key

# ── 1. FAQ router word boundaries ────────────────────────────────────────────


@pytest.mark.parametrize(
    "query",
    [
        "how many candidates got CSE at PSG?",
        "any updates on SKCET hostel fees?",
        "is the fee upwards of 1 lakh?",
        "which city college has the best cutoff code",
    ],
)
def test_faq_does_not_fire_on_substrings(query):
    assert match_instant_faq(query) is None


@pytest.mark.parametrize(
    "query, source_fragment",
    [
        ("what are the counselling dates", "Schedule"),
        ("when is round 1", "Schedule"),
        ("what is upward movement", "Choice-Filling"),
        ("how to calculate cutoff", "DTE"),
        ("cit code", "2007"),
    ],
)
def test_faq_still_fires_on_whole_words(query, source_fragment):
    hit = match_instant_faq(query)
    assert hit is not None and source_fragment in hit[1][0]


# ── 2. Embedding retry ───────────────────────────────────────────────────────


class _RateLimit(es.genai_errors.ClientError):
    def __init__(self):
        Exception.__init__(self, "429 RESOURCE_EXHAUSTED")

    def __str__(self):
        return "429 RESOURCE_EXHAUSTED"


def _patch_embed(monkeypatch, fn):
    sleeps = []

    async def fake_sleep(sec):
        sleeps.append(sec)

    monkeypatch.setattr(es, "_get_embed_client", lambda: object())
    monkeypatch.setattr(es, "_embed_batch_sync", fn)
    monkeypatch.setattr(es.asyncio, "sleep", fake_sleep)
    return sleeps


def test_embedding_raises_after_final_rate_limit(monkeypatch):
    calls = []

    def always_429(client, batch):
        calls.append(len(batch))
        raise _RateLimit()

    sleeps = _patch_embed(monkeypatch, always_429)
    with pytest.raises(es.DocumentProcessingError, match="rate limit exhausted"):
        asyncio.run(es.get_embeddings(["a", "b"]))
    assert len(calls) == es.MAX_EMBED_ATTEMPTS
    assert sleeps == [12, 24, 36, 48]  # no sleep after the final attempt


def test_embedding_recovers_after_rate_limit(monkeypatch):
    state = {"n": 0}

    def flaky(client, batch):
        state["n"] += 1
        if state["n"] == 1:
            raise _RateLimit()
        return [[0.1] * 3 for _ in batch]

    _patch_embed(monkeypatch, flaky)
    out = asyncio.run(es.get_embeddings(["a", "b", "c"]))
    assert len(out) == 3


def test_embedding_never_returns_fewer_vectors(monkeypatch):
    _patch_embed(monkeypatch, lambda client, batch: [[0.1]])  # one per batch
    with pytest.raises(es.DocumentProcessingError):
        asyncio.run(es.get_embeddings(["a", "b"]))


# ── 3. Single marks parser ───────────────────────────────────────────────────

M95 = {"maths": 95.0, "physics": 90.0, "chemistry": 85.0}


@pytest.mark.parametrize(
    "text",
    [
        "95 in maths, 90 in physics, 85 in chemistry",
        "I got 95 in maths 90 in physics 85 in chemistry",
        "maths 95 physics 90 chemistry 85",
        "Maths: 95, Physics: 90, Chemistry: 85",
        "maths - 95, phy - 90, chem - 85",
        "m 95 p 90 c 85",
        "m:95 p:90 c:85",
        "95 maths 90 physics 85 chemistry",
        "my mark in maths is 95 and physics is 90 and chemistry is 85",
        "95 marks in maths, 90 marks in physics and 85 marks in chemistry",
    ],
)
def test_marks_parsed(text):
    marks, _ = extract_marks_from_text(text)
    assert marks == M95
    assert cutoff_from_text(text) == 182.5  # 95 + 45 + 42.5


@pytest.mark.parametrize(
    "text",
    [
        "maths 95 physics 90",  # incomplete
        "I am in BC community, CSE cutoff?",  # 'am'/'bc' are not m/c aliases
        "maths 195 physics 90 chemistry 85",  # out of range
        "mbc pcm cutoff",  # letters inside words
    ],
)
def test_marks_not_parsed(text):
    assert extract_marks_from_text(text)[0] is None


@pytest.mark.parametrize(
    "text, expected",
    [
        ("my cutoff is 185.5", 185.5),
        ("cutoff: 190", 190.0),
        ("185 cutoff BC", 185.0),
        ("cut-off 178", 178.0),
        ("**TNEA Cutoff**: **185 / 200.0**", 185.0),
        ("cutoff 2024 list", None),
        ("cutoff 30", None),
    ],
)
def test_direct_cutoff(text, expected):
    assert extract_marks_from_text(text)[1] == expected


def test_message_formatter_uses_the_same_parser():
    for text in ("95 in maths, 90 in physics, 85 in chemistry", "185 cutoff"):
        assert calculate_tnea_cutoff(text) == cutoff_from_text(text)


# ── 4. Answer cache key includes the student's slots ────────────────────────


def _profile(**kw):
    base = {
        "calculated_cutoff": None,
        "community": None,
        "preferred_colleges": [],
        "preferred_branches": [],
        "preferred_district": None,
    }
    base.update(kw)
    return SimpleNamespace(**base)


def test_cache_key_stateless_is_query_only():
    assert make_answer_cache_key("  Can I get CSE? ") == "can i get cse?"


def test_cache_key_differs_by_cutoff_and_community():
    q = "Can I get CSE?"
    a = make_answer_cache_key(q, None, _profile(calculated_cutoff=185, community="BC"))
    b = make_answer_cache_key(q, None, _profile(calculated_cutoff=170, community="BC"))
    c = make_answer_cache_key(q, None, _profile(calculated_cutoff=185, community="BCM"))
    d = make_answer_cache_key(q, 185.0)
    assert len({a, b, c, d, make_answer_cache_key(q)}) == 5


def test_cache_key_equal_for_identical_slots():
    q = "Can I get CSE?"
    p1 = _profile(calculated_cutoff=185, preferred_branches=["CSE", "IT"])
    p2 = _profile(calculated_cutoff=185.0, preferred_branches=["IT", "CSE"])
    assert make_answer_cache_key(q, None, p1) == make_answer_cache_key(q, None, p2)


# ── 5. Blank cutoff cells ────────────────────────────────────────────────────


@pytest.mark.parametrize("raw", ["—", "–", "-", "", " NA ", "n/a"])
def test_blank_markers_parse_to_none(raw):
    assert parse_cutoff_value(raw) is None


def test_numbers_and_junk():
    assert parse_cutoff_value(" 198.5 ") == 198.5
    assert parse_cutoff_value("abc") is UNPARSEABLE


def test_format_blank_cell():
    assert format_cutoff_value(None, "ST") == (
        "not available for ST (no closing cutoff recorded)"
    )
    assert format_cutoff_value(191.5, "BC") == "191.5"


SEED = (
    "College: Test College of Engineering (TNEA Code: 9999)\n"
    "Branch: COMPUTER SCIENCE AND ENGINEERING\n"
    "TNEA Closing Cutoffs: OC: 199.5 | BC: 198.5 | BCM: 197.5 | MBC: 198.0 | "
    "SC: 192.5 | SCA: 188.0 | ST: —\n"
    "---\n"
)


def test_seeder_keeps_blank_cells_and_tools_report_them(run_db, tmp_path):
    from api.services.agent.tools import _compare_colleges_impl, _query_cutoffs_impl
    from api.services.cutoff_service import get_cutoff_records, seed_cutoffs_from_file

    seed_file = tmp_path / "cutoffs.txt"
    seed_file.write_text(SEED, encoding="utf-8")

    async def scenario(session):
        inserted = await seed_cutoffs_from_file(session, str(seed_file))
        numeric = await get_cutoff_records(session, college="test college")
        everything = await get_cutoff_records(
            session, college="test college", include_blank=True
        )
        st_text = await _query_cutoffs_impl(session, "test college", None, "ST")
        cmp_text = await _compare_colleges_impl(session, ["test college"], None, "ST")
        return inserted, numeric, everything, st_text, cmp_text

    inserted, numeric, everything, st_text, cmp_text = run_db(scenario)
    assert inserted == 7
    assert len(numeric) == 6 and all(r.cutoff_mark is not None for r in numeric)
    assert len(everything) == 7 and everything[-1].cutoff_mark is None  # NULLs last
    assert "ST: not available for ST" in st_text
    assert "not available for ST" in cmp_text


def test_force_reseed_replaces_rows(run_db, tmp_path):
    from sqlalchemy import func, select

    from api.models import TNEACutoff
    from api.services.cutoff_service import seed_cutoffs_from_file

    seed_file = tmp_path / "cutoffs.txt"
    seed_file.write_text(SEED, encoding="utf-8")

    async def scenario(session):
        session.add(
            TNEACutoff(
                college_code="1",
                college_name="Old",
                branch_name="OLD",
                community="OC",
                cutoff_mark=100.0,
            )
        )
        await session.commit()
        skipped = await seed_cutoffs_from_file(session, str(seed_file))
        forced = await seed_cutoffs_from_file(session, str(seed_file), force=True)
        nulls = await session.scalar(
            select(func.count()).where(TNEACutoff.cutoff_mark.is_(None))
        )
        return skipped, forced, nulls

    skipped, forced, nulls = run_db(scenario)
    assert skipped == 1  # non-empty table: not reseeded
    assert forced == 7 and nulls == 1
