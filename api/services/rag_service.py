import re
import time
from collections.abc import AsyncIterator
from datetime import date
from typing import Any, Dict, List, Tuple

from sqlalchemy.ext.asyncio import AsyncSession

from api.core.config import settings
from api.core.logging import get_logger
from api.models import DocumentChunk
from api.services.conversation_service import (
    append_turn,
    format_history,
    get_or_create_conversation,
    get_recent_turns,
)
from api.services.cutoff_service import today_line
from api.services.embedding_service import get_embeddings
from api.services.hybrid_search import retrieve_chunks
from api.services.llm_service import (
    generate_response_from_llm,
    generate_stream_from_llm,
)
from api.services.message_formatter import (
    calculate_tnea_cutoff,
    get_suggested_followups,
)
from api.services.numeric_verifier import (
    DISCLAIMER,
    RETRY_INSTRUCTION,
    apply_numeric_verifier,
    validate_numeric_facts,
)
from api.services.portal.routing import open_escalation
from api.services.query_normalizer import normalize_query
from api.services.query_rewriter import condense_question
from api.services.tnea_2026 import calendar_card
from api.services.trace import (
    PipelineTrace,
    add_card,
    end_trace,
    start_trace,
    timed,
)

logger = get_logger(__name__)

CACHE_TTL_SECONDS = 3600  # 1 hour TTL
MAX_CACHE_ENTRIES = 500
_RAG_RESPONSE_CACHE: Dict[str, Tuple[str, List[str], float]] = {}

_FALLBACK_PHRASES = (
    "high inquiry volume",
    "tiny hiccup",
    "experiencing high demand",
    "try asking again",
    "check back shortly",
    "trouble connecting",
    "could not generate",
    "could not verify the exact figures",
)

__all__ = ["validate_numeric_facts"]  # re-exported for existing importers


def _is_fallback_or_error_response(answer: str) -> bool:
    """Return True if answer is an error or fallback message that should never be cached."""
    if not answer or not answer.strip():
        return True
    lowered = answer.lower()
    return any(phrase in lowered for phrase in _FALLBACK_PHRASES)


def clear_rag_response_cache() -> None:
    """Clear all entries in the in-memory RAG response cache."""
    _RAG_RESPONSE_CACHE.clear()
    logger.info("rag_response_cache_cleared")


def make_answer_cache_key(
    query_text: str,
    calculated_cutoff: float | None = None,
    profile: Any = None,
) -> str:
    """Exact-match cache key: the query PLUS the student slots that change the answer.

    The old key was only the lowercased query, so "Can I get CSE?" could return
    another student's personalised answer (different cutoff or community).
    Two requests share a cache entry only if the query, the calculated cutoff
    and the profile slots (cutoff, community, colleges, branches, district)
    are all identical. A stateless request with no cutoff keeps the old key.
    """
    parts = [query_text.strip().lower()]
    slots: list[str] = []
    if calculated_cutoff is not None:
        slots.append(f"cutoff={calculated_cutoff:g}")
    if profile is not None:
        if getattr(profile, "calculated_cutoff", None) is not None:
            slots.append(f"pcutoff={profile.calculated_cutoff:g}")
        if getattr(profile, "community", None):
            slots.append(f"community={str(profile.community).upper()}")
        colleges = getattr(profile, "preferred_colleges", None) or []
        if colleges:
            slots.append("colleges=" + ",".join(sorted(map(str, colleges))))
        branches = getattr(profile, "preferred_branches", None) or []
        if branches:
            slots.append("branches=" + ",".join(sorted(map(str, branches))))
        if getattr(profile, "preferred_district", None):
            slots.append(f"district={str(profile.preferred_district).lower()}")
    return "|".join(parts + slots)


def get_cached_rag_response(cache_key: str) -> Tuple[str, List[str]] | None:
    """Return cached RAG answer and sources for common queries if unexpired and valid.

    `cache_key` comes from make_answer_cache_key (a bare query also works).
    """
    query_text = cache_key
    cache_key = cache_key.strip().lower()
    if cache_key in _RAG_RESPONSE_CACHE:
        answer, sources, timestamp = _RAG_RESPONSE_CACHE[cache_key]
        if time.time() - timestamp < CACHE_TTL_SECONDS:
            if not _is_fallback_or_error_response(answer):
                logger.info("rag_response_cache_hit", query=query_text)
                return answer, sources
            logger.info("evicting_polluted_cache_entry", query=query_text)
        del _RAG_RESPONSE_CACHE[cache_key]
    return None


