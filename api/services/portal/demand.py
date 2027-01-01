"""Dashboard charts: what students want, and how well staff keep up."""

import re
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from api.core.database import system_session
from api.models import (
    CollegeDocument,
    Conversation,
    ConversationMessage,
    Escalation,
    KnowledgeGap,
    TNEACutoff,
    User,
)
from api.models.college_document import IngestStatus, Visibility
from api.models.knowledge import GapStatus
from api.schemas.portal import DemandRow, LabelCount, RateRow
from api.services.portal.documents import college_names
from api.services.portal.routing import match_college, portal_college_names
from api.services.rag_service import COLLEGE_ALIASES, detect_college_keywords

# "IT" only in capitals: "it" is an ordinary word.
BRANCHES = {
    "CSE": re.compile(r"\bcse\b|computer science", re.I),
    "IT": re.compile(r"\bIT\b|[Ii]nformation [Tt]echnology"),
    "AI & DS": re.compile(r"\bai ?(?:&|and)? ?ds\b|data science", re.I),
    "AI & ML": re.compile(r"\bai ?(?:&|and)? ?ml\b|machine learning", re.I),
    "ECE": re.compile(r"\bece\b|electronics and communication", re.I),
    "EEE": re.compile(r"\beee\b|electrical and electronics", re.I),
    "Mech": re.compile(r"\bmech(?:anical)?\b", re.I),
    "Civil": re.compile(r"\bcivil\b", re.I),
    "CSBS": re.compile(r"\bcsbs\b|business systems?", re.I),
    "Cyber": re.compile(r"\bcyber ?security\b", re.I),
}
_ACRONYMS = {"psg", "ciet", "cit", "skct", "skcet", "srm", "gct", "kgisl"}
_SHORT = {
    term: aliases[0].upper() if aliases[0] in _ACRONYMS else aliases[0].title()
    for aliases, term in COLLEGE_ALIASES
}
MAX_MESSAGES = 5000
# Everyday Tamil words in English letters. "Anna" is left out: it is a university.
TANGLISH = (
    r"\y(venum|vendum|enna|epdi|eppadi|evlo|evalo|iruk\w*|kedaik\w*|kidaik\w*|yaar|"
    r"enak+u|yenak+u|pan+a\w*|sollu\w*|illa|mudiyuma|mudiyum|pesanum|kitta|yaaru|"
    r"nalla|ethu|edhu|engal?a?|epo|eppo)\y"
)


async def demand(
    db: AsyncSession, chats: list[Any], start: datetime
) -> list[DemandRow]:
    """Questions that name both a college and a branch."""
    rows = await db.execute(
        select(ConversationMessage.content)
        .join(Conversation, Conversation.id == ConversationMessage.conversation_id)
        .where(
            ConversationMessage.role == "user",
            ConversationMessage.created_at >= start,
            *chats,
        )
        .order_by(ConversationMessage.id.desc())
        .limit(MAX_MESSAGES)
    )
    own = await portal_college_names(db)
    own_names = await college_names(db, {cid for cid, _ in own})
    table: dict[str, dict[str, int]] = {}
    for (content,) in rows.all():
        branches = [b for b, pattern in BRANCHES.items() if pattern.search(content)]
        if not branches:
            continue
        colleges = {_SHORT[term] for term in detect_college_keywords(content)}
        if not colleges and (mine := match_college(own, content)):
            colleges = {own_names[mine]}
        for college in colleges:
            counts = table.setdefault(college, {})
            for branch in branches:
                counts[branch] = counts.get(branch, 0) + 1
    ranked = sorted(table.items(), key=lambda kv: (-sum(kv[1].values()), kv[0]))
    return [DemandRow(college=c, counts=n) for c, n in ranked[:12]]


async def _split(
    db: AsyncSession, asked: Any, label: Any, start: datetime
) -> list[LabelCount]:
    inner = (
        asked(label.label("label"))
        .where(ConversationMessage.created_at >= start)
        .subquery()
    )
    rows = await db.execute(
        select(inner.c.label, func.count())
        .group_by(inner.c.label)
        .order_by(func.count().desc())
    )
    return [LabelCount(key=k, count=n) for k, n in rows.all()]


async def channels(db: AsyncSession, asked: Any, start: datetime) -> list[LabelCount]:
    whatsapp = Conversation.session_key.like("whatsapp:%")
    return await _split(
        db, asked, case((whatsapp, "WhatsApp"), else_="Web chat"), start
    )


async def languages(db: AsyncSession, asked: Any, start: datetime) -> list[LabelCount]:
    content = ConversationMessage.content
    label = case(
        (content.op("~")("[\u0b80-\u0bff]"), "Tamil"),
        (content.op("~*")(TANGLISH), "Tanglish"),
        else_="English",
    )
    return await _split(db, asked, label, start)


async def ratings(
    db: AsyncSession, chats: list[Any], start: datetime
) -> dict[str, Any]:
    helpful = ConversationMessage.helpful
    rated, good = (
        await db.execute(
            select(func.count(helpful), func.count().filter(helpful.is_(True)))
            .select_from(ConversationMessage)
            .join(Conversation, Conversation.id == ConversationMessage.conversation_id)
            .where(ConversationMessage.created_at >= start, *chats)
        )
    ).one()
    return {"answers_rated": rated, "answers_helpful": good}


