"""Student chats, as staff see them."""

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from api.core.access import AccessScope
from api.core.exceptions import ResourceNotFoundError
from api.models import Conversation, ConversationMessage
from api.schemas.portal import ChatTurn, ConversationDetail, ConversationItem, Page
from api.services.portal.documents import college_names
from api.services.portal.escalations import student_label, whatsapp_number


async def _items(
    db: AsyncSession, scope: AccessScope, rows: list[Conversation]
) -> list[ConversationItem]:
    ids = [c.id for c in rows]
    names = await college_names(db, {c.college_id for c in rows if c.college_id})
    stats = await db.execute(
        select(
            ConversationMessage.conversation_id,
            func.count(),
            func.max(ConversationMessage.id),
        )
        .where(ConversationMessage.conversation_id.in_(ids))
        .group_by(ConversationMessage.conversation_id)
    )
    counts = {cid: (n, last) for cid, n, last in stats.all()}
    found = await db.execute(
        select(ConversationMessage.id, ConversationMessage.content).where(
            ConversationMessage.id.in_([last for _, last in counts.values()])
        )
    )
    texts = {r[0]: r[1] for r in found.all()}
    items = []
    for c in rows:
        n, last = counts.get(c.id, (0, 0))
        items.append(
            ConversationItem(
                id=c.id,
                student=student_label(c.session_key, scope),
                channel="whatsapp" if whatsapp_number(c.session_key) else "web",
                college_name=names.get(c.college_id or 0),
                message_count=n,
                last_message=texts.get(last, "")[:200],
                created_at=c.created_at,
                last_message_at=c.last_message_at,
            )
        )
    return items


async def list_conversations(
    db: AsyncSession,
    scope: AccessScope,
    page: int,
    size: int,
    college_id: int | None,
    channel: str | None,
    search: str | None,
) -> Page[ConversationItem]:
    where: list[Any] = []
    ids = scope.filter_ids(college_id)
    if ids is not None:
        where.append(Conversation.college_id.in_(ids))
    if channel:
        where.append(Conversation.session_key.like(f"{channel}:%"))
    if search and search.strip():
        where.append(
            Conversation.id.in_(
                select(ConversationMessage.conversation_id).where(
                    ConversationMessage.content.ilike(f"%{search.strip()}%")
                )
            )
        )
    total = (
        await db.execute(select(func.count(Conversation.id)).where(*where))
    ).scalar() or 0
    stmt = (
        select(Conversation)
        .where(*where)
        .order_by(Conversation.last_message_at.desc(), Conversation.id.desc())
        .offset((page - 1) * size)
        .limit(size)
    )
    rows = list((await db.execute(stmt)).scalars().all())
    return Page(items=await _items(db, scope, rows), total=total)


async def get_conversation(
    db: AsyncSession, scope: AccessScope, conversation_id: int
) -> ConversationDetail:
    conversation = await db.get(Conversation, conversation_id)
    if conversation is None or not scope.can_access(conversation.college_id):
        raise ResourceNotFoundError("Conversation not found")
    item = (await _items(db, scope, [conversation]))[0]
    stmt = (
        select(ConversationMessage)
        .where(ConversationMessage.conversation_id == conversation.id)
        .order_by(ConversationMessage.id.desc())
        .limit(300)
    )
    turns = list((await db.execute(stmt)).scalars().all())
    return ConversationDetail(
        **item.model_dump(),
        messages=[ChatTurn.model_validate(t) for t in reversed(turns)],
    )
