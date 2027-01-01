"""Link student questions to the college they name, and open escalations.

These run in system sessions (student chat, WhatsApp), where no scope is bound.
"""

import re
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from api.core.logging import get_logger
from api.models import (
    College,
    Conversation,
    ConversationMessage,
    Escalation,
    EscalationMessage,
)
from api.models.escalation import EscalationMessageKind, EscalationPriority
from api.services.portal.assignees import next_responder, responders
from api.services.portal.notifications import notify_escalation

logger = get_logger(__name__)

# Hours to answer, by priority.
REPLY_HOURS = {
    EscalationPriority.URGENT: 4,
    EscalationPriority.HIGH: 12,
    EscalationPriority.NORMAL: 24,
    EscalationPriority.LOW: 72,
}


def due_time(priority: str, start: datetime) -> datetime:
    return start + timedelta(hours=REPLY_HOURS[EscalationPriority(priority)])


def _plain(text: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text.lower()).split())


CollegeNames = list[tuple[int, str]]


async def portal_college_names(db: AsyncSession) -> CollegeNames:
    """(college id, name to look for), longest names first."""
    stmt = select(
        College.id, College.college_name, College.short_name, College.code
    ).where(
        College.deleted_at.is_(None),
        College.is_active.is_(True),
        College.entity_type.in_(("COLLEGE", "CAMPUS")),
    )
    names: CollegeNames = []
    for cid, name, short, code in (await db.execute(stmt)).all():
        names.append((cid, _plain(name)))
        if short:
            names.append((cid, _plain(short)))
        if code:
            # Codes look like years (2006, 2023), so the word is required.
            names.append((cid, f"code {_plain(code)}"))
    return sorted(((c, n) for c, n in names if len(n) >= 3), key=lambda x: -len(x[1]))


def match_college(names: CollegeNames, text: str) -> int | None:
    haystack = f" {_plain(text)} "
    for cid, name in names:
        if f" {name} " in haystack:
            return cid
    return None


async def link_conversation(
    db: AsyncSession, conversation: Conversation, text: str
) -> None:
    """Note the college a student just asked about. Never blocks an answer."""
    try:
        async with db.begin_nested():
            college_id = match_college(await portal_college_names(db), text)
            if college_id is not None:
                conversation.college_id = college_id
    except Exception as e:
        logger.warning("conversation_link_failed", error=str(e))


async def college_of(db: AsyncSession, sender: str, text: str) -> int | None:
    """The college named in the text, or else the one the chat is about."""
    college_id = match_college(await portal_college_names(db), text)
    if college_id is not None:
        return college_id
    stmt = (
        select(Conversation.college_id)
        .where(Conversation.session_key == sender)
        .order_by(Conversation.last_message_at.desc())
        .limit(1)
    )
    return (await db.execute(stmt)).scalar()


async def _hand_out(db: AsyncSession, escalation: Escalation) -> None:
    """Give the question to a person and tell them. Never blocks the question:
    without a person it stays in the college's queue."""
    try:
        async with db.begin_nested():
            person = await next_responder(db, escalation.college_id)
            if person is not None:
                escalation.assigned_to_id = person.id
                people = [person]
            else:
                people = await responders(db, escalation.college_id)
            await notify_escalation(
                db,
                escalation,
                [p.id for p in people],
                "New question from a student",
                f"new:{escalation.college_id or 0}",
            )
    except Exception as e:
        logger.warning("escalation_hand_out_failed", error=str(e))


async def open_escalation(
    db: AsyncSession,
    sender: str,
    query_text: str,
    reason: str | None = None,
    priority: EscalationPriority = EscalationPriority.NORMAL,
) -> Escalation:
    """Add a question to the right college's queue (the caller commits)."""
    college_id = await college_of(db, sender, query_text)
    now = datetime.now(timezone.utc)
    escalation = Escalation(
        sender=sender[:64],
        query_text=query_text,
        reason=reason[:200] if reason else None,
        status="pending",
        college_id=college_id,
        priority=priority.value,
        created_at=now,
        due_at=due_time(priority, now),
    )
    db.add(escalation)
    await db.flush()
    db.add(
        EscalationMessage(
            escalation_id=escalation.id,
            kind=EscalationMessageKind.STUDENT,
            body=query_text,
            created_at=now,
        )
    )
    await _hand_out(db, escalation)
    return escalation


async def link_unrouted(db: AsyncSession) -> int:
    """Route older questions after a college is added or renamed."""
    names = await portal_college_names(db)
    if not names:
        return 0
    linked = 0
    conversations = (
        (
            await db.execute(
                select(Conversation).where(Conversation.college_id.is_(None))
            )
        )
        .scalars()
        .all()
    )
    by_id = {c.id: c for c in conversations}
    if by_id:
        stmt = (
            select(ConversationMessage.conversation_id, ConversationMessage.content)
            .join(Conversation, Conversation.id == ConversationMessage.conversation_id)
            .where(
                Conversation.college_id.is_(None), ConversationMessage.role == "user"
            )
            .order_by(ConversationMessage.id)
        )
        for conversation_id, content in (await db.execute(stmt)).all():
            college_id = match_college(names, content)
            if college_id and conversation_id in by_id:
                by_id[conversation_id].college_id = college_id
                linked += 1
    await db.flush()
    stmt_esc = select(Escalation).where(Escalation.college_id.is_(None))
    for escalation in (await db.execute(stmt_esc)).scalars().all():
        college_id = match_college(names, escalation.query_text)
        if college_id is None:
            latest = (
                select(Conversation.college_id)
                .where(Conversation.session_key == escalation.sender)
                .order_by(Conversation.last_message_at.desc())
                .limit(1)
            )
            college_id = (await db.execute(latest)).scalar()
        if college_id:
            escalation.college_id = college_id
            linked += 1
            if escalation.status != "resolved" and escalation.assigned_to_id is None:
                await _hand_out(db, escalation)
    await db.commit()
    logger.info("unrouted_questions_linked", linked=linked)
    return linked
