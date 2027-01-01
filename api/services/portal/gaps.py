"""Questions the assistant could not answer, for staff to fill."""

import re
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from api.core.access import AccessScope
from api.core.exceptions import BadRequestError, ResourceNotFoundError
from api.core.logging import get_logger
from api.models import CollegeDocument, Conversation, ConversationMessage, KnowledgeGap
from api.models.knowledge import GapStatus
from api.schemas.portal import GapItem, GapPage
from api.services.portal.audit import record
from api.services.portal.documents import college_names
from api.services.portal.routing import (
    CollegeNames,
    college_of,
    match_college,
    portal_college_names,
)
from api.services.rag_service import detect_college_keywords

logger = get_logger(__name__)

# How the assistant says that it does not know. Its prompts ask for the first
# wording; the others are what the models write instead.
_THINGS = r"(?:mention|information|info|details?|data|records?|figures?)"
_UNANSWERED = re.compile(
    r"\bI (?:do not|don['’]t|could not|couldn['’]t|cannot|can['’]t) "
    r"(?:currently )?(?:have|find|locate)\b"
    r"(?! (?:a )?(?:direct|personal|feelings))"
    rf"|\b(?:there (?:is|are)|contains?|found|have|has) no (?:\w+ ){{0,2}}{_THINGS}\b"
    r"|\b(?:documents?|context|data|records?|brochures?|information) "
    r"(?:provided |available )?(?:do|does)(?: not|n['’]t) "
    r"(?:\w+ )?(?:mention|contain|include|specify|list|cover|provide|state)\b"
    r"|\b(?:is|are) not (?:\w+ )?"
    r"(?:mentioned|specified|listed|available|provided|included)"
    r" (?:in|within) (?:the|our|my|any) "
    r"|\bnot available in the (?:provided|official) ",
    re.IGNORECASE,
)
_FILLER = frozenset(
    "a an the is are was were be to for of in on at and or i me my we you your "
    "what which when where who how can could do does did will would please tell "
    "about give there any have has it this that need know want".split()
)
# Phone numbers, e-mail addresses and other long numbers are not kept.
_PERSONAL = re.compile(r"\S+@\S+\.\S+|\+?\d(?:[ -]?\d){7,}")


def is_unanswered(answer: str) -> bool:
    return bool(_UNANSWERED.search(answer))


def match_key(question: str) -> str:
    """The same question in another word order gets the same key."""
    words = set(re.findall(r"\w+", question.lower())) - _FILLER
    return " ".join(sorted(words))[:300]


def _about_another(names: CollegeNames, question: str) -> bool:
    """A chat about one college can turn to another that is not in the portal;
    that question is not for the first one's staff."""
    return match_college(names, question) is None and bool(
        detect_college_keywords(question)
    )


async def _count(
    db: AsyncSession, college_id: int | None, question: str, when: datetime
) -> None:
    question = _PERSONAL.sub("…", " ".join(question.split()))[:500]
    key = match_key(question)
    if not key:
        return
    same_college = (
        KnowledgeGap.college_id.is_(None)
        if college_id is None
        else KnowledgeGap.college_id == college_id
    )
    stmt = select(KnowledgeGap).where(same_college, KnowledgeGap.match_key == key)
    gap = (await db.execute(stmt)).scalars().first()
    if gap is None:
        db.add(
            KnowledgeGap(
                college_id=college_id,
                question=question,
                match_key=key,
                first_seen=when,
                last_seen=when,
            )
        )
    else:
        gap.times += 1
        gap.last_seen = max(gap.last_seen, when)
        if gap.status == GapStatus.ANSWERED:
            # The document did not help: put it back on the list.
            gap.status, gap.closed_by_name = GapStatus.OPEN, None
    await db.flush()


async def note_answer(
    db: AsyncSession, session_key: str, question: str, answer: str
) -> None:
    """Keep the question if it was not answered. Never disturbs the chat."""
    if is_unanswered(answer):
        await note_question(db, session_key, question)


async def note_question(db: AsyncSession, session_key: str, question: str) -> None:
    try:
        async with db.begin_nested():
            college_id = await college_of(db, session_key, question)
            if college_id and _about_another(await portal_college_names(db), question):
                college_id = None
            await _count(db, college_id, question, datetime.now(timezone.utc))
        await db.commit()
    except Exception as e:
        logger.warning("knowledge_gap_not_saved", error=str(e))