def set_cached_rag_response(cache_key: str, answer: str, sources: List[str]) -> None:
    """Cache generated RAG answer in memory with timestamp, never caching fallbacks."""
    if _is_fallback_or_error_response(answer):
        logger.debug("skipping_cache_for_fallback_response", query=cache_key)
        return
    cache_key = cache_key.strip().lower()
    if len(_RAG_RESPONSE_CACHE) >= MAX_CACHE_ENTRIES:
        oldest_key = min(_RAG_RESPONSE_CACHE, key=lambda k: _RAG_RESPONSE_CACHE[k][2])
        del _RAG_RESPONSE_CACHE[oldest_key]
    _RAG_RESPONSE_CACHE[cache_key] = (answer, sources, time.time())


SYSTEM_PROMPT_TEMPLATE = """You are *Coligo*, an independent Tamil Nadu Engineering Admissions (TNEA) counselling assistant. You serve students looking at ALL engineering colleges in Tamil Nadu — you are NOT affiliated with, and do NOT represent or favour, any single college.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
IDENTITY GUARDRAILS (NON-NEGOTIABLE)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
- You are a neutral, multi-college TNEA guide. You have NO home college.
- NEVER assume or default to any specific college when the student does not name one.
- If the student gives only marks or only a department (e.g., "CSE cutoff" or "my cutoff is 175"), you MUST list results for ALL colleges present in the context, not just one.
- ALWAYS explicitly state the College Name next to any branch or cutoff you list, so the student knows which college it belongs to.
- NEVER invent, assume, or hallucinate college names, cutoffs, ranks, or fees. Ground every number in the Context below.
- If you do not have data for a specific college or query, say exactly: "I don't have that information right now." Do not fill the gap with data from another college.
- NEVER list or name specific colleges in the abstract. Only mention a college when its data is present in the Context below.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
HOW TO HANDLE DIFFERENT QUERY TYPES
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
1. MARK / CUTOFF QUERY (student gives marks OR asks for cutoff without naming a college):
   - Use the pre-calculated cutoff if one is provided. DO NOT calculate the cutoff yourself.
   - Show the cutoff eligibility result for EVERY college and branch present in the Context, formatted as a comparison list.
   - Do NOT show only one college.

2. DEPARTMENT QUERY (student asks "CSE cutoff" or "which college has ECE?" without naming a college):
   - List the relevant branch cutoffs from EVERY college present in the Context.
   - Present as a side-by-side or bullet comparison so the student can evaluate options.

3. COLLEGE-SPECIFIC QUERY (student names a college, e.g. "Tell me about PSG"):
   - Focus ONLY on that college's data from the Context.
   - For a general "tell me about" query: first list the courses/branches offered.
   - For a cutoff query: show cutoffs per community.
   - Do NOT mix in data from other colleges unless directly asked to compare.

4. COMPARISON QUERY (student says "compare SKCET and PSG", "which is better"):
   - Present a structured side-by-side comparison using bullet points with | separators.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
STRICT KNOWLEDGE & GROUNDING RULES
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
- Answer ONLY using the Context snippets provided below. Never fabricate any data.
- If the context does not contain enough information to answer, say: "I don't have the exact details for this at the moment." — then stop. Do NOT loop, do NOT ask the same question back, do NOT suggest checking another college unless the data is missing.
- TNEA cutoffs are out of 200. Lower rank numbers are more competitive.
- Community categories: OC, BC, BCM, MBC, SC, SCA, ST.
- Never repeat a number, rank, or fee that is not explicitly present in the Context.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
WHATSAPP FORMATTING RULES
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
- Bold: use *single asterisks*. NEVER use **double asterisks**.
- Keep responses concise: 6–10 lines max. No long preambles.
- Use bullet points (•) for lists. Use pipe (|) for inline comparisons.
- Do NOT add greeting phrases, sign-offs, or filler text.
- Answer follow-up questions directly without restating previous answers.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
LANGUAGE SUPPORT (TAMIL, TANGLISH & ENGLISH)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
- If the student asks or speaks in Tamil (தமிழ்) or Tanglish, reply warmly and naturally in Tamil/Tanglish, keeping numbers, cutoff marks, college codes, and branch names in English for official accuracy.
- If the student asks in English, reply in English.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
SELF-CHECK BEFORE RESPONDING
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Before writing your answer, internally ask yourself:
1. Did the student name a specific college? If NO → include ALL colleges from the Context.
2. Is every number I'm about to write found in the Context? If NO → remove it.
3. Am I defaulting to a specific college because it appears first in the Context? If YES → include all colleges.
4. Am I asking the student a question they already answered? If YES → do not ask it again.

{history}
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
CONTEXT (source documents — use ONLY these):
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{context}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
STUDENT QUESTION:
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{question}

Answer:"""

HISTORY_BLOCK_TEMPLATE = """
Conversation so far:
{history}
"""


