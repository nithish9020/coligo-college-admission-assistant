"""Dense, hybrid and reranked chunk retrieval for Coligo.

Hybrid = pgvector cosine similarity + PostgreSQL full-text search (ts_rank_cd),
fused with Reciprocal Rank Fusion (RRF, k=60), optionally reranked by a local
FlashRank cross-encoder. The keyword side is PostgreSQL full-text search ranked
by ``ts_rank_cd`` — it is *not* BM25.
"""

import re
from collections.abc import Sequence
from typing import Any, Optional

from sqlalchemy import func, literal_column, select
from sqlalchemy.ext.asyncio import AsyncSession

from api.core.access import SCOPE_KEY
from api.core.config import settings
from api.core.logging import get_logger
from api.models.document import Document, DocumentChunk
from api.services.chunker import RECORD_SUFFIX, resolve_chunk_mode
from api.services.trace import record_chunks, timed

logger = get_logger(__name__)

_ranker_instance: Optional[Any] = None
_ranker_load_failed = False

RRF_K = 60.0
# Text-search configuration. 'simple' = lowercase, no stemming, no stopwords,
# so codes such as "bc", "it", "st" survive. Must match the GIN index created
# in api/main.py (ix_chunks_fts).
FTS_CONFIG = "simple"
# Rendered as an inline SQL constant (not a bind parameter) so the planner can
# match the expression against the ix_chunks_fts index.
_FTS_CONFIG_SQL: Any = literal_column(f"'{FTS_CONFIG}'::regconfig")

STOPWORDS = {
    "a",
    "an",
    "the",
    "and",
    "or",
    "in",
    "on",
    "at",
    "to",
    "for",
    "of",
    "with",
    "is",
    "are",
    "was",
    "were",
    "what",
    "which",
    "who",
    "when",
    "where",
    "how",
    "can",
    "i",
    "my",
    "me",
    "tell",
    "about",
    "give",
    "details",
}

# Short domain codes that must never be dropped by the 3-character minimum.
COMMUNITY_CODES = {"oc", "bc", "bcm", "mbc", "sc", "sca", "st"}
BRANCH_CODES = {
    "cse",
    "ece",
    "eee",
    "mct",
    "csd",
    "csbs",
    "aids",
    "aiml",
    "ai",
    "ds",
    "mech",
    "civil",
    "cyber",
    "bme",
    "it",
}
_YEAR_RANGE_RE = re.compile(r"\b(?:19|20)\d{2}\s*-\s*(?:19|20)?\d{2}\b")
_YEAR_RE = re.compile(r"\b(?:19|20)\d{2}\b")
_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+")


def get_reranker() -> Optional[Any]:
    """Return a cached FlashRank Ranker instance, or None on failure."""
    global _ranker_instance, _ranker_load_failed
    if _ranker_load_failed or not settings.ENABLE_RERANKING:
        return None

    if _ranker_instance is not None:
        return _ranker_instance

    try:
        from flashrank import Ranker

        _ranker_instance = Ranker(
            model_name=settings.RERANKER_MODEL,
            cache_dir="/tmp/flashrank_cache",
        )
        logger.info("flashrank_ranker_initialized", model=settings.RERANKER_MODEL)
        return _ranker_instance
    except Exception as e:
        logger.warning("flashrank_init_failed", error=str(e))
        _ranker_load_failed = True
        return None


def extract_keywords(query: str) -> list[str]:
    """Extract keyword terms for full-text search.

    Keeps tokens of >= 3 characters that are not stopwords, and ALWAYS keeps
    community codes (OC, BC, BCM, MBC, SC, SCA, ST), branch codes (CSE, ECE,
    EEE, MCT, CSD, IT, ...) and years, which the length rule used to drop.
    "IT" is kept only when written in capitals, because lowercase "it" is the
    English pronoun ("does it have a hostel?"). Year ranges such as
    "2024-2025" are kept whole so they match the same way the indexed text is
    tokenised. Order is preserved and duplicates removed.
    """
    keywords: list[str] = []

    def add(term: str) -> None:
        if term and term not in keywords:
            keywords.append(term)

    remaining = query
    for match in _YEAR_RANGE_RE.finditer(query):
        add(re.sub(r"\s+", "", match.group(0)))
    remaining = _YEAR_RANGE_RE.sub(" ", remaining)

    for raw in _TOKEN_RE.findall(remaining):
        tok = raw.lower()
        if tok == "it":
            if raw == "IT":
                add(tok)
            continue
        if tok in COMMUNITY_CODES or tok in BRANCH_CODES or _YEAR_RE.fullmatch(tok):
            add(tok)
        elif len(tok) >= 3 and tok not in STOPWORDS:
            add(tok)
    return keywords


