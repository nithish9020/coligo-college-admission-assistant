"""Task 2: hybrid retrieval = pgvector cosine + PostgreSQL full-text search
(ts_rank_cd) fused with RRF. Not BM25."""

from types import SimpleNamespace

import pytest

from api.core.config import settings
from api.services import hybrid_search as hs
from api.services.rag_service import select_context_rows

# ── keyword extraction ───────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "query, expected",
    [
        ("BCM CSE 2024-2025", ["2024-2025", "bcm", "cse"]),
        ("cutoff for BC in ECE", ["cutoff", "bc", "ece"]),
        ("SC ST OC cutoffs", ["sc", "st", "oc", "cutoffs"]),
        ("SCA and MBC", ["sca", "mbc"]),
        ("IT cutoff 2024", ["it", "cutoff", "2024"]),
        ("does it have hostel", ["does", "have", "hostel"]),
        ("MCT CSD EEE", ["mct", "csd", "eee"]),
        ("what is the cutoff", ["cutoff"]),
    ],
)
def test_extract_keywords_keeps_short_codes(query, expected):
    assert hs.extract_keywords(query) == expected


def test_fts_terms_add_negative_year_for_second_half_of_range():
    # Postgres tokenises "2024-2025" as 2024 and -2025
    assert hs.fts_terms(["2025", "cse", "2024-2025"]) == [
        "2025",
        "-2025",
        "cse",
        "2024-2025",
    ]


# ── RRF and context selection ────────────────────────────────────────────────


def _ch(i):
    return SimpleNamespace(id=i, chunk_index=i, text_content=f"chunk {i}")


def test_rrf_fuse_rewards_chunks_found_by_both_retrievers():
    a, b, c = _ch(1), _ch(2), _ch(3)
    dense = [(a, "d", 0.9), (b, "d", 0.8)]
    keyword = [(c, "d", 2.0), (b, "d", 1.0)]
    fused = hs.rrf_fuse(dense, keyword)
    assert [ch.id for ch, _, _ in fused] == [2, 1, 3]
    assert fused[0][2] == pytest.approx(1 / 61 + 1 / 61)


def test_select_context_rows_keeps_best_ranks():
    rows = [(_ch(i), "d") for i in range(1, 16)]  # rank 1 .. 15
    selected = select_context_rows(rows)
    assert sorted(ch.id for ch, _ in selected) == [1, 2, 3, 4]
    assert [ch.id for ch, _ in selected] == [3, 1, 2, 4]  # lost-in-the-middle


# ── database integration (skipped without the compose Postgres) ─────────────

CHUNKS = [
    "SKCET Computer Science and Engineering (CSE) TNEA cutoff marks for the year "
    "2023-2024. BCM: highest cutoff mark 190 (rank 7000), lowest 186.",
    "SKCET Electronics and Communication Engineering (ECE) TNEA cutoff marks for "
    "the year 2024-2025. BCM: highest cutoff mark 189 (rank 9702).",
    "SKCET Computer Science and Engineering (CSE) TNEA cutoff marks for the year "
    "2024-2025. BCM: highest cutoff mark 191.5 (rank 6249), lowest 187.",
    "SKCET Computer Science and Engineering (CSE) TNEA cutoff marks for the year "
    "2024-2025. BC: highest cutoff mark 192 (rank 5648), lowest 190.",
    "SKCET hostel facilities and transport details for students.",
]
TARGET = 2  # index in CHUNKS of the BCM / CSE / 2024-2025 chunk


def _vec(i):
    v = [0.0] * settings.EMBEDDING_DIMENSION
    v[i] = 1.0
    return v


async def _seed(session):
    from api.models import Document, DocumentChunk

    doc = Document(document_ref="data/test_kb.pdf")
    session.add(doc)
    await session.flush()
    ids = []
    for i, text in enumerate(CHUNKS):
        ch = DocumentChunk(
            document_id=doc.id,
            chunk_index=i,
            text_content=text,
            embedding=_vec(i),
            sha256=f"{i:064d}",
        )
        session.add(ch)
        await session.flush()
        ids.append(ch.id)
    await session.commit()
    return ids


def test_fts_ranks_bcm_cse_2024_2025_chunk_first(run_db):
    async def scenario(session):
        ids = await _seed(session)
        rows = await hs.keyword_search(session, "BCM CSE 2024-2025", None, 10)
        return ids, rows

    ids, rows = run_db(scenario)
    assert rows[0][0].id == ids[TARGET]
    scores = [score for _, _, score in rows]
    assert scores == sorted(scores, reverse=True)
    assert ids[4] not in [ch.id for ch, _, _ in rows]  # hostel chunk: no match


def test_hybrid_retrieval_ranks_target_first(run_db, monkeypatch):
    monkeypatch.setattr(settings, "ENABLE_RERANKING", False)
    monkeypatch.setattr(settings, "ENABLE_HYBRID_SEARCH", True)

    async def scenario(session):
        ids = await _seed(session)
        # Typical dense near-miss: the embedding ranks the BC (not BCM) CSE
        # 2024-2025 chunk first and the target second. Full-text search sees the
        # exact "BCM" token, and RRF promotes the target to rank 1.
        qv = _vec(3)
        qv[TARGET] = 0.9
        dense = await hs.retrieve_chunks(
            session, "BCM CSE 2024-2025", qv, [], top_k=3, mode="dense"
        )
        hybrid = await hs.retrieve_chunks(
            session, "BCM CSE 2024-2025", qv, [], top_k=3, mode="hybrid"
        )
        return ids, dense, hybrid

    ids, dense, hybrid = run_db(scenario)
    assert dense[0][0].id == ids[3]
    assert hybrid[0][0].id == ids[TARGET]


def test_dense_mode_orders_by_cosine(run_db):
    async def scenario(session):
        ids = await _seed(session)
        rows = await hs.retrieve_chunks(
            session, "anything", _vec(4), [], top_k=2, mode="dense"
        )
        return ids, rows

    ids, rows = run_db(scenario)
    assert rows[0][0].id == ids[4]


def test_fts_query_uses_expression_index(run_db):
    from sqlalchemy import text

    async def scenario(session):
        await _seed(session)
        await session.execute(text("SET enable_seqscan = off"))
        plan = await session.execute(
            text(
                "EXPLAIN SELECT id FROM document_chunks WHERE "
                "to_tsvector('simple'::regconfig, text_content) @@ "
                "plainto_tsquery('simple'::regconfig, 'bcm')"
            )
        )
        return "\n".join(r[0] for r in plan.all())

    assert "ix_chunks_fts" in run_db(scenario)


def test_invalid_retrieval_mode_rejected(run_db):
    async def scenario(session):
        await hs.retrieve_chunks(session, "q", _vec(0), [], 3, mode="bm25")

    with pytest.raises(ValueError):
        run_db(scenario)