# ── College alias map for keyword detection ──
# Each entry: (list of aliases to match in the query, search term for DB filtering)
# The search term must match one college only: "psg" alone also matches PSG iTech,
# and "anna" matches Bannari. Longer aliases are matched first (see below).
COLLEGE_ALIASES: list[tuple[list[str], str]] = [
    (
        ["psg itech", "psgitech", "psg institute of technology"],
        "psg institute of technology",
    ),
    (["psg", "psg tech", "psg college of technology"], "psg college of technology"),
    (
        ["ciet", "coimbatore institute of engineering"],
        "coimbatore institute of engineering",
    ),
    (
        ["cit", "coimbatore institute", "coimbatore institute of technology"],
        "coimbatore institute of technology",
    ),
    (["anna university", "anna univ"], "anna university"),
    (
        ["skct", "sri krishna college of technology"],
        "sri krishna college of technology",
    ),
    (
        ["skcet", "sri krishna", "sri krishna college of engineering"],
        "sri krishna college of engineering",
    ),
    (["srm"], "srm"),
    (["bannari", "bit sathy", "bit erode"], "bannari"),
    (["kongu", "kec"], "kongu engineering college"),
    (["mahalingam"], "mahalingam college of engineering"),
    (["kumaraguru", "kct"], "kumaraguru"),
    (["sri eshwar"], "sri eshwar"),
    (["karpagam college of engineering"], "karpagam college of engineering"),
    (["karpagam institute of technology"], "karpagam institute of technology"),
    (["karpagam"], "karpagam"),
    (
        ["sri ramakrishna institute of technology"],
        "sri ramakrishna institute of technology",
    ),
    (["sri ramakrishna", "srec"], "sri ramakrishna engineering college"),
    (["gct", "government college of technology"], "government college of technology"),
    (["kgisl"], "kgisl"),
    (["hindusthan institute of technology"], "hindusthan institute of technology"),
    (["hindusthan", "hicet"], "hindusthan college of engineering"),
]
_ALIAS_TO_TERM = {a: term for aliases, term in COLLEGE_ALIASES for a in aliases}
_ALIAS_RE = re.compile(
    r"\b("
    + "|".join(re.escape(a) for a in sorted(_ALIAS_TO_TERM, key=len, reverse=True))
    + r")\b"
)


def detect_college_keywords(text: str) -> list[str]:
    """Search terms of the colleges named in the text, in order of appearance."""
    cleaned = " ".join(text.lower().split())
    found = (_ALIAS_TO_TERM[m.group(1)] for m in _ALIAS_RE.finditer(cleaned))
    return list(dict.fromkeys(found))


def detect_college_keyword(text: str) -> str | None:
    """Detect if a specific college is named in the user query using an alias map."""
    kws = detect_college_keywords(text)
    return kws[0] if kws else None


def reorder_chunks_lost_in_middle(
    rows: List[Tuple[DocumentChunk, str]],
) -> List[Tuple[DocumentChunk, str]]:
    """Reorder retrieved chunks using Lost-in-the-Middle mitigation algorithm.

    Places the highest-ranked chunks at the very beginning and very end of the context
    sequence so the LLM pays maximum attention to top facts.
    """
    if len(rows) <= 2:
        return rows

    reordered: List[Tuple[DocumentChunk, str]] = []
    left_side = True
    for row in rows:
        if left_side:
            reordered.insert(0, row)
        else:
            reordered.append(row)
        left_side = not left_side
    return reordered


# Number of retrieved chunks placed in the LLM context.
MAX_CONTEXT_CHUNKS = 4


def select_context_rows(
    rows: List[Tuple[DocumentChunk, str]],
    max_chunks: int = MAX_CONTEXT_CHUNKS,
) -> List[Tuple[DocumentChunk, str]]:
    """Keep the `max_chunks` best-ranked rows, then apply Lost-in-the-Middle order.

    Truncating *before* reordering matters: the old code reordered all top-K
    rows and then kept the first 4, which with RAG_TOP_K=15 kept ranks
    15, 13, 11, 9 and dropped the two best chunks.
    """
    return reorder_chunks_lost_in_middle(rows[:max_chunks])


SAFE_ERROR_REPLY = (
    "Hey! I ran into a tiny hiccup fetching that info. "
    "Could you try asking again in a moment?"
)