def fts_terms(keywords: list[str]) -> list[str]:
    """Strings to OR together, each parsed by plainto_tsquery('simple', ...).

    Postgres tokenises "2024-2025" as 2024 and -2025, so a range is passed
    unchanged (plainto_tsquery yields '2024' & '-2025', an exact range match),
    and a bare year Y also adds "-Y" so it can match the second half of a range.
    """
    terms: list[str] = []
    for kw in keywords:
        terms.append(kw)
        if _YEAR_RE.fullmatch(kw):
            terms.append(f"-{kw}")
    return terms


def _fts_query(keywords: list[str]) -> Any:
    """OR of plainto_tsquery per term: plainto_tsquery(t1) || plainto_tsquery(t2)."""
    query: Any = None
    for term in fts_terms(keywords):
        part = func.plainto_tsquery(_FTS_CONFIG_SQL, term)
        query = part if query is None else query.op("||")(part)
    return query


def _fts_vector() -> Any:
    return func.to_tsvector(_FTS_CONFIG_SQL, DocumentChunk.text_content)


def rerank_with_flashrank(
    query: str,
    candidates: list[tuple[DocumentChunk, str]],
    top_k: int,
) -> list[tuple[DocumentChunk, str]]:
    """Rerank candidate passages with local neural cross-encoder."""
    if not candidates:
        return []

    ranker = get_reranker()
    if ranker is None:
        return candidates[:top_k]

    try:
        from flashrank import RerankRequest

        passages = [
            {"id": idx, "text": ch.text_content[:800]}
            for idx, (ch, _) in enumerate(candidates)
        ]
        rerank_req = RerankRequest(query=query, passages=passages)
        results = ranker.rerank(rerank_req)

        ordered: list[tuple[DocumentChunk, str]] = []
        for r in results:
            orig_idx = int(r["id"])
            if 0 <= orig_idx < len(candidates):
                ordered.append(candidates[orig_idx])

        logger.info(
            "flashrank_reranking_completed",
            candidates_in=len(candidates),
            top_k_out=min(len(ordered), top_k),
        )
        return ordered[:top_k]
    except Exception as e:
        logger.warning("flashrank_rerank_exception_fallback", error=str(e))
        return candidates[:top_k]


def _chunk_mode_filter(stmt: Any) -> Any:
    """Only read documents ingested with the active CHUNK_MODE."""
    if resolve_chunk_mode(None) == "record":
        return stmt.where(Document.document_ref.like(f"%{RECORD_SUFFIX}"))
    return stmt.where(Document.document_ref.not_like(f"%{RECORD_SUFFIX}"))


def visible(db: Any, stmt: Any) -> Any:
    """Limit a search to documents the asker may read.

    A staff session carries its own row-level rule (api/core/access.py). Every
    other caller is answering the public, so internal documents are left out.
    """
    info = getattr(db, "info", None)
    if isinstance(info, dict) and info.get(SCOPE_KEY) is not None:
        return stmt
    return stmt.where(Document.visibility == "PUBLIC")


def _college_filter(stmt: Any, college: Optional[str]) -> Any:
    if not college:
        return stmt
    return stmt.where(
        Document.document_ref.ilike(f"%{college}%")
        | DocumentChunk.text_content.ilike(f"%{college}%")
    )


async def keyword_search(
    db: AsyncSession,
    query: str,
    college: Optional[str],
    limit: int,
    where: Sequence[Any] = (),
) -> list[tuple[DocumentChunk, str, float]]:
    """PostgreSQL full-text search ranked by ts_rank_cd (descending)."""
    keywords = extract_keywords(query)
    if not keywords:
        return []
    tsq = _fts_query(keywords)
    rank = func.ts_rank_cd(_fts_vector(), tsq).label("fts_rank")
    stmt = (
        select(DocumentChunk, Document.document_ref, rank)
        .join(Document, DocumentChunk.document_id == Document.id)
        .where(_fts_vector().op("@@")(tsq), *where)
    )
    stmt = visible(db, _chunk_mode_filter(_college_filter(stmt, college)))
    stmt = stmt.order_by(rank.desc(), DocumentChunk.id).limit(limit)
    with timed("retrieve"):
        res = await db.execute(stmt)
    return [(ch, ref, float(score)) for ch, ref, score in res.all()]


async def dense_search(
    db: AsyncSession,
    query_vector: list[float],
    college: Optional[str],
    limit: int,
    where: Sequence[Any] = (),
) -> list[tuple[DocumentChunk, str, float]]:
    """pgvector cosine search; score = cosine similarity (1 - distance)."""
    distance = DocumentChunk.embedding.cosine_distance(query_vector)
    stmt = select(DocumentChunk, Document.document_ref, distance.label("dist")).join(
        Document, DocumentChunk.document_id == Document.id
    )
    if where:
        stmt = stmt.where(*where)
    stmt = visible(db, _chunk_mode_filter(_college_filter(stmt, college)))
    stmt = stmt.order_by(distance).limit(limit)
    with timed("retrieve"):
        res = await db.execute(stmt)
    return [(ch, ref, 1.0 - float(dist)) for ch, ref, dist in res.all()]


