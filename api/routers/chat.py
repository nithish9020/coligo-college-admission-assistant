import json
from collections.abc import AsyncIterator
from datetime import datetime

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from api.core.database import get_db
from api.core.exceptions import ResourceNotFoundError
from api.core.logging import get_logger
from api.models import Escalation, EscalationMessage
from api.schemas import ChatRequest, ChatResponse
from api.services.message_formatter import (
    calculate_tnea_cutoff,
    card_followups,
    get_suggested_followups,
)
from api.services.portal.usage import last_answer_id, rate_answer
from api.services.rag_service import handle_rag_query, stream_rag_query

router = APIRouter(prefix="/chat", tags=["AI Counseling"])
logger = get_logger(__name__)


@router.post(
    "",
    response_model=ChatResponse,
    status_code=status.HTTP_200_OK,
    summary="Submit Student Query (RAG Chat)",
)
async def chat_endpoint(
    request: ChatRequest,
    db: AsyncSession = Depends(get_db),
) -> ChatResponse:
    """Submit a query to the AI counseling assistant.

    The assistant retrieves relevant PDF document context from the database using
    semantic search, and generates a grounded response using Gemini.

    Pass the same `session_id` across requests to hold a multi-turn
    conversation; omit it for a one-off, stateless question.
    """
    logger.info(
        "chat_endpoint_requested",
        message_length=len(request.message),
        session_id=request.session_id,
    )
    session_key = f"web:{request.session_id}" if request.session_id else None
    calculated_cutoff = calculate_tnea_cutoff(request.message)

    if session_key:
        from api.services.student_profile_service import get_student_profile

        profile = get_student_profile(session_key)
        if calculated_cutoff is None and profile.calculated_cutoff is not None:
            calculated_cutoff = profile.calculated_cutoff

    response_text, sources, trace = await handle_rag_query(
        db,
        request.message,
        session_key=session_key,
        system_calculated_cutoff=calculated_cutoff,
    )

    suggested_followups = card_followups(trace.cards) or get_suggested_followups(
        request.message, response_text
    )

    return ChatResponse(
        response=response_text,
        sources=sources,
        session_id=request.session_id,
        message_id=await last_answer_id(db, session_key) if session_key else None,
        suggested_followups=suggested_followups,
        cards=[{"kind": kind, "data": data} for kind, data in trace.cards.items()],
        calculated_cutoff=calculated_cutoff,
        debug=trace.to_dict() if request.debug else None,
    )


class StaffReply(BaseModel):
    id: int
    body: str
    created_at: datetime

    model_config = {"from_attributes": True}


@router.get(
    "/replies",
    response_model=list[StaffReply],
    summary="Replies from admission staff in this web chat",
)
async def staff_replies(
    # The id is the only key to the chat, so short guessable ones are refused.
    session_id: str = Query(min_length=32, max_length=59),
    after: int = Query(0, ge=0, description="Only replies with a higher id"),
    db: AsyncSession = Depends(get_db),
) -> list[EscalationMessage]:
    stmt = (
        select(EscalationMessage)
        .join(Escalation, Escalation.id == EscalationMessage.escalation_id)
        .where(
            Escalation.sender == f"web:{session_id}",
            EscalationMessage.kind == "REPLY",
            EscalationMessage.id > after,
        )
        .order_by(EscalationMessage.id)
        .limit(50)
    )
    return list((await db.execute(stmt)).scalars().all())


class Feedback(BaseModel):
    session_id: str = Field(min_length=32, max_length=59)
    message_id: int
    helpful: bool


@router.post(
    "/feedback",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Say whether an answer helped",
)
async def feedback(body: Feedback, db: AsyncSession = Depends(get_db)) -> None:
    if not await rate_answer(
        db, f"web:{body.session_id}", body.message_id, body.helpful
    ):
        raise ResourceNotFoundError("Answer not found")


@router.post(
    "/stream",
    summary="Submit Student Query with Real-time SSE Token Streaming",
)
async def chat_stream_endpoint(
    request: ChatRequest,
    db: AsyncSession = Depends(get_db),
) -> StreamingResponse:
    """Stream student counselling responses token-by-token over Server-Sent Events."""
    logger.info(
        "chat_stream_endpoint_requested",
        message_length=len(request.message),
        session_id=request.session_id,
    )
    session_key = f"web:{request.session_id}" if request.session_id else None

    async def sse_event_generator() -> AsyncIterator[str]:
        try:
            async for event_data in stream_rag_query(
                db, request.message, session_key=session_key
            ):
                payload = json.dumps(event_data)
                yield f"data: {payload}\n\n"
        except Exception as e:
            logger.error("streaming_chat_failed", error=str(e))
            err_payload = json.dumps(
                {
                    "event": "error",
                    "message": "An error occurred during response streaming.",
                }
            )
            yield f"data: {err_payload}\n\n"

    return StreamingResponse(
        sse_event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
