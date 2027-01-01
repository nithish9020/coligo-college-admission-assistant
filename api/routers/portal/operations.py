"""Escalations, conversations, dashboard, monitoring, audit, admission tools."""

from typing import Any, Literal

from fastapi import APIRouter, Depends, File, Query, Response, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from api.core.access import AccessLevel, AccessScope, Module
from api.core.database import get_db
from api.core.deps import get_scope, require
from api.core.exceptions import InvalidFileError, NotAuthorizedError
from api.models.escalation import EscalationPriority
from api.schemas.portal import (
    AuditItem,
    ConversationDetail,
    ConversationItem,
    DashboardResponse,
    DraftReply,
    EscalateBody,
    EscalationDetail,
    EscalationPage,
    EscalationStatus,
    EscalationUpdate,
    Message,
    MonitoringResponse,
    Page,
    PersonOption,
    ReplyBody,
)
from api.services.choice_list_service import generate_choice_sheet_file
from api.services.choice_review import college_chances, review_choices, tidy_list
from api.services.placement_service import COLLEGE_PLACEMENTS
from api.services.portal import (
    assistant,
    conversations,
    demand,
    documents,
    escalations,
    exports,
    insights,
    routing,
)
from api.services.rank_predictor import predict_tnea_rank
from api.services.upward_movement_simulator import simulate_upward_movement

router = APIRouter(tags=["Portal: operations"])

view_escalations = require(Module.ESCALATIONS)
edit_escalations = require(Module.ESCALATIONS, AccessLevel.EDIT)
view_conversations = require(Module.CONVERSATIONS)
view_monitoring = require(Module.MONITORING)

MAX_LIST_BYTES = 5 * 1024 * 1024
Community = Literal["OC", "BC", "BCM", "MBC", "SC", "SCA", "ST"]


class ChoiceListBody(BaseModel):
    choices: str = Field(min_length=2, max_length=20_000)
    cutoff: float = Field(ge=77.5, le=200)
    community: Community = "BC"


@router.get("/dashboard", response_model=DashboardResponse)
async def dashboard(
    days: int = Query(30, ge=7, le=365),
    college_id: int | None = None,
    scope: AccessScope = Depends(require(Module.DASHBOARD)),
    db: AsyncSession = Depends(get_db),
) -> DashboardResponse:
    return await insights.dashboard(db, scope, days, college_id)


@router.get("/monitoring", response_model=MonitoringResponse)
async def monitoring(
    college_id: int | None = None,
    scope: AccessScope = Depends(view_monitoring),
    db: AsyncSession = Depends(get_db),
) -> MonitoringResponse:
    return await insights.monitoring(db, scope, college_id)


@router.post("/monitoring/route-questions", response_model=Message)
async def route_questions(
    scope: AccessScope = Depends(require(Module.MONITORING, AccessLevel.EDIT)),
    db: AsyncSession = Depends(get_db),
) -> Message:
    if not scope.is_super_admin:
        raise NotAuthorizedError("Only a super admin can do this")
    linked = await routing.link_unrouted(db)
    return Message(message=f"{linked} matched to a college")


@router.get("/audit", response_model=Page[AuditItem])
async def audit(
    page: int = Query(1, ge=1),
    size: int = Query(25, ge=1, le=100),
    college_id: int | None = None,
    target_type: str | None = Query(None, max_length=30),
    search: str | None = Query(None, max_length=100),
    scope: AccessScope = Depends(view_monitoring),
    db: AsyncSession = Depends(get_db),
) -> Page[AuditItem]:
    return await insights.list_audit(
        db, scope, page, size, college_id, target_type, search
    )


@router.get("/audit/export", response_class=Response)
async def export_audit(
    college_id: int | None = None,
    target_type: str | None = Query(None, max_length=30),
    search: str | None = Query(None, max_length=100),
    scope: AccessScope = Depends(view_monitoring),
    db: AsyncSession = Depends(get_db),
) -> Response:
    return await exports.audit_csv(db, scope, college_id, target_type, search)