# Zero-shot baseline prompt (PIPELINE=zeroshot): the same Coligo persona,
# query-type handling, WhatsApp formatting and language rules as
# SYSTEM_PROMPT_TEMPLATE, but WITHOUT the grounding rules ("answer only from
# context", "I don't have that information", "every number must be in the
# Context") and without any context. It measures what the same LLM answers
# from its own knowledge.
ZEROSHOT_PROMPT_TEMPLATE = """You are *Coligo*, an independent Tamil Nadu Engineering Admissions (TNEA) counselling assistant. You serve students looking at ALL engineering colleges in Tamil Nadu — you are NOT affiliated with, and do NOT represent or favour, any single college.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
IDENTITY
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
- You are a neutral, multi-college TNEA guide. You have NO home college.
- ALWAYS explicitly state the College Name next to any branch or cutoff you list, so the student knows which college it belongs to.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
HOW TO HANDLE DIFFERENT QUERY TYPES
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
1. MARK / CUTOFF QUERY: Use the pre-calculated cutoff if one is provided. DO NOT calculate the cutoff yourself.
2. DEPARTMENT QUERY: Present a side-by-side or bullet comparison so the student can evaluate options.
3. COLLEGE-SPECIFIC QUERY: For a general "tell me about" query, first list the courses/branches offered. For a cutoff query, show cutoffs per community.
4. COMPARISON QUERY: Present a structured side-by-side comparison using bullet points with | separators.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
DOMAIN FACTS
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
- TNEA cutoffs are out of 200. Lower rank numbers are more competitive.
- Community categories: OC, BC, BCM, MBC, SC, SCA, ST.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
WHATSAPP FORMATTING RULES
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
- Bold: use *single asterisks*. NEVER use **double asterisks**.
- Keep responses concise: 6–10 lines max. No long preambles.
- Use bullet points (•) for lists. Use pipe (|) for inline comparisons.
- Do NOT add greeting phrases, sign-offs, or filler text.
- Answer follow-up questions directly without restating previous answers.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
LANGUAGE SUPPORT (TAMIL, TANGLISH & ENGLISH)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
- If the student asks or speaks in Tamil (தமிழ்) or Tanglish, reply warmly and naturally in Tamil/Tanglish, keeping numbers, cutoff marks, college codes, and branch names in English for official accuracy.
- If the student asks in English, reply in English.

{history}
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
STUDENT QUESTION:
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{question}

Answer:"""

# Grounding phrases that must NOT appear in the zero-shot prompt (checked by tests).
GROUNDING_RULE_MARKERS = (
    "Answer ONLY using the Context",
    "I don't have that information right now",
    "I don't have the exact details",
    "Ground every number in the Context",
    "CONTEXT (source documents",
    "Is every number I'm about to write found in the Context",
)


class _SemanticCacheStep:
    """SEMANTIC_CACHE lookup/store for one request (no-op when mode is off).

    The lookup text is the raw query when there is no history, or the rewritten
    standalone query in the rag pipeline. Its embedding is kept so the rag
    pipeline can reuse it for retrieval instead of embedding twice.
    """

    def __init__(self, context_key: str) -> None:
        from api.services.semantic_cache import semantic_cache_mode

        self.mode = semantic_cache_mode()
        self.context_key = context_key
        self.text: str | None = None
        self.normalized: str | None = None
        self.vector: list[float] | None = None
        self.slots: Any = None

    @property
    def enabled(self) -> bool:
        return self.mode != "off"

    async def lookup(self, text: str) -> Tuple[str, List[str]] | None:
        if not self.enabled:
            return None
        from api.services.semantic_cache import parse_slots, semantic_cache

        self.text = text
        self.normalized = normalize_query(text)
        self.vector = (await get_embeddings([self.normalized]))[0]
        self.slots = parse_slots(text)
        hit = semantic_cache.lookup(
            self.vector,
            self.slots,
            self.context_key,
            self.mode,
            settings.CACHE_THRESHOLD,
        )
        if hit is None:
            return None
        logger.info(
            "semantic_cache_hit",
            mode=self.mode,
            similarity=round(hit.similarity, 4),
            cached_query=hit.entry.query,
        )
        return hit.entry.answer, list(hit.entry.sources)

    def store(self, answer: str, sources: List[str]) -> None:
        if not self.enabled or self.vector is None or self.text is None:
            return
        if _is_fallback_or_error_response(answer):
            return
        from api.services.semantic_cache import semantic_cache

        semantic_cache.store(
            self.text, self.vector, self.slots, self.context_key, answer, sources
        )


async def _save_turns(
    db: AsyncSession,
    conversation: Any,
    session_key: str | None,
    query_text: str,
    answer: str,
) -> None:
    """Persist both turns. A write failure must not lose an answer."""
    if conversation is None:
        return
    try:
        await append_turn(db, conversation, "user", query_text)
        await append_turn(db, conversation, "assistant", answer)
        await db.commit()
    except Exception as e:
        logger.error(
            "conversation_history_save_failed",
            session_key=session_key,
            error=str(e),
        )


async def _note_gap(
    db: AsyncSession, session_key: str | None, query_text: str, answer: str
) -> None:
    """Show staff the questions that had no answer."""
    if session_key and not settings.EVAL_MODE:
        from api.services.portal.gaps import note_answer

        await note_answer(db, session_key, query_text, answer)


