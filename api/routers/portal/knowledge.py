"""Knowledge gaps, saved answers and notifications."""

from fastapi import APIRouter, BackgroundTasks, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from api.core.access import AccessScope
from api.core.database import get_db
from api.core.deps import get_scope
from api.models.knowledge import GapStatus
from api.routers.portal.documents import edit, get_sessions, view
from api.schemas.portal import (
    AnswerBody,
    DocumentResponse,
    GapPage,
    GapUpdate,
    Message,
    NotificationList,
)
from api.services.portal import documents, gaps, notifications

router = APIRouter(tags=["Portal: knowledge"])


@router.get("/gaps", response_model=GapPage)
async def list_gaps(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    college_id: int | None = None,
    gap_status: GapStatus | None = Query(None, alias="status"),
    search: str | None = Query(None, max_length=100),
    scope: AccessScope = Depends(view),
    db: AsyncSession = Depends(get_db),
) -> GapPage:
    """Student questions the assistant could not answer, most asked first."""
    return await gaps.list_gaps(db, scope, page, size, college_id, gap_status, search)


@router.patch("/gaps/{gap_id}", response_model=Message)
async def update_gap(
    gap_id: int,
    body: GapUpdate,
    scope: AccessScope = Depends(edit),
    db: AsyncSession = Depends(get_db),
) -> Message:
    await gaps.set_status(db, scope, gap_id, body.status)
    return Message(message="Saved")


@router.post(
    "/answers", response_model=DocumentResponse, status_code=status.HTTP_201_CREATED
)
async def save_answer(
    body: AnswerBody,
    background: BackgroundTasks,
    scope: AccessScope = Depends(edit),
    db: AsyncSession = Depends(get_db),
    sessions: async_sessionmaker[AsyncSession] = Depends(get_sessions),
) -> DocumentResponse:
    """Teach the assistant one answer: it becomes a small, searchable document."""
    if body.gap_id is not None:
        await gaps.get_gap(db, scope, body.gap_id)
    question, answer = " ".join(body.question.split()), body.answer.strip()
    document = await documents.create_document(
        db,
        scope,
        body.college_id,
        question[:200],
        body.category,
        body.visibility,
        "answer.txt",
        f"Question: {question}\nAnswer: {answer}\n".encode(),
        "Answer written by staff",
    )
    if body.gap_id is not None:
        await gaps.close_with(db, scope, body.gap_id, document)
    background.add_task(documents.ingest, sessions, document.id)
    return (await documents.to_responses(db, [document]))[0]


@router.get("/notifications", response_model=NotificationList)
async def list_notifications(
    scope: AccessScope = Depends(get_scope), db: AsyncSession = Depends(get_db)
) -> NotificationList:
    return await notifications.list_notifications(db, scope)


@router.post("/notifications/read", response_model=Message)
async def read_notifications(
    notification_id: int | None = Query(None, alias="id"),
    scope: AccessScope = Depends(get_scope),
    db: AsyncSession = Depends(get_db),
) -> Message:
    await notifications.mark_read(db, scope, notification_id)
    return Message(message="Saved")
