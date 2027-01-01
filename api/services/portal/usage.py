"""What students thought of an answer, and which documents answers came from."""

from collections.abc import Iterable
from datetime import datetime, timezone

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from api.core.logging import get_logger
from api.models import (
    CollegeDocument,
    Conversation,
    ConversationMessage,
    DocumentChunk,
)
from api.services.portal.gaps import note_question

logger = get_logger(__name__)


async def count_documents(db: AsyncSession, chunk_ids: Iterable[int]) -> None:
    """Count each college document whose passages were given to the assistant."""
    ids = set(chunk_ids)
    if not ids:
        return
    try:
        found = select(DocumentChunk.document_id).where(DocumentChunk.id.in_(ids))
        await db.execute(
            update(CollegeDocument)
            .where(CollegeDocument.rag_document_id.in_(found))
            .values(
                times_used=CollegeDocument.times_used + 1,
                last_used_at=datetime.now(timezone.utc),
                # Being read is not an edit.
                updated_at=CollegeDocument.updated_at,
            )
            .execution_options(synchronize_session=False)
        )
        await db.commit()
    except Exception as e:
        await db.rollback()
        logger.warning("document_usage_not_counted", error=str(e))


async def last_answer_id(db: AsyncSession, session_key: str) -> int | None:
    stmt = (
        select(func.max(ConversationMessage.id))
        .join(Conversation, Conversation.id == ConversationMessage.conversation_id)
        .where(
            Conversation.session_key == session_key,
            ConversationMessage.role == "assistant",
        )
    )
    return (await db.execute(stmt)).scalar()


async def rate_answer(
    db: AsyncSession, session_key: str, message_id: int, helpful: bool
) -> bool:
    """Returns False when the answer is not in this student's chat."""
    stmt = (
        select(ConversationMessage)
        .join(Conversation, Conversation.id == ConversationMessage.conversation_id)
        .where(
            ConversationMessage.id == message_id,
            ConversationMessage.role == "assistant",
            Conversation.session_key == session_key,
        )
        .with_for_update(of=ConversationMessage)
    )
    answer = (await db.execute(stmt)).scalars().first()
    if answer is None:
        return False
    first_time, answer.helpful = answer.helpful is None, helpful
    question = (
        await db.execute(
            select(ConversationMessage.content)
            .where(
                ConversationMessage.conversation_id == answer.conversation_id,
                ConversationMessage.role == "user",
                ConversationMessage.id < answer.id,
            )
            .order_by(ConversationMessage.id.desc())
            .limit(1)
        )
    ).scalar()
    await db.commit()
    if first_time and not helpful and question:
        await note_question(db, session_key, question)
    return True