# ── Escalations ──────────────────────────────────────────────────────────────


@router.get("/escalations", response_model=EscalationPage)
async def list_escalations(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    college_id: int | None = None,
    status: EscalationStatus | None = None,
    priority: EscalationPriority | None = None,
    mine: bool = False,
    overdue: bool = False,
    search: str | None = Query(None, max_length=100),
    scope: AccessScope = Depends(view_escalations),
    db: AsyncSession = Depends(get_db),
) -> EscalationPage:
    return await escalations.list_escalations(
        db, scope, page, size, college_id, status, priority, mine, overdue, search
    )


@router.get("/escalations/export", response_class=Response)
async def export_escalations(
    college_id: int | None = None,
    status: EscalationStatus | None = None,
    priority: EscalationPriority | None = None,
    mine: bool = False,
    overdue: bool = False,
    search: str | None = Query(None, max_length=100),
    scope: AccessScope = Depends(view_escalations),
    db: AsyncSession = Depends(get_db),
) -> Response:
    return await exports.escalations_csv(
        db, scope, college_id, status, priority, mine, overdue, search
    )


@router.get("/escalations/{escalation_id}", response_model=EscalationDetail)
async def get_escalation(
    escalation_id: int,
    scope: AccessScope = Depends(view_escalations),
    db: AsyncSession = Depends(get_db),
) -> EscalationDetail:
    return await escalations.get_detail(db, scope, escalation_id)


@router.get("/escalations/{escalation_id}/assignees", response_model=list[PersonOption])
async def assignees(
    escalation_id: int,
    scope: AccessScope = Depends(edit_escalations),
    db: AsyncSession = Depends(get_db),
) -> list[PersonOption]:
    return await escalations.assignable_people(db, scope, escalation_id)


@router.post("/escalations/{escalation_id}/reply", response_model=EscalationDetail)
async def reply(
    escalation_id: int,
    body: ReplyBody,
    scope: AccessScope = Depends(edit_escalations),
    db: AsyncSession = Depends(get_db),
) -> EscalationDetail:
    await escalations.reply(
        db, scope, escalation_id, body.message, body.kind, body.resolve
    )
    return await escalations.get_detail(db, scope, escalation_id)


@router.post("/escalations/{escalation_id}/draft", response_model=DraftReply)
async def draft_reply(
    escalation_id: int,
    scope: AccessScope = Depends(edit_escalations),
    db: AsyncSession = Depends(get_db),
) -> DraftReply:
    """Suggest a reply from public documents. Nothing is sent."""
    item = await escalations.get_detail(db, scope, escalation_id)
    earlier = [
        t.content[:500]
        for t in item.transcript
        if t.role == "user"
        and t.created_at <= item.created_at
        and t.content != item.query_text
    ]
    return await assistant.draft_reply(
        db, item.college_id, item.query_text, earlier[-2:]
    )


@router.patch("/escalations/{escalation_id}", response_model=EscalationDetail)
async def update_escalation(
    escalation_id: int,
    body: EscalationUpdate,
    scope: AccessScope = Depends(edit_escalations),
    db: AsyncSession = Depends(get_db),
) -> EscalationDetail:
    await escalations.update_escalation(db, scope, escalation_id, body)
    return await escalations.get_detail(db, scope, escalation_id)


@router.post("/escalations/{escalation_id}/escalate", response_model=EscalationDetail)
async def escalate(
    escalation_id: int,
    body: EscalateBody,
    scope: AccessScope = Depends(edit_escalations),
    db: AsyncSession = Depends(get_db),
) -> EscalationDetail:
    await escalations.escalate(db, scope, escalation_id, body.note)
    return await escalations.get_detail(db, scope, escalation_id)


# ── Conversations ────────────────────────────────────────────────────────────


