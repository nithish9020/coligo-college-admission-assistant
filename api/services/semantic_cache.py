"""Semantic answer cache (SEMANTIC_CACHE = off | plain | entity).

plain  : hit when cosine(query, cached query) >= CACHE_THRESHOLD.
entity : additionally requires the extracted slots {college, branch, community,
         year, metric} to be identical. This blocks "near-duplicate" hits such
         as "BC cutoff for CSE" vs "BCM cutoff for CSE", whose embeddings are
         almost the same but whose answers differ.

Both modes also require the same student context (calculated cutoff and
profile slots, see rag_service.make_answer_cache_key), so one student's
personalised answer is never served to another.

The cache is in-process memory (like the exact-match cache): per worker,
cleared on restart, TTL 1 h, at most 500 entries.
"""

from __future__ import annotations

import math
import re
import time
from dataclasses import dataclass, field

from api.core.config import settings

SEMANTIC_CACHE_MODES = ("off", "plain", "entity")
SEMANTIC_CACHE_TTL_SECONDS = 3600
SEMANTIC_CACHE_MAX_ENTRIES = 500

Slots = dict[str, tuple[str, ...]]

_COMMUNITIES = ["BCM", "MBC", "SCA", "OC", "BC", "SC", "ST"]

# alias -> canonical branch. Longest alias wins (alternation sorted by length).
_BRANCH_ALIASES = {
    "computer science and business systems": "CSBS",
    "csbs": "CSBS",
    "computer science and design": "CSD",
    "csd": "CSD",
    "cyber security": "CYBER",
    "cyber": "CYBER",
    "artificial intelligence and data science": "AIDS",
    "ai&ds": "AIDS",
    "ai & ds": "AIDS",
    "aids": "AIDS",
    "artificial intelligence and machine learning": "AIML",
    "ai&ml": "AIML",
    "aiml": "AIML",
    "computer science": "CSE",
    "cse": "CSE",
    "electronics and communication": "ECE",
    "ece": "ECE",
    "electrical and electronics": "EEE",
    "eee": "EEE",
    "information technology": "IT",
    "mechatronics": "MCT",
    "mct": "MCT",
    "mechanical": "MECH",
    "mech": "MECH",
    "civil": "CIVIL",
    "biomedical": "BME",
    "bme": "BME",
}
_METRIC_ALIASES = {
    "cut-off": "cutoff",
    "cutoff": "cutoff",
    "closing mark": "cutoff",
    "rank": "rank",
    "tuition": "fees",
    "fees": "fees",
    "fee": "fees",
    "hostel": "hostel",
    "placement": "placement",
    "package": "placement",
    "ctc": "placement",
    "intake": "seats",
    "seats": "seats",
    "seat": "seats",
    "documents": "documents",
    "certificates": "documents",
}


def _longest_first(aliases: list[str]) -> re.Pattern[str]:
    alts = sorted(aliases, key=len, reverse=True)
    return re.compile(
        r"(?<![A-Za-z0-9])("
        + "|".join(re.escape(a) for a in alts)
        + r")(?![A-Za-z0-9])",
        re.IGNORECASE,
    )


_COMMUNITY_RE = _longest_first(_COMMUNITIES)
_BRANCH_RE = _longest_first(list(_BRANCH_ALIASES))
_METRIC_RE = _longest_first(list(_METRIC_ALIASES))
_IT_RE = re.compile(r"(?<![A-Za-z0-9])IT(?![A-Za-z0-9])")  # capitals only
_YEAR_RE = re.compile(r"\b(20\d{2})(?:\s*-\s*(20\d{2}|\d{2}))?\b")


def parse_slots(text: str) -> Slots:
    """Extract {college, branch, community, year, metric} as sorted tuples.

    Matching is longest-first, so "BCM" is never read as "BC" and "computer
    science and business systems" is CSBS, not CSE.
    """
    from api.services.rag_service import detect_college_keywords

    communities = {m.group(1).upper() for m in _COMMUNITY_RE.finditer(text)}
    branches = {_BRANCH_ALIASES[m.group(1).lower()] for m in _BRANCH_RE.finditer(text)}
    if _IT_RE.search(text):
        branches.add("IT")
    metrics = {_METRIC_ALIASES[m.group(1).lower()] for m in _METRIC_RE.finditer(text)}
    years = set()
    for m in _YEAR_RE.finditer(text):
        start, end = m.group(1), m.group(2)
        if end:
            end = end if len(end) == 4 else start[:2] + end
            years.add(f"{start}-{end}")
        else:
            years.add(start)
    return {
        "college": tuple(sorted(detect_college_keywords(text))),
        "branch": tuple(sorted(branches)),
        "community": tuple(sorted(communities)),
        "year": tuple(sorted(years)),
        "metric": tuple(sorted(metrics)),
    }


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


@dataclass
class CacheEntry:
    query: str
    vector: list[float]
    slots: Slots
    context_key: str
    answer: str
    sources: list[str]
    created: float = field(default_factory=time.time)


@dataclass
class CacheHit:
    entry: CacheEntry
    similarity: float


class SemanticCache:
    def __init__(
        self,
        ttl_seconds: int = SEMANTIC_CACHE_TTL_SECONDS,
        max_entries: int = SEMANTIC_CACHE_MAX_ENTRIES,
    ) -> None:
        self.ttl_seconds = ttl_seconds
        self.max_entries = max_entries
        self.entries: list[CacheEntry] = []

    def clear(self) -> None:
        self.entries.clear()

    def _evict_expired(self) -> None:
        now = time.time()
        self.entries = [e for e in self.entries if now - e.created < self.ttl_seconds]

    def lookup(
        self,
        vector: list[float],
        slots: Slots,
        context_key: str,
        mode: str,
        threshold: float,
    ) -> CacheHit | None:
        """Best entry with cosine >= threshold (and equal slots in entity mode)."""
        if mode == "off":
            return None
        self._evict_expired()
        best: CacheHit | None = None
        for entry in self.entries:
            if entry.context_key != context_key:
                continue
            if mode == "entity" and entry.slots != slots:
                continue
            sim = cosine(vector, entry.vector)
            if sim >= threshold and (best is None or sim > best.similarity):
                best = CacheHit(entry, sim)
        return best

    def store(
        self,
        query: str,
        vector: list[float],
        slots: Slots,
        context_key: str,
        answer: str,
        sources: list[str],
    ) -> None:
        self._evict_expired()
        if len(self.entries) >= self.max_entries:
            self.entries.sort(key=lambda e: e.created)
            self.entries.pop(0)
        self.entries.append(
            CacheEntry(query, vector, slots, context_key, answer, list(sources))
        )


semantic_cache = SemanticCache()


def semantic_cache_mode() -> str:
    mode = (settings.SEMANTIC_CACHE or "off").strip().lower()
    if mode not in SEMANTIC_CACHE_MODES:
        raise ValueError(
            f"SEMANTIC_CACHE must be one of {SEMANTIC_CACHE_MODES}, got {mode!r}"
        )
    return mode