async def document_use(db: AsyncSession, docs: list[Any]) -> dict[str, Any]:
    """Public documents only: students never get answers from the others."""
    where = (
        *docs,
        CollegeDocument.status == IngestStatus.READY,
        CollegeDocument.visibility == Visibility.PUBLIC,
    )
    used = CollegeDocument.times_used
    rows = await db.execute(
        select(CollegeDocument.title, used)
        .where(*where, used > 0)
        .order_by(used.desc(), CollegeDocument.title)
        .limit(6)
    )
    unused = await db.execute(
        select(func.count(CollegeDocument.id)).where(*where, used == 0)
    )
    return {
        "top_documents": [LabelCount(key=t, count=n) for t, n in rows.all()],
        "unused_documents": unused.scalar() or 0,
    }


async def ageing(db: AsyncSession, escs: list[Any], now: datetime) -> list[LabelCount]:
    """Open questions by how long the student has waited."""
    day = timedelta(days=1)
    bucket = case(
        (Escalation.created_at > now - day, "Under 1 day"),
        (Escalation.created_at > now - 3 * day, "1 to 3 days"),
        (Escalation.created_at > now - 7 * day, "3 to 7 days"),
        else_="Over 7 days",
    ).label("bucket")
    inner = select(bucket).where(*escs, Escalation.status != "resolved").subquery()
    rows = await db.execute(
        select(inner.c.bucket, func.count()).group_by(inner.c.bucket)
    )
    counts = {r[0]: r[1] for r in rows.all()}
    order = ("Under 1 day", "1 to 3 days", "3 to 7 days", "Over 7 days")
    return [LabelCount(key=k, count=counts.get(k, 0)) for k in order]


async def _on_time(
    db: AsyncSession, column: Any, escs: list[Any], start: datetime, now: datetime
) -> dict[int, tuple[int, int]]:
    """(answered in time, all that were answered or are already late)."""
    answered = func.coalesce(Escalation.first_reply_at, Escalation.resolved_at)
    rows = await db.execute(
        select(
            column,
            func.count().filter(answered <= Escalation.due_at),
            func.count(),
        )
        .where(
            *escs,
            column.is_not(None),
            Escalation.created_at >= start,
            Escalation.due_at.is_not(None),
            answered.is_not(None) | (Escalation.due_at < now),
        )
        .group_by(column)
    )
    return {r[0]: (r[1], r[2]) for r in rows.all()}


def _rates(found: dict[int, tuple[int, int]], names: dict[int, str]) -> list[RateRow]:
    rows = [
        RateRow(name=names[key], on_time=good, total=total)
        for key, (good, total) in found.items()
        if key in names
    ]
    # The ones that need help first.
    return sorted(rows, key=lambda r: (r.on_time / r.total, -r.total, r.name))[:10]


async def on_time_by_college(
    db: AsyncSession, escs: list[Any], start: datetime, now: datetime
) -> list[RateRow]:
    found = await _on_time(db, Escalation.college_id, escs, start, now)
    return _rates(found, await college_names(db, set(found)))


async def on_time_by_person(
    db: AsyncSession, escs: list[Any], start: datetime, now: datetime
) -> list[RateRow]:
    found = await _on_time(db, Escalation.assigned_to_id, escs, start, now)
    # The owner can sit in a parent unit the viewer cannot open.
    async with system_session(db) as system_db:
        rows = await system_db.execute(
            select(User.id, User.name).where(User.id.in_(found))
        )
        names = {r[0]: r[1] for r in rows.all()}
    return _rates(found, names)


async def unanswered(
    db: AsyncSession, ids: list[int] | None, start: datetime, topic_of: Any
) -> list[LabelCount]:
    """Open knowledge gaps by topic."""
    where = [] if ids is None else [KnowledgeGap.college_id.in_(ids)]
    inner = (
        select(topic_of(KnowledgeGap.question).label("topic"))
        .where(
            *where,
            KnowledgeGap.status == GapStatus.OPEN,
            KnowledgeGap.last_seen >= start,
        )
        .subquery()
    )
    rows = await db.execute(
        select(inner.c.topic, func.count())
        .group_by(inner.c.topic)
        .order_by(func.count().desc())
    )
    return [LabelCount(key=k, count=n) for k, n in rows.all()]


# ── Cutoffs over the years (public data) ─────────────────────────────────────


async def cutoff_colleges(db: AsyncSession) -> list[dict[str, str]]:
    """Every college with cutoffs, named as in its latest year."""
    rows = await db.execute(
        select(TNEACutoff.college_code, TNEACutoff.college_name)
        .distinct(TNEACutoff.college_code)
        .order_by(TNEACutoff.college_code, TNEACutoff.academic_year.desc())
    )
    found = [{"code": code, "name": name} for code, name in rows.all()]
    return sorted(found, key=lambda c: c["name"])


async def cutoff_history(db: AsyncSession, college_code: str) -> list[dict[str, Any]]:
    rows = await db.execute(
        select(
            TNEACutoff.branch_code,
            TNEACutoff.branch_name,
            TNEACutoff.academic_year,
            TNEACutoff.community,
            TNEACutoff.cutoff_mark,
        )
        .where(TNEACutoff.college_code == college_code)
        .order_by(TNEACutoff.branch_name, TNEACutoff.academic_year)
    )
    return [
        {
            "branch_code": code,
            "branch": name,
            "year": int(year[-4:]),
            "community": community,
            "mark": mark,
        }
        for code, name, year, community, mark in rows.all()
    ]
