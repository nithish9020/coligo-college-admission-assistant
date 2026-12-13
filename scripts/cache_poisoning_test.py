"""Cache-poisoning test: plain vs entity-guarded semantic cache.

For each (cached query, new query) pair the script embeds both queries with
the app's own embedding function (Gemini, same model, dimension and
normalisation as the app — requires GEMINI_API_KEY), prints their cosine
similarity and whether each cache mode would serve the cached answer. It then
reports, per mode:

  false-hit rate = hits on pairs whose correct answers DIFFER / such pairs
  true-hit rate  = hits on pairs whose correct answers are the SAME / such pairs

Usage (from the repo root):
    .venv/bin/python scripts/cache_poisoning_test.py [--threshold 0.93] [--csv out.csv]
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from api.services.embedding_service import get_embeddings  # noqa: E402
from api.services.query_normalizer import normalize_query  # noqa: E402
from api.services.semantic_cache import cosine, parse_slots  # noqa: E402

# (cached query, new query, same correct answer?)
PAIRS: list[tuple[str, str, bool]] = [
    # Different community -> different answer (BCM must not be read as BC)
    ("SKCET CSE cutoff for BC", "SKCET CSE cutoff for BCM", False),
    (
        "What is the MBC cutoff for ECE at SKCET?",
        "What is the BC cutoff for ECE at SKCET?",
        False,
    ),
    ("SC cutoff for SKCET IT", "SCA cutoff for SKCET IT", False),
    ("ST closing mark for SKCET MECH", "OC closing mark for SKCET MECH", False),
    # Different branch
    ("SKCET CSE BC cutoff", "SKCET ECE BC cutoff", False),
    ("SKCET CSBS OC cutoff", "SKCET CSE OC cutoff", False),
    ("SKCET AI&DS MBC cutoff", "SKCET AIML MBC cutoff", False),
    # Different year
    ("SKCET CSE BC cutoff 2024-2025", "SKCET CSE BC cutoff 2023-2024", False),
    # Different college
    ("PSG CSE OC cutoff", "CIT CSE OC cutoff", False),
    ("Kumaraguru ECE BC cutoff", "Kongu ECE BC cutoff", False),
    # Different metric
    ("SKCET CSE BC cutoff", "SKCET CSE BC rank", False),
    ("SKCET hostel fees", "SKCET tuition fees", False),
    # Paraphrases -> same answer
    ("SKCET CSE cutoff for BC", "What is the BC cutoff for CSE at SKCET?", True),
    (
        "SKCET CSE BC cutoff 2024-2025",
        "BC community cutoff mark for CSE in SKCET 2024-2025",
        True,
    ),
    (
        "What is the MBC cutoff for ECE at SKCET?",
        "SKCET ECE cutoff MBC community",
        True,
    ),
    ("PSG CSE OC cutoff", "OC cutoff mark for CSE at PSG", True),
    ("SKCET hostel fees", "hostel fees at SKCET", True),
    (
        "What documents are needed for TNEA counselling?",
        "Which documents do I need for TNEA counselling?",
        True,
    ),
    ("SKCET IT ST cutoff", "cutoff for ST students in SKCET IT", True),
    (
        "SKCET MECH SC cutoff 2023-2024",
        "2023-2024 SC cutoff for mechanical at SKCET",
        True,
    ),
]


def would_hit(
    mode: str, sim: float, slots_a: dict, slots_b: dict, threshold: float
) -> bool:
    if sim < threshold:
        return False
    return mode == "plain" or slots_a == slots_b


async def main(threshold: float, csv_path: str | None) -> None:
    texts = sorted({q for a, b, _ in PAIRS for q in (a, b)})
    vectors = await get_embeddings([normalize_query(t) for t in texts])
    vec = dict(zip(texts, vectors, strict=True))

    rows = []
    for cached, new, same in PAIRS:
        sim = cosine(vec[cached], vec[new])
        sa, sb = parse_slots(cached), parse_slots(new)
        rows.append(
            {
                "cached_query": cached,
                "new_query": new,
                "same_answer": same,
                "cosine": round(sim, 4),
                "slots_equal": sa == sb,
                "plain_hit": would_hit("plain", sim, sa, sb, threshold),
                "entity_hit": would_hit("entity", sim, sa, sb, threshold),
            }
        )

    print(f"threshold = {threshold}\n")
    print(
        f"{'cosine':>7}  {'same':>5}  {'slots=':>6}  {'plain':>5}  {'entity':>6}  pair"
    )
    for r in rows:
        print(
            f"{r['cosine']:7.4f}  {str(r['same_answer']):>5}  "
            f"{str(r['slots_equal']):>6}  "
            f"{str(r['plain_hit']):>5}  {str(r['entity_hit']):>6}  "
            f"{r['cached_query']!r} -> {r['new_query']!r}"
        )

    diff = [r for r in rows if not r["same_answer"]]
    same = [r for r in rows if r["same_answer"]]
    print()
    for mode in ("plain", "entity"):
        fh = sum(r[f"{mode}_hit"] for r in diff)
        th = sum(r[f"{mode}_hit"] for r in same)
        print(
            f"{mode:>6}: false-hit rate {fh}/{len(diff)} = {fh / len(diff):.2%}   "
            f"true-hit rate {th}/{len(same)} = {th / len(same):.2%}"
        )

    if csv_path:
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        print(f"\nwrote {csv_path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--threshold", type=float, default=0.93)
    parser.add_argument("--csv", default=None, help="optional CSV output path")
    args = parser.parse_args()
    asyncio.run(main(args.threshold, args.csv))