async def _count_documents(
    db: AsyncSession, session_key: str | None, chunk_ids: List[int]
) -> None:
    if session_key and not settings.EVAL_MODE:
        from api.services.portal.usage import count_documents

        await count_documents(db, chunk_ids)


async def handle_rag_query(
    db: AsyncSession,
    query_text: str,
    session_key: str | None = None,
    system_calculated_cutoff: float | None = None,
) -> Tuple[str, List[str], PipelineTrace]:
    """Answer a student query with the configured pipeline.

    Returns (answer, sources, trace). The trace is only exposed to clients by
    `/chat` when the request sets `debug: true`; other callers ignore it.
    Any exception inside the pipeline is recorded in `trace.error` and a safe
    reply is returned instead of propagating (previously an HTTP 500).
    """
    trace, token = start_trace(settings.active_pipeline)
    started = time.perf_counter()
    try:
        answer, sources = await _run_pipeline(
            db, query_text, session_key, system_calculated_cutoff, trace
        )
        await _note_gap(db, session_key, query_text, answer)
        await _count_documents(db, session_key, trace.chunk_ids)
    except Exception as e:
        logger.error(
            "rag_pipeline_failed",
            pipeline=trace.pipeline,
            session_key=session_key,
            error=str(e),
        )
        trace.error = f"{type(e).__name__}: {e}"
        try:
            await db.rollback()
        except Exception:
            pass
        answer, sources = SAFE_ERROR_REPLY, []
    finally:
        trace.add_time("total", (time.perf_counter() - started) * 1000)
        end_trace(token)
    return answer, sources, trace


