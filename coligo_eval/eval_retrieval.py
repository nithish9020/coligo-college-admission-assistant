"""Retrieval evaluation: dense vs full-text vs hybrid RRF vs hybrid RRF + rerank.

Merged from the original coligo_eval kit. The kit ran its own SQL; this
version measures the APP's retrieval code (api/services/hybrid_search.py), so
the numbers describe what Coligo actually does:

  dense             pgvector cosine (dense_search)
  fulltext          PostgreSQL full-text search ranked by ts_rank_cd (keyword_search)
  hybrid_rrf        RRF (k=60) of the two lists, no reranking
  hybrid_rrf_rerank the same + FlashRank cross-encoder (ms-marco-TinyBERT-L-2-v2)

The query is embedded exactly like the app does (normalize_query + the app's
get_embeddings: gemini-embedding-001, 768-d, no task_type). Each chunking mode
(word512 / record) is evaluated against its own gold labels
(gold_chunk_indexes_word512 / gold_chunk_indexes_record).

  python -m coligo_eval.eval_retrieval --dump-chunks OUT_DIR       # chunk text per mode, for labelling
  python -m coligo_eval.eval_retrieval --questions Q.jsonl --out retrieval.csv
  python -m coligo_eval.eval_retrieval --pairs pairs.jsonl --out pair_cosine.csv   # C4

Env: DATABASE_URL (the coligo_eval database), GEMINI_API_KEY.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402

from api.core.config import settings  # noqa: E402
from api.models import Document, DocumentChunk  # noqa: E402
from api.services import hybrid_search as hs  # noqa: E402
from api.services.query_normalizer import normalize_query  # noqa: E402
from coligo_eval.common import load_questions, wilson  # noqa: E402

METHODS = ("dense", "fulltext", "hybrid_rrf", "hybrid_rrf_rerank")
CHUNK_MODES = ("word512", "record")
TOP_N = 10


async def app_query_vector(text: str) -> list[float]:
    """Exactly the app's query embedding: normalize_query + get_embeddings."""
    from api.services.embedding_service import get_embeddings

    return (await get_embeddings([normalize_query(text)]))[0]


async def ranked(db: AsyncSession, method: str, query: str, vec: list[float]) -> list:
    pool = max(TOP_N * 3, 10)
    if method == "dense":
        rows = await hs.dense_search(db, vec, None, TOP_N)
    elif method == "fulltext":
        rows = await hs.keyword_search(db, normalize_query(query), None, TOP_N)
    else:
        dense = await hs.dense_search(db, vec, None, pool)
        lex = await hs.keyword_search(db, normalize_query(query), None, pool)
        rows = hs.rrf_fuse(dense, lex)
        if method == "hybrid_rrf_rerank":
            settings.ENABLE_RERANKING = True
            hs._ranker_load_failed = False
            order = hs.rerank_with_flashrank(
                normalize_query(query), [(c, r) for c, r, _ in rows], top_k=TOP_N
            )
            score = {c.id: s for c, _, s in rows}
            rows = [(c, r, score[c.id]) for c, r in order]
    return [ch.chunk_index for ch, _, _ in rows[:TOP_N]]


async def corpus_size(db: AsyncSession) -> int:
    stmt = hs._chunk_mode_filter(
        select(DocumentChunk.id).join(
            Document, DocumentChunk.document_id == Document.id
        )
    )
    return len((await db.execute(stmt)).all())