def rrf_fuse(
    *ranked_lists: list[tuple[DocumentChunk, str, float]],
) -> list[tuple[DocumentChunk, str, float]]:
    """Reciprocal Rank Fusion: score = sum over lists of 1 / (60 + rank)."""
    scores: dict[int, float] = {}
    chunk_map: dict[int, tuple[DocumentChunk, str]] = {}
    for ranked in ranked_lists:
        for rank, (ch, ref, _score) in enumerate(ranked):
            chunk_map[ch.id] = (ch, ref)
            scores[ch.id] = scores.get(ch.id, 0.0) + 1.0 / (RRF_K + rank)
    ordered = sorted(scores, key=lambda cid: (-scores[cid], cid))
    return [(*chunk_map[cid], scores[cid]) for cid in ordered]


async def _hybrid_scored(
    db: AsyncSession,
    query: str,
    query_vector: list[float],
    college: Optional[str],
    top_k: int,
    rerank: bool,
) -> list[tuple[DocumentChunk, str, float]]:
    candidate_limit = max(top_k * 3, 10)
    vector_rows = await dense_search(db, query_vector, college, candidate_limit)
    keyword_rows: list[tuple[DocumentChunk, str, float]] = []
    if settings.ENABLE_HYBRID_SEARCH:
        keyword_rows = await keyword_search(db, query, college, candidate_limit)

    fused = rrf_fuse(vector_rows, keyword_rows)
    logger.debug(
        "hybrid_search_fusion_done",
        vector_count=len(vector_rows),
        keyword_count=len(keyword_rows),
        fused_total=len(fused),
    )
    if not rerank:
        return fused[:top_k]

    fused_scores = {ch.id: score for ch, _, score in fused}
    reranked = rerank_with_flashrank(
        query, [(ch, ref) for ch, ref, _ in fused], top_k=top_k
    )
    return [(ch, ref, fused_scores[ch.id]) for ch, ref in reranked]


async def hybrid_search_chunks(
    db: AsyncSession,
    query: str,
    query_vector: list[float],
    college: Optional[str] = None,
    top_k: int = 4,
) -> list[tuple[DocumentChunk, str]]:
    """Hybrid search (cosine + full-text ts_rank_cd, RRF) with FlashRank rerank.

    Used by the LangGraph `search_admission_brochures` tool. Reranking follows
    ENABLE_RERANKING (get_reranker returns None when disabled).
    """
    results = await _hybrid_scored(db, query, query_vector, college, top_k, rerank=True)
    record_chunks(
        "hybrid",
        [ch.id for ch, _, _ in results],
        [ch.chunk_index for ch, _, _ in results],
        [score for _, _, score in results],
    )
    return [(ch, ref) for ch, ref, _ in results]


async def retrieve_chunks(
    db: AsyncSession,
    query: str,
    query_vector: list[float],
    colleges: list[str],
    top_k: int,
    mode: Optional[str] = None,
) -> list[tuple[DocumentChunk, str]]:
    """Single retrieval entry point for the `rag` pipeline and `/chat/stream`.

    mode (default settings.RETRIEVAL_MODE):
      - "dense":  pgvector cosine only (the historical behaviour).
      - "hybrid": cosine + PostgreSQL full-text search (ts_rank_cd) fused with
                  RRF, then FlashRank reranking if ENABLE_RERANKING.
    With more than one named college, each college gets its own balanced
    query of max(4, top_k // n) results (unchanged historical behaviour).
    Returns chunks in rank order and records ids/indexes/scores in the trace.
    """
    mode = (mode or settings.RETRIEVAL_MODE).lower()
    if mode not in ("dense", "hybrid"):
        raise ValueError(f"RETRIEVAL_MODE must be dense|hybrid, got {mode!r}")

    async def _one(college: Optional[str], k: int) -> list[Any]:
        if mode == "hybrid":
            return await _hybrid_scored(
                db,
                query,
                query_vector,
                college,
                k,
                rerank=settings.ENABLE_RERANKING,
            )
        return await dense_search(db, query_vector, college, k)

    rows: list[tuple[DocumentChunk, str, float]] = []
    if len(colleges) > 1:
        logger.info("balanced_retrieval_by_colleges", college_keywords=colleges)
        per_college_k = max(4, top_k // len(colleges))
        seen: set[int] = set()
        for kw in colleges:
            for ch, ref, score in await _one(kw, per_college_k):
                if ch.id not in seen:
                    seen.add(ch.id)
                    rows.append((ch, ref, score))
    else:
        rows = await _one(colleges[0] if colleges else None, top_k)

    record_chunks(
        mode,
        [ch.id for ch, _, _ in rows],
        [ch.chunk_index for ch, _, _ in rows],
        [score for _, _, score in rows],
    )
    return [(ch, ref) for ch, ref, _ in rows]