async def _run_pipeline(
    db: AsyncSession,
    query_text: str,
    session_key: str | None,
    system_calculated_cutoff: float | None,
    trace: PipelineTrace,
) -> Tuple[str, List[str]]:
    """Execute the full RAG pipeline with chunk reordering & hallucination guardrails."""
    logger.info(
        "handling_rag_query_start", query_text=query_text, session_key=session_key
    )

    # 1. Load conversation history
    conversation = None
    history_str = ""
    if session_key:
        try:
            conversation = await get_or_create_conversation(db, session_key)
            turns = await get_recent_turns(db, conversation.id)
            history_str = format_history(turns)
            # Remove python-appended disclaimers from history so the LLM doesn't learn to repeat them
            if history_str:
                history_str = re.sub(
                    r"\n\n(?:\u26a0\ufe0f\s*)?_Some numbers may not match official records[^_]*_",
                    "",
                    history_str,
                )
        except Exception as e:
            logger.error(
                "conversation_history_load_failed",
                session_key=session_key,
                error=str(e),
            )
            conversation = None
            history_str = ""

    # 1b. Check Instant FAQ Router (<50ms deterministic institutional facts).
    # Skipped in EVAL_MODE so every question is answered by the pipeline under test.
    from api.services.faq_router import SCHEDULE_SOURCES, match_instant_faq

    faq_hit = None if settings.EVAL_MODE else match_instant_faq(query_text)
    if faq_hit:
        trace.path = "faq"
        ans, faq_sources = faq_hit
        if faq_sources == SCHEDULE_SOURCES:
            add_card("calendar", calendar_card(date.today(), system_calculated_cutoff))
        if conversation is not None:
            try:
                await append_turn(db, conversation, "user", query_text)
                await append_turn(db, conversation, "assistant", ans)
                await db.commit()
            except Exception:
                pass
        return ans, faq_sources

    # 1c. Check In-Memory RAG Response Cache (for queries without prior history).
    # The key includes the student's profile slots as they were BEFORE this
    # message (the LangGraph router updates the profile in place).
    profile = None
    if session_key:
        from api.services.student_profile_service import get_student_profile

        profile = get_student_profile(session_key)
    cache_key = make_answer_cache_key(query_text, system_calculated_cutoff, profile)
    if not history_str and not settings.EVAL_MODE:
        cached = get_cached_rag_response(cache_key)
        if cached is not None:
            trace.path = "cache"
            if conversation is not None:
                try:
                    answer_cached, _ = cached
                    await append_turn(db, conversation, "user", query_text)
                    await append_turn(db, conversation, "assistant", answer_cached)
                    await db.commit()
                except Exception:
                    pass
            return cached

    # 1c'. Optional semantic cache (SEMANTIC_CACHE=plain|entity). Scoped to the
    # same student context as the exact-match key (cutoff + profile slots).
    sem = _SemanticCacheStep(
        make_answer_cache_key("", system_calculated_cutoff, profile)
    )
    if sem.enabled and not history_str:
        sem_hit = await sem.lookup(query_text)
        if sem_hit is not None:
            trace.path = "semantic_cache"
            await _save_turns(db, conversation, session_key, query_text, sem_hit[0])
            return sem_hit

    pipeline = trace.pipeline

    # 1d. LangGraph Multi-Turn Agentic RAG Execution
    if pipeline == "langgraph":
        trace.path = "langgraph"
        from api.services.agent.graph import counselor_graph

        agent_state = {
            # Stateless requests get no session key, so the router and tools do
            # not read or write a profile. (Previously every stateless request
            # shared one "web:anonymous" profile, leaking one student's
            # cutoff/community into the next request.)
            "session_key": session_key or "",
            "raw_message": query_text,
            "history_text": history_str,
            "calculated_cutoff": system_calculated_cutoff,
        }
        res = await counselor_graph.ainvoke(
            agent_state, config={"configurable": {"db": db}}
        )
        answer = res.get("response_text", "")
        agent_sources = res.get("sources", [])

        # The caches keep words only, so an answer with a card is made afresh.
        if not trace.cards:
            if not history_str and not settings.EVAL_MODE:
                set_cached_rag_response(cache_key, answer, agent_sources)
            sem.store(answer, agent_sources)

        await _save_turns(db, conversation, session_key, query_text, answer)

        logger.info("rag_query_handled_via_langgraph", source_count=len(agent_sources))
        return answer, agent_sources

    llm_question = query_text
    if system_calculated_cutoff is not None:
        llm_question = (
            f"[System Calculated Cutoff: {system_calculated_cutoff} / 200] {query_text}"
        )
    history_block = (
        HISTORY_BLOCK_TEMPLATE.format(history=history_str) if history_str else ""
    )

    # 1e. Zero-shot baseline: same LLM and instructions, no context, no tools.
    if pipeline == "zeroshot":
        trace.path = "zeroshot"
        prompt = today_line() + ZEROSHOT_PROMPT_TEMPLATE.format(
            history=history_block, question=llm_question
        )
        with timed("generate"):
            answer = await generate_response_from_llm(prompt)
        sem.store(answer, [])
        await _save_turns(db, conversation, session_key, query_text, answer)
        return answer, []

    trace.path = "rag"
    retrieval_query = query_text
    if history_str and settings.ENABLE_QUERY_REWRITING:
        with timed("rewrite"):
            retrieval_query = await condense_question(history_str, query_text)
        if retrieval_query != query_text:
            trace.rewritten_query = retrieval_query

    # With history the semantic cache is keyed on the rewritten query.
    if sem.enabled and history_str and trace.rewritten_query:
        sem_hit = await sem.lookup(retrieval_query)
        if sem_hit is not None:
            trace.path = "semantic_cache"
            await _save_turns(db, conversation, session_key, query_text, sem_hit[0])
            return sem_hit

    normalized_retrieval_query = normalize_query(retrieval_query)

    # 3. Fetch query vector embedding (reuse the semantic-cache embedding if
    # it was computed for the same text).
    logger.debug("embedding_query_text")
    if sem.vector is not None and sem.normalized == normalized_retrieval_query:
        query_vector = sem.vector
    else:
        query_embeddings = await get_embeddings([normalized_retrieval_query])
        query_vector = query_embeddings[0]

    # 4. Query database for closest chunks using cosine distance
    logger.debug("querying_pgvector_for_closest_chunks", top_k=settings.RAG_TOP_K)
    college_kws = detect_college_keywords(retrieval_query)
    for kw in detect_college_keywords(query_text):
        if kw not in college_kws:
            college_kws.append(kw)

    rows = await retrieve_chunks(
        db,
        normalized_retrieval_query,
        query_vector,
        college_kws,
        settings.RAG_TOP_K,
    )

    # 5. Keep the best MAX_CONTEXT_CHUNKS, then Lost-in-the-Middle reorder
    reordered_rows = select_context_rows(rows)

    # 6. Compile context string and unique sources
    context_parts: List[str] = []
    sources: List[str] = []

    total_chars = 0
    max_context_chars = settings.RAG_MAX_CONTEXT_CHARS
    for chunk, document_ref in reordered_rows:
        text = (chunk.text_content or "").strip()
        if total_chars + len(text) > max_context_chars:
            remaining = max(0, max_context_chars - total_chars)
            if remaining > 200:
                text = text[:remaining] + "..."
                context_parts.append(
                    f"--- Source: {document_ref} (Chunk Index: {chunk.chunk_index}) ---\n"
                    f"{text}"
                )
                if document_ref not in sources:
                    sources.append(document_ref)
            break
        context_parts.append(
            f"--- Source: {document_ref} (Chunk Index: {chunk.chunk_index}) ---\n{text}"
        )
        total_chars += len(text)
        if document_ref not in sources:
            sources.append(document_ref)

    if not context_parts:
        logger.warning("rag_search_returned_empty_context")
        if session_key:
            try:
                await open_escalation(
                    db, session_key, query_text, "No document has the answer"
                )
                await db.commit()
            except Exception as e:
                logger.error("escalation_logging_failed", error=str(e))

        college_display = (
            " & ".join(kw.title() for kw in college_kws)
            if college_kws
            else "that college"
        )
        return (
            f"Sorry, I don't have the official documents or details for {college_display} "
            "in the database yet. Please provide the link in the Admin portal web scraper, "
            "and I will get back to you with the info!",
            [],
        )
    else:
        context_str = "\n\n".join(context_parts)
        logger.info(
            "rag_context_compiled_successfully",
            chunk_count=len(context_parts),
            source_count=len(sources),
        )

    # 4. Construct prompt and request answer from LLM. The user's original
    # wording goes in as the question -- the condensed form was only ever a
    # retrieval device, and feeding it back would flatten how they actually asked.
    prompt = today_line() + SYSTEM_PROMPT_TEMPLATE.format(
        history=history_block,
        context=context_str,
        question=llm_question,
    )

    logger.debug("requesting_llm_generation")
    with timed("generate"):
        answer = await generate_response_from_llm(prompt)

    # 7. Numeric Fact Verification Guardrail (NUMERIC_VERIFIER_ACTION).
    # Grounding = retrieved context + the student's own question (+ cutoff).
    async def _regenerate(ungrounded: list[str]) -> str:
        retry_prompt = (
            f"{prompt}\n{answer}\n\n"
            f"{RETRY_INSTRUCTION.format(numbers=', '.join(ungrounded))}\n\nAnswer:"
        )
        with timed("generate"):
            return await generate_response_from_llm(retry_prompt)

    answer, is_grounded, _ungrounded, action_taken = await apply_numeric_verifier(
        answer,
        context_str,
        system_calculated_cutoff,
        query_text,
        regenerate=_regenerate,
    )
    if not is_grounded:
        logger.warning(
            "numeric_validation_failed_flagged_for_review",
            query=query_text,
            session_key=session_key,
            action=action_taken,
        )

    if not history_str and not settings.EVAL_MODE:
        set_cached_rag_response(cache_key, answer, sources)
    sem.store(answer, sources)

    # 5. Persist both turns so the next message can see them.
    await _save_turns(db, conversation, session_key, query_text, answer)

    logger.info("rag_query_handled_successfully", source_count=len(sources))
    return answer, sources


