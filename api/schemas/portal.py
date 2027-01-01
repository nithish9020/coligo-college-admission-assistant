"""Request and response shapes of the staff portal API (/api/...)."""

from datetime import date, datetime
from typing import Any, Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from api.core.access import AccessLevel, Module, UserRole, UserStatus
from api.models.college_document import DocumentCategory, IngestStatus, Visibility
from api.models.escalation import EscalationPriority
from api.models.knowledge import GapStatus

T = TypeVar("T")


class Row(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int


class Message(BaseModel):
    message: str


# ── Sign-in ──────────────────────────────────────────────────────────────────


class LoginBody(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=200)


class ChangePasswordBody(BaseModel):
    current_password: str = Field(min_length=1, max_length=200)
    new_password: str = Field(min_length=1, max_length=200)


class ModuleAccessItem(Row):
    module: Module
    access: AccessLevel


class SessionUser(Row):
    id: int
    name: str
    email: str
    role: UserRole
    college_id: int | None
    college_name: str | None = None
    must_change_password: bool
    last_login_at: datetime | None
    module_access: list[ModuleAccessItem]


# ── Users ────────────────────────────────────────────────────────────────────


class UserCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: EmailStr
    employee_id: str = Field(min_length=1, max_length=40)
    phone_number: str | None = Field(None, pattern=r"^\+?[0-9\s\-()]{6,20}$")
    password: str = Field(max_length=200)
    role: UserRole
    college_id: int | None = None
    manager_id: int | None = None
    access_expires_at: datetime | None = None
    module_access: list[ModuleAccessItem] = []


class UserUpdate(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=120)
    email: EmailStr | None = None
    employee_id: str | None = Field(None, min_length=1, max_length=40)
    phone_number: str | None = Field(None, pattern=r"^\+?[0-9\s\-()]{6,20}$")
    role: UserRole | None = None
    status: UserStatus | None = None
    manager_id: int | None = None
    access_expires_at: datetime | None = None
    module_access: list[ModuleAccessItem] | None = None


class PasswordBody(BaseModel):
    password: str = Field(max_length=200)


class UserResponse(Row):
    id: int
    college_id: int | None
    college_name: str | None = None
    name: str
    email: str
    employee_id: str
    phone_number: str | None
    role: UserRole
    status: UserStatus
    manager_id: int | None
    must_change_password: bool
    last_login_at: datetime | None
    access_expires_at: datetime | None
    created_at: datetime
    module_access: list[ModuleAccessItem]
    can_manage: bool = False


# ── Colleges ─────────────────────────────────────────────────────────────────

EntityType = Literal["GROUP", "COLLEGE", "CAMPUS", "DEPARTMENT", "OFFICE"]


class CollegeFields(BaseModel):
    code: str | None = Field(None, max_length=20)
    short_name: str | None = Field(None, max_length=60)
    college_type: str | None = Field(None, max_length=50)
    established_year: int | None = Field(None, ge=1800, le=2100)
    affiliated_university: str | None = Field(None, max_length=255)
    about: str | None = Field(None, max_length=2000)
    contact_person: str | None = Field(None, max_length=255)
    contact_email: str | None = Field(None, max_length=255)
    contact_phone: str | None = Field(None, max_length=50)
    address: str | None = Field(None, max_length=1000)
    city: str | None = Field(None, max_length=100)
    state: str | None = Field(None, max_length=100)
    pincode: str | None = Field(None, max_length=20)
    website: str | None = Field(None, max_length=512)
    accreditation: str | None = Field(None, max_length=1000)
    parent_id: int | None = None
    managed_by_id: int | None = None

    @field_validator("*", mode="before")
    @classmethod
    def blank_is_none(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip() or None
        return value


class CollegeCreate(CollegeFields):
    college_name: str = Field(min_length=2, max_length=255)
    entity_type: EntityType = "COLLEGE"


class CollegeUpdate(CollegeFields):
    college_name: str = Field("", min_length=2, max_length=255)
    entity_type: EntityType = "COLLEGE"
    is_active: bool = True


class CollegeResponse(Row):
    id: int
    college_name: str
    entity_type: str
    code: str | None
    short_name: str | None
    college_type: str | None
    established_year: int | None
    affiliated_university: str | None
    about: str | None
    contact_person: str | None
    contact_email: str | None
    contact_phone: str | None
    address: str | None
    city: str | None
    state: str | None
    pincode: str | None
    website: str | None
    accreditation: str | None
    parent_id: int | None
    managed_by_id: int | None
    is_active: bool
    parent_name: str | None = None
    managed_by_name: str | None = None
    user_count: int = 0
    document_count: int = 0
    course_count: int = 0
    facility_count: int = 0
    open_escalations: int = 0
    can_edit: bool = False
    can_move: bool = False


# ── Documents ────────────────────────────────────────────────────────────────


class DocumentUpdate(BaseModel):
    title: str | None = Field(None, min_length=2, max_length=200)
    description: str | None = Field(None, max_length=2000)
    category: DocumentCategory | None = None
    visibility: Visibility | None = None
    academic_year: str | None = Field(None, max_length=20)
    valid_until: date | None = None


class DocumentResponse(Row):
    id: int
    college_id: int
    college_name: str | None = None
    title: str
    description: str | None
    category: DocumentCategory
    visibility: Visibility
    academic_year: str | None
    valid_until: date | None
    filename: str
    size_bytes: int
    version: int
    status: IngestStatus
    error: str | None
    chunk_count: int
    times_used: int
    last_used_at: datetime | None
    uploaded_by_name: str | None
    created_at: datetime
    updated_at: datetime


class DocumentPage(Page[DocumentResponse]):
    status_counts: dict[str, int]


class Passage(Row):
    chunk_index: int
    text_content: str


class OfficialDocument(BaseModel):
    id: int
    document_ref: str
    chunk_count: int
    created_at: datetime


# ── Assistant ────────────────────────────────────────────────────────────────


class AskBody(BaseModel):
    question: str = Field(min_length=3, max_length=1000)
    college_id: int | None = None
    document_id: int | None = None


class AskSource(BaseModel):
    title: str
    college_name: str | None
    document_id: int | None
    visibility: str
    excerpt: str
    similarity: float | None  # None: found by its words only


class AskResponse(BaseModel):
    answer: str
    sources: list[AskSource]


class AnswerBody(BaseModel):
    """A question and its answer, saved as a small document."""

    question: str = Field(min_length=3, max_length=500)
    answer: str = Field(min_length=2, max_length=5000)
    college_id: int
    category: DocumentCategory
    visibility: Visibility = Visibility.PUBLIC
    gap_id: int | None = None


class GapItem(Row):
    id: int
    question: str
    college_id: int | None
    college_name: str | None = None
    times: int
    status: GapStatus
    first_seen: datetime
    last_seen: datetime
    closed_by_name: str | None
    document_id: int | None


class GapPage(Page[GapItem]):
    status_counts: dict[str, int]


class GapUpdate(BaseModel):
    status: Literal["OPEN", "DISMISSED"]


class NotificationItem(Row):
    id: int
    module: Module
    title: str
    body: str
    target_id: int | None
    created_at: datetime
    read_at: datetime | None


class NotificationList(BaseModel):
    unread: int
    items: list[NotificationItem]


# ── Escalations ──────────────────────────────────────────────────────────────

EscalationStatus = Literal["pending", "in_progress", "resolved"]


class EscalationItem(BaseModel):
    id: int
    sender: str
    channel: Literal["whatsapp", "web"]
    query_text: str
    reason: str | None
    status: EscalationStatus
    priority: EscalationPriority
    college_id: int | None
    college_name: str | None
    assigned_to_id: int | None
    assigned_to_name: str | None
    level: int
    created_at: datetime
    due_at: datetime | None
    first_reply_at: datetime | None
    resolved_at: datetime | None
    overdue: bool


class ThreadMessage(Row):
    id: int
    kind: str
    body: str
    author_name: str | None
    delivered: bool | None
    created_at: datetime


class ChatTurn(Row):
    id: int
    role: str
    content: str
    created_at: datetime


class EscalationDetail(EscalationItem):
    thread: list[ThreadMessage]
    transcript: list[ChatTurn]


class EscalationPage(Page[EscalationItem]):
    status_counts: dict[str, int]
    overdue: int


class ReplyBody(BaseModel):
    message: str = Field(min_length=1, max_length=3500)
    kind: Literal["REPLY", "NOTE"] = "REPLY"
    resolve: bool = False


class EscalationUpdate(BaseModel):
    status: EscalationStatus | None = None
    priority: EscalationPriority | None = None
    assigned_to_id: int | None = None
    college_id: int | None = None


class DraftReply(BaseModel):
    draft: str | None  # None: the documents do not answer it
    sources: list[str]


class EscalateBody(BaseModel):
    note: str | None = Field(None, max_length=1000)


class PersonOption(BaseModel):
    id: int
    name: str
    role: UserRole
    college_name: str | None


# ── Conversations ────────────────────────────────────────────────────────────


class ConversationItem(BaseModel):
    id: int
    student: str
    channel: str
    college_name: str | None
    message_count: int
    last_message: str
    created_at: datetime
    last_message_at: datetime


class ConversationDetail(ConversationItem):
    messages: list[ChatTurn]


# ── Dashboard and monitoring ─────────────────────────────────────────────────


class Kpis(BaseModel):
    documents: int
    documents_ready: int
    documents_failed: int
    passages: int
    questions: int
    questions_before: int
    students: int
    open_escalations: int
    overdue_escalations: int
    resolved: int
    resolution_rate: float | None
    avg_first_reply_hours: float | None
    avg_resolution_hours: float | None


class DayPoint(BaseModel):
    day: date
    questions: int
    escalations: int
    resolved: int


class HeatCell(BaseModel):
    weekday: int  # 0 = Monday
    hour: int
    count: int


class LabelCount(BaseModel):
    key: str
    count: int


class CoverageRow(BaseModel):
    college_id: int
    college_name: str
    counts: dict[str, int]


class CollegeLoad(BaseModel):
    college_id: int | None
    college_name: str
    pending: int
    in_progress: int
    resolved: int


class PersonLoad(BaseModel):
    name: str
    open: int
    overdue: int


class DemandRow(BaseModel):
    college: str
    counts: dict[str, int]  # by branch


class RateRow(BaseModel):
    name: str
    on_time: int
    total: int


class DashboardResponse(BaseModel):
    days: int
    kpis: Kpis
    daily: list[DayPoint]
    heatmap: list[HeatCell]
    topics: list[LabelCount]
    categories: list[LabelCount]
    coverage: list[CoverageRow]
    escalations_by_college: list[CollegeLoad]
    workload: list[PersonLoad]
    attention: list[EscalationItem]
    unanswered: list[LabelCount]
    demand_branches: list[str]
    demand: list[DemandRow]
    ageing: list[LabelCount]
    on_time_by_college: list[RateRow]
    on_time_by_person: list[RateRow]
    channels: list[LabelCount]
    languages: list[LabelCount]
    answers_rated: int
    answers_helpful: int
    top_documents: list[LabelCount]
    unused_documents: int


class ServiceState(BaseModel):
    name: str
    state: Literal["ok", "warn", "down"]
    detail: str


class MonitoringResponse(BaseModel):
    services: list[ServiceState]
    processing: int
    failed: list[DocumentResponse]
    expiring: list[DocumentResponse]
    unrouted_escalations: int
    unrouted_conversations: int
    storage_bytes: int
    recent: list["AuditItem"]


class AuditItem(Row):
    id: int
    created_at: datetime
    actor_name: str
    actor_role: str | None
    action: str
    target_type: str
    target_name: str | None
    college_id: int | None
    college_name: str | None = None
    changes: dict[str, Any] | None
    ip_address: str | None


MonitoringResponse.model_rebuild()