async def backfill(sessions: async_sessionmaker[AsyncSession], days: int = 90) -> None:
    """Once, while the list is empty: collect gaps from earlier chats."""
    try:
        async with sessions() as db:
            if (await db.execute(select(KnowledgeGap.id).limit(1))).scalar():
                return
            previous = (
                func.lag(ConversationMessage.content)
                .over(
                    partition_by=ConversationMessage.conversation_id,
                    order_by=ConversationMessage.id,
                )
                .label("question")
            )
            asker = (
                func.lag(ConversationMessage.role)
                .over(
                    partition_by=ConversationMessage.conversation_id,
                    order_by=ConversationMessage.id,
                )
                .label("asker")
            )
            turns = (
                select(
                    Conversation.college_id,
                    previous,
                    asker,
                    ConversationMessage.role,
                    ConversationMessage.content,
                    ConversationMessage.created_at,
                )
                .join(
                    Conversation,
                    Conversation.id == ConversationMessage.conversation_id,
                )
                .where(
                    ConversationMessage.created_at
                    > datetime.now(timezone.utc) - timedelta(days=days)
                )
                .subquery()
            )
            rows = await db.execute(
                select(turns)
                .where(turns.c.role == "assistant", turns.c.asker == "user")
                .order_by(turns.c.created_at.desc())
                .limit(5000)
            )
            names = await portal_college_names(db)
            for college_id, question, _, _, answer, when in rows.all():
                if is_unanswered(answer):
                    other = _about_another(names, question)
                    await _count(db, None if other else college_id, question, when)
            await db.commit()
    except Exception as e:
        logger.warning("knowledge_gap_backfill_failed", error=str(e))


# ── For staff ────────────────────────────────────────────────────────────────


async def list_gaps(
    db: AsyncSession,
    scope: AccessScope,
    page: int,
    size: int,
    college_id: int | None,
    status: GapStatus | None,
    search: str | None,
) -> GapPage:
    where: list[Any] = []
    ids = scope.filter_ids(college_id)
    if ids is not None:
        where.append(KnowledgeGap.college_id.in_(ids))
    if search and search.strip():
        where.append(KnowledgeGap.question.ilike(f"%{search.strip()}%"))
    counts = await db.execute(
        select(KnowledgeGap.status, func.count())
        .where(*where)
        .group_by(KnowledgeGap.status)
    )
    status_counts = {s.value: n for s, n in counts.all()}
    total = sum(status_counts.values())
    if status:
        where.append(KnowledgeGap.status == status)
        total = status_counts.get(status.value, 0)
    stmt = (
        select(KnowledgeGap)
        .where(*where)
        .order_by(
            KnowledgeGap.times.desc(),
            KnowledgeGap.last_seen.desc(),
            KnowledgeGap.id.desc(),
        )
        .offset((page - 1) * size)
        .limit(size)
    )
    gaps = (await db.execute(stmt)).scalars().all()
    names = await college_names(db, {g.college_id for g in gaps if g.college_id})
    items = []
    for gap in gaps:
        item = GapItem.model_validate(gap)
        item.college_name = names.get(gap.college_id or 0)
        items.append(item)
    return GapPage(items=items, total=total, status_counts=status_counts)


async def get_gap(db: AsyncSession, scope: AccessScope, gap_id: int) -> KnowledgeGap:
    gap = await db.get(KnowledgeGap, gap_id)
    if gap is None or not scope.can_access(gap.college_id):
        raise ResourceNotFoundError("Question not found")
    return gap


async def set_status(
    db: AsyncSession,
    scope: AccessScope,
    gap_id: int,
    status: Literal["OPEN", "DISMISSED"],
) -> None:
    gap = await get_gap(db, scope, gap_id)
    if gap.status.value == status:
        raise BadRequestError("Nothing to change")
    before, gap.status = gap.status, GapStatus(status)
    gap.closed_by_name = scope.user_name if status == "DISMISSED" else None
    record(
        db,
        scope,
        "GAP_UPDATED",
        "gap",
        gap.id,
        gap.question[:200],
        gap.college_id,
        {"status": [before.value, status]},
    )
    await db.commit()


async def close_with(
    db: AsyncSession, scope: AccessScope, gap_id: int, document: CollegeDocument
) -> None:
    """A document was added for this question."""
    gap = await get_gap(db, scope, gap_id)
    gap.status, gap.closed_by_name = GapStatus.ANSWERED, scope.user_name
    gap.document_id = document.id
    await db.commit()