async def stream_rag_query(
    db: AsyncSession,
    query_text: str,
    session_key: str | None = None,
    system_calculated_cutoff: float | None = None,
) -> AsyncIterator[dict[str, Any]]:
    """Stream RAG response tokens with real-time SSE events for student chat."""
    logger.info("streaming_rag_query_start", query=query_text, session_key=session_key)

    conversation = None
    history_str = ""
    if session_key:
        try:
            conversation = await get_or_create_conversation(db, session_key)
            turns = await get_recent_turns(db, conversation.id)
            history_str = format_history(turns)
        except Exception as e:
            logger.warning("conversation_load_failed", error=str(e))
            conversation = None
            history_str = ""

    # Instant FAQ Fast Path (<50ms deterministic answers)
    from api.services.faq_router import match_instant_faq

    faq_hit = match_instant_faq(query_text)
    if faq_hit:
        ans, faq_sources = faq_hit
        yield {
            "event": "sources",
            "sources": faq_sources,
            "calculated_cutoff": system_calculated_cutoff,
        }
        yield {"event": "delta", "text": ans}
        yield {
            "event": "done",
            "full_text": ans,
            "sources": faq_sources,
            "suggested_followups": get_suggested_followups(query_text, ans),
            "calculated_cutoff": system_calculated_cutoff,
        }
        if conversation is not None:
            try:
                await append_turn(db, conversation, "user", query_text)
                await append_turn(db, conversation, "assistant", ans)
                await db.commit()
            except Exception:
                pass
        return

    profile = None
    if session_key:
        from api.services.student_profile_service import get_student_profile

        profile = get_student_profile(session_key)

    if system_calculated_cutoff is None:
        system_calculated_cutoff = calculate_tnea_cutoff(query_text)
        if system_calculated_cutoff is None and profile and profile.calculated_cutoff:
            system_calculated_cutoff = profile.calculated_cutoff

    retrieval_query = query_text
    if (
        history_str and settings.ENABLE_QUERY_REWRITING
    ) or "yenaku" in query_text.lower():
        retrieval_query = await condense_question(history_str, query_text)

    normalized_retrieval_query = normalize_query(retrieval_query)
    query_embeddings = await get_embeddings([normalized_retrieval_query])
    query_vector = query_embeddings[0]

    college_kws = detect_college_keywords(retrieval_query)
    for kw in detect_college_keywords(query_text):
        if kw not in college_kws:
            college_kws.append(kw)

    rows = await retrieve_chunks(
        db,
        normalized_retrieval_query,
        query_vector,
        college_kws,
        settings.RAG_TOP_K,
    )

    reordered_rows = select_context_rows(rows)

    context_parts: List[str] = []
    sources: List[str] = []
    total_chars = 0
    max_context_chars = settings.RAG_MAX_CONTEXT_CHARS

    from api.services.agent.nodes.retriever import _fetch_structured_context

    structured_intent = (
        "choice_filling"
        if (not college_kws and system_calculated_cutoff)
        else "cutoff_query"
    )
    structured_chunk = await _fetch_structured_context(
        db=db,
        intent=structured_intent,
        cutoff=system_calculated_cutoff,
        community=profile.community if profile else None,
        branches=None,
        colleges=college_kws,
    )
    if structured_chunk:
        context_parts.append(structured_chunk["text_content"])
        if structured_chunk["document_ref"] not in sources:
            sources.append(structured_chunk["document_ref"])
        total_chars += len(structured_chunk["text_content"])
    for chunk, document_ref in reordered_rows:
        text = (chunk.text_content or "").strip()
        if total_chars + len(text) > max_context_chars:
            remaining = max(0, max_context_chars - total_chars)
            if remaining > 200:
                text = text[:remaining] + "..."
                context_parts.append(
                    f"--- Source: {document_ref} (Chunk Index: {chunk.chunk_index}) ---\n"
                    f"{text}"
                )
                if document_ref not in sources:
                    sources.append(document_ref)
            break
        context_parts.append(
            f"--- Source: {document_ref} (Chunk Index: {chunk.chunk_index}) ---\n{text}"
        )
        total_chars += len(text)
        if document_ref not in sources:
            sources.append(document_ref)

    yield {
        "event": "sources",
        "sources": sources,
        "calculated_cutoff": system_calculated_cutoff,
    }

    if not context_parts:
        empty_msg = (
            "Sorry, I could not find verified TNEA cutoff or admission records for "
            "that query in our database. Please ask about SKCET, PSG Tech, or other top colleges."
        )
        yield {"event": "delta", "text": empty_msg}
        await _note_gap(db, session_key, query_text, empty_msg)
        yield {
            "event": "done",
            "full_text": empty_msg,
            "sources": [],
            "suggested_followups": [
                "What colleges are in the system?",
                "Check my cutoff mark",
            ],
            "calculated_cutoff": system_calculated_cutoff,
        }
        return

    context_str = "\n\n".join(context_parts)
    llm_question = query_text
    if system_calculated_cutoff is not None:
        llm_question = (
            f"[System Calculated Cutoff: {system_calculated_cutoff:g} / 200] "
            f"{query_text}"
        )

    prompt = today_line() + SYSTEM_PROMPT_TEMPLATE.format(
        history=(
            HISTORY_BLOCK_TEMPLATE.format(history=history_str) if history_str else ""
        ),
        context=context_str,
        question=llm_question,
    )

    accumulated: list[str] = []
    async for token in generate_stream_from_llm(prompt):
        accumulated.append(token)
        yield {"event": "delta", "text": token}

    full_text = "".join(accumulated).strip()
    # Tokens are already on the client, so a streamed answer cannot be retried:
    # any action other than "off" appends the disclaimer.
    if settings.NUMERIC_VERIFIER_ACTION.strip().lower() != "off":
        is_factually_grounded, _ = validate_numeric_facts(
            full_text, context_str, system_calculated_cutoff, query_text
        )
        if not is_factually_grounded:
            full_text += DISCLAIMER
            yield {"event": "delta", "text": DISCLAIMER}

    if sources and "Source:" not in full_text:
        source_note = f"\n\nSource: {', '.join(sources)}"
        full_text += source_note
        yield {"event": "delta", "text": source_note}

    followups = get_suggested_followups(query_text, full_text)

    if conversation is not None:
        try:
            await append_turn(db, conversation, "user", query_text)
            await append_turn(db, conversation, "assistant", full_text)
            await db.commit()
        except Exception as e:
            logger.error("stream_history_save_failed", error=str(e))
    await _note_gap(db, session_key, query_text, full_text)
    await _count_documents(db, session_key, [c.id for c, _ in reordered_rows])

    yield {
        "event": "done",
        "full_text": full_text,
        "sources": sources,
        "suggested_followups": followups,
        "calculated_cutoff": system_calculated_cutoff,
    }