async def evaluate(questions: str, out: str) -> None:
    items = load_questions(questions)
    engine = create_async_engine(settings.DATABASE_URL)
    rows = []
    sizes = {}
    try:
        async with AsyncSession(engine) as db:
            vectors = {}
            for mode in CHUNK_MODES:
                settings.CHUNK_MODE = mode
                sizes[mode] = await corpus_size(db)
                key = f"gold_chunk_indexes_{mode}"
                for it in items:
                    gold = set(it.get(key) or [])
                    if not gold:
                        continue
                    q = it.get("retrieval_query") or it["turns"][-1]
                    if q not in vectors:
                        vectors[q] = await app_query_vector(q)
                    for method in METHODS:
                        t0 = time.perf_counter()
                        ids = await ranked(db, method, q, vectors[q])
                        ms = (time.perf_counter() - t0) * 1000
                        rank = next(
                            (i + 1 for i, x in enumerate(ids) if x in gold), None
                        )
                        rows.append(
                            {
                                "id": it["id"],
                                "stratum": it["stratum"],
                                "chunk_mode": mode,
                                "corpus_chunks": sizes[mode],
                                "method": method,
                                "query": q,
                                "gold": " ".join(map(str, sorted(gold))),
                                "top10": " ".join(map(str, ids)),
                                "first_gold_rank": rank or "",
                                "hit1": int(rank is not None and rank <= 1),
                                "hit3": int(rank is not None and rank <= 3),
                                "hit5": int(rank is not None and rank <= 5),
                                "rr": round(1 / rank, 4) if rank else 0.0,
                                "sql_ms": round(ms, 2),
                            }
                        )
    finally:
        await engine.dispose()
    if not rows:
        raise SystemExit("no questions with gold chunk labels")
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    for mode in CHUNK_MODES:
        n_chunks = sizes.get(mode, 0)
        print(f"\n[{mode}] corpus = {n_chunks} chunks")
        if n_chunks and n_chunks <= 20:
            print(
                f"WARNING: top-5 covers {5 / n_chunks:.0%} of the corpus; report Hit@1 and MRR."
            )
        for m in METHODS:
            r = [x for x in rows if x["method"] == m and x["chunk_mode"] == mode]
            if not r:
                continue
            n = len(r)
            h1 = sum(x["hit1"] for x in r)
            lo, hi = wilson(h1, n)
            print(
                f"  {m:<18} n={n} Hit@1={h1 / n:.2f} [{lo:.2f},{hi:.2f}] "
                f"Hit@3={sum(x['hit3'] for x in r) / n:.2f} MRR={sum(x['rr'] for x in r) / n:.3f}"
            )
    print(f"rows: {out}")


async def dump_chunks(out_dir: str) -> None:
    engine = create_async_engine(settings.DATABASE_URL)
    Path(out_dir).mkdir(parents=True, exist_ok=True)
    try:
        async with AsyncSession(engine) as db:
            for mode in CHUNK_MODES:
                settings.CHUNK_MODE = mode
                stmt = hs._chunk_mode_filter(
                    select(
                        DocumentChunk.chunk_index,
                        DocumentChunk.text_content,
                        Document.document_ref,
                    )
                    .join(Document, DocumentChunk.document_id == Document.id)
                    .order_by(DocumentChunk.chunk_index)
                )
                rows = (await db.execute(stmt)).all()
                path = Path(out_dir) / f"chunks_{mode}.txt"
                with path.open("w", encoding="utf-8") as f:
                    for idx, text, ref in rows:
                        f.write(f"===== chunk_index={idx} ({ref}) =====\n{text}\n\n")
                print(f"wrote {len(rows)} chunks to {path}")
    finally:
        await engine.dispose()


async def pair_cosines(pairs_path: str, out: str) -> None:
    from api.services.semantic_cache import cosine

    pairs = [
        json.loads(line)
        for line in Path(pairs_path).read_text().splitlines()
        if line.strip()
    ]
    rows = []
    for p in pairs:
        v1 = await app_query_vector(p["a"])
        v2 = await app_query_vector(p["b"])
        rows.append(
            {
                "pair_type": p["type"],
                "a": p["a"],
                "b": p["b"],
                "cosine": round(cosine(v1, v2), 6),
            }
        )
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {len(rows)} pairs to {out}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--questions")
    ap.add_argument("--out", default="retrieval.csv")
    ap.add_argument("--dump-chunks", metavar="OUT_DIR")
    ap.add_argument("--pairs", help="jsonl of {type, a, b} query pairs (C4)")
    a = ap.parse_args()
    if a.dump_chunks:
        asyncio.run(dump_chunks(a.dump_chunks))
    elif a.pairs:
        asyncio.run(pair_cosines(a.pairs, a.out))
    else:
        asyncio.run(evaluate(a.questions, a.out))


if __name__ == "__main__":
    main()