@router.get("/conversations", response_model=Page[ConversationItem])
async def list_conversations(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    college_id: int | None = None,
    channel: Literal["whatsapp", "web"] | None = None,
    search: str | None = Query(None, max_length=100),
    scope: AccessScope = Depends(view_conversations),
    db: AsyncSession = Depends(get_db),
) -> Page[ConversationItem]:
    return await conversations.list_conversations(
        db, scope, page, size, college_id, channel, search
    )


@router.get("/conversations/{conversation_id}", response_model=ConversationDetail)
async def get_conversation(
    conversation_id: int,
    scope: AccessScope = Depends(view_conversations),
    db: AsyncSession = Depends(get_db),
) -> ConversationDetail:
    return await conversations.get_conversation(db, scope, conversation_id)


# ── Admission tools: public TNEA data, open to every signed-in person ────────

tools = APIRouter(prefix="/tools", dependencies=[Depends(get_scope)])


@tools.get("/rank", response_model=dict[str, Any] | None)
async def rank(cutoff: float = Query(..., ge=77.5, le=200)) -> dict[str, Any] | None:
    return predict_tnea_rank(cutoff)


@tools.get("/upward", response_model=dict[str, Any] | None)
async def upward(
    college: str = Query(..., min_length=2, max_length=100),
    branch: str = Query(..., min_length=2, max_length=100),
    cutoff: float = Query(..., ge=77.5, le=200),
    community: Community = "BC",
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any] | None:
    return await simulate_upward_movement(db, college, branch, cutoff, community)


@tools.get("/placements", response_model=list[dict[str, Any]])
async def placements() -> list[dict[str, Any]]:
    return list(COLLEGE_PLACEMENTS.values())


@tools.get("/colleges", response_model=list[dict[str, str]])
async def cutoff_colleges(db: AsyncSession = Depends(get_db)) -> list[dict[str, str]]:
    return await demand.cutoff_colleges(db)


@tools.get("/cutoff-history", response_model=list[dict[str, Any]])
async def cutoff_history(
    college_code: str = Query(..., min_length=1, max_length=16),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    """Closing marks of one college, every branch, community and year."""
    return await demand.cutoff_history(db, college_code)


@tools.get("/chance", response_model=list[dict[str, Any]])
async def chance(
    college_code: str = Query(..., min_length=1, max_length=16),
    cutoff: float = Query(..., ge=77.5, le=200),
    community: Community = "BC",
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    """How likely this mark is to get each branch of one college."""
    return await college_chances(db, college_code, cutoff, community)


@tools.post("/review", response_model=dict[str, Any])
async def review(body: ChoiceListBody, db: AsyncSession = Depends(get_db)) -> Any:
    """Check the order and the safety of a choice list, one choice a line."""
    return await review_choices(db, body.choices, body.cutoff, body.community)


@tools.post("/read-list", response_model=dict[str, str])
async def read_list(
    file: UploadFile = File(...), db: AsyncSession = Depends(get_db)
) -> dict[str, str]:
    """The text of a choice list file, for the person to check. Not stored."""
    content = await file.read(MAX_LIST_BYTES + 1)
    if len(content) > MAX_LIST_BYTES:
        raise InvalidFileError("The file must be smaller than 5 MB")
    name, _ = documents.check_file(file.filename or "", content)
    text = await run_in_threadpool(documents.extract_text, name, content)
    return {"text": (await tidy_list(db, text))[:20_000]}


@tools.get("/choice-sheet", response_class=FileResponse)
async def choice_sheet(
    cutoff: float = Query(..., ge=77.5, le=200),
    community: Community = "BC",
    db: AsyncSession = Depends(get_db),
) -> FileResponse:
    path, _ = await generate_choice_sheet_file(
        db, cutoff, community, session_key="portal"
    )
    return FileResponse(
        path, media_type="application/pdf", filename=f"choice-list-{cutoff:g}.pdf"
    )


router.include_router(tools)
