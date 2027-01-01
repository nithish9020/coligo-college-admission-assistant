"""Numbers for the dashboard, and the state of the system for monitoring."""

from datetime import date, datetime, timedelta, timezone
from time import perf_counter
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import case, func, literal_column, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from api.core.access import AccessLevel, AccessScope, Module
from api.core.config import settings
from api.models import (
    AuditEvent,
    CollegeDocument,
    Conversation,
    ConversationMessage,
    Document,
    DocumentChunk,
    Escalation,
)
from api.models.college_document import IngestStatus
from api.schemas.portal import (
    AuditItem,
    CollegeLoad,
    CoverageRow,
    DashboardResponse,
    DayPoint,
    HeatCell,
    Kpis,
    LabelCount,
    MonitoringResponse,
    Page,
    PersonLoad,
    ServiceState,
)
from api.services.portal import demand
from api.services.portal.colleges import list_colleges
from api.services.portal.documents import college_names, to_responses
from api.services.portal.escalations import OPEN, overdue_filter, to_items

IST = ZoneInfo("Asia/Kolkata")
_IST_SQL: Any = literal_column("'Asia/Kolkata'")

# First match wins. Words students actually use, matched whole.
TOPICS = (
    ("Scholarships", r"\y(scholarships?|first graduate|7\.5)\y"),
    ("Hostel", r"\y(hostels?|mess|accommodation)\y"),
    ("Fees", r"\y(fees?|cost|payment)\y"),
    ("Placements", r"\y(placements?|salary|package|recruiters?|lpa)\y"),
    ("Cutoffs and ranks", r"\y(cut ?-?offs?|ranks?|marks?)\y"),
    ("Counselling", r"\y(counsell?ing|choices?|rounds?|upward|allotment|tnea)\y"),
    ("Admission", r"\y(admissions?|apply|eligib\w*|documents?|certificates?)\y"),
    ("Courses", r"\y(courses?|branch(es)?|department|cse|ece|eee|aids|mech|civil)\y"),
)


def _college_filter(column: Any, ids: list[int] | None) -> list[Any]:
    return [] if ids is None else [column.in_(ids)]


def topic_of(column: Any) -> Any:
    return case(*((column.op("~*")(p), name) for name, p in TOPICS), else_="Other")


async def _scalar(db: AsyncSession, stmt: Any) -> Any:
    return (await db.execute(stmt)).scalar()


def _ist(column: Any) -> Any:
    return func.timezone(_IST_SQL, column)


async def dashboard(
    db: AsyncSession, scope: AccessScope, days: int, college_id: int | None
) -> DashboardResponse:
    ids = scope.filter_ids(college_id)
    now = datetime.now(timezone.utc)
    first_day = now.astimezone(IST).date() - timedelta(days=days - 1)
    start = datetime.combine(first_day, datetime.min.time(), IST)
    before = start - timedelta(days=days)

    chats = _college_filter(Conversation.college_id, ids)
    escs = _college_filter(Escalation.college_id, ids)
    docs = _college_filter(CollegeDocument.college_id, ids)

    def asked(*columns: Any) -> Any:
        """Student messages in the period. Joined to the chat, which is what
        carries the college and so the row-level filter."""
        return (
            select(*columns)
            .select_from(ConversationMessage)
            .join(Conversation, Conversation.id == ConversationMessage.conversation_id)
            .where(ConversationMessage.role == "user", *chats)
        )

    sent = ConversationMessage.created_at
    status_rows = await db.execute(
        select(
            CollegeDocument.status,
            func.count(),
            func.coalesce(func.sum(CollegeDocument.chunk_count), 0),
        )
        .where(*docs)
        .group_by(CollegeDocument.status)
    )
    by_status = {s: (n, chunks) for s, n, chunks in status_rows.all()}

    opened = select(func.count(Escalation.id)).where(
        *escs, Escalation.created_at >= start
    )
    new_count = await _scalar(db, opened) or 0
    new_resolved = (
        await _scalar(db, opened.where(Escalation.status == "resolved"))
    ) or 0
    hours = func.extract("epoch", Escalation.first_reply_at - Escalation.created_at)
    solve = func.extract("epoch", Escalation.resolved_at - Escalation.created_at)
    in_period = (*escs, Escalation.created_at >= start)
    reply_s = await _scalar(db, select(func.avg(hours)).where(*in_period))
    solve_s = await _scalar(
        db,
        select(func.avg(solve)).where(*in_period, Escalation.status == "resolved"),
    )

    kpis = Kpis(
        documents=sum(n for n, _ in by_status.values()),
        documents_ready=by_status.get(IngestStatus.READY, (0, 0))[0],
        documents_failed=by_status.get(IngestStatus.FAILED, (0, 0))[0],
        passages=by_status.get(IngestStatus.READY, (0, 0))[1],
        questions=await _scalar(db, asked(func.count()).where(sent >= start)) or 0,
        questions_before=await _scalar(
            db, asked(func.count()).where(sent >= before, sent < start)
        )
        or 0,
        students=await _scalar(
            db,
            asked(func.count(func.distinct(Conversation.session_key))).where(
                sent >= start
            ),
        )
        or 0,
        open_escalations=await _scalar(
            db, select(func.count(Escalation.id)).where(*escs, OPEN)
        )
        or 0,
        overdue_escalations=await _scalar(
            db, select(func.count(Escalation.id)).where(*escs, overdue_filter(now))
        )
        or 0,
        resolved=new_resolved,
        resolution_rate=round(new_resolved / new_count, 3) if new_count else None,
        avg_first_reply_hours=round(float(reply_s) / 3600, 1)
        if reply_s is not None
        else None,
        avg_resolution_hours=round(float(solve_s) / 3600, 1)
        if solve_s is not None
        else None,
    )

    weekday = func.extract("isodow", _ist(sent)) - 1
    hour = func.extract("hour", _ist(sent))
    heat = await db.execute(
        asked(weekday, hour, func.count())
        .where(sent >= start)
        .group_by(literal_column("1"), literal_column("2"))
    )
    topic = topic_of(ConversationMessage.content)
    topics = await db.execute(
        asked(topic, func.count())
        .where(sent >= start)
        .group_by(literal_column("1"))
        .order_by(func.count().desc())
    )
    can_see_questions = scope.level(Module.ESCALATIONS) != AccessLevel.NONE
    return DashboardResponse(
        days=days,
        kpis=kpis,
        daily=await _daily(db, asked, escs, start, first_day, days),
        heatmap=[
            HeatCell(weekday=int(d), hour=int(h), count=n) for d, h, n in heat.all()
        ],
        topics=[LabelCount(key=k, count=n) for k, n in topics.all()],
        categories=await _categories(db, docs),
        coverage=await _coverage(db, scope, ids, docs),
        escalations_by_college=await _by_college(db, escs),
        workload=await _workload(db, scope, escs, now) if can_see_questions else [],
        attention=await _attention(db, scope, escs, now) if can_see_questions else [],
        unanswered=await demand.unanswered(db, ids, start, topic_of),
        demand_branches=list(demand.BRANCHES),
        demand=await demand.demand(db, chats, start),
        ageing=await demand.ageing(db, escs, now),
        channels=await demand.channels(db, asked, start),
        languages=await demand.languages(db, asked, start),
        **await demand.ratings(db, chats, start),
        **await demand.document_use(db, docs),
        on_time_by_college=await demand.on_time_by_college(db, escs, start, now),
        on_time_by_person=await demand.on_time_by_person(db, escs, start, now)
        if can_see_questions
        else [],
    )


async def _daily(
    db: AsyncSession, asked: Any, escs: list[Any], start: datetime, first: date, n: int
) -> list[DayPoint]:
    async def per_day(stmt: Any) -> dict[date, int]:
        rows = await db.execute(stmt.group_by(literal_column("1")))
        return {r[0]: r[1] for r in rows.all()}

    sent = ConversationMessage.created_at
    questions = await per_day(
        asked(func.date(_ist(sent)), func.count()).where(sent >= start)
    )
    series = []
    for column in (Escalation.created_at, Escalation.resolved_at):
        series.append(
            await per_day(
                select(func.date(_ist(column)), func.count()).where(
                    *escs, column >= start
                )
            )
        )
    days = [first + timedelta(days=i) for i in range(n)]
    return [
        DayPoint(
            day=d,
            questions=questions.get(d, 0),
            escalations=series[0].get(d, 0),
            resolved=series[1].get(d, 0),
        )
        for d in days
    ]


async def _categories(db: AsyncSession, docs: list[Any]) -> list[LabelCount]:
    rows = await db.execute(
        select(CollegeDocument.category, func.count())
        .where(*docs)
        .group_by(CollegeDocument.category)
        .order_by(func.count().desc())
    )
    return [LabelCount(key=c.value, count=n) for c, n in rows.all()]


async def _coverage(
    db: AsyncSession, scope: AccessScope, ids: list[int] | None, docs: list[Any]
) -> list[CoverageRow]:
    """Searchable documents per college and category: the gaps are the point,
    so colleges with nothing uploaded are listed too."""
    rows = await db.execute(
        select(CollegeDocument.college_id, CollegeDocument.category, func.count())
        .where(*docs, CollegeDocument.status == IngestStatus.READY)
        .group_by(CollegeDocument.college_id, CollegeDocument.category)
    )
    counts: dict[int, dict[str, int]] = {}
    for cid, category, n in rows.all():
        counts.setdefault(cid, {})[category.value] = n
    colleges = [
        c for c in await list_colleges(db, scope) if ids is None or c.id in set(ids)
    ]
    colleges.sort(key=lambda c: (-sum(counts.get(c.id, {}).values()), c.college_name))
    return [
        CoverageRow(
            college_id=c.id,
            college_name=c.short_name or c.college_name,
            counts=counts.get(c.id, {}),
        )
        for c in colleges[:25]
    ]


async def _by_college(db: AsyncSession, escs: list[Any]) -> list[CollegeLoad]:
    rows = await db.execute(
        select(Escalation.college_id, Escalation.status, func.count())
        .where(*escs)
        .group_by(Escalation.college_id, Escalation.status)
    )
    loads: dict[int | None, dict[str, int]] = {}
    for cid, status, n in rows.all():
        loads.setdefault(cid, {})[status] = n
    names = await college_names(db, {c for c in loads if c})
    items = [
        CollegeLoad(
            college_id=cid,
            college_name=names.get(cid or 0, "Not routed yet"),
            pending=s.get("pending", 0),
            in_progress=s.get("in_progress", 0),
            resolved=s.get("resolved", 0),
        )
        for cid, s in loads.items()
    ]
    items.sort(key=lambda i: -(i.pending + i.in_progress))
    return items[:10]


async def _workload(
    db: AsyncSession, scope: AccessScope, escs: list[Any], now: datetime
) -> list[PersonLoad]:
    stmt = select(Escalation).where(*escs, OPEN).limit(1000)
    items = await to_items(db, scope, list((await db.execute(stmt)).scalars().all()))
    loads: dict[str, PersonLoad] = {}
    for item in items:
        name = item.assigned_to_name or "Nobody yet"
        load = loads.setdefault(name, PersonLoad(name=name, open=0, overdue=0))
        load.open += 1
        load.overdue += item.overdue
    return sorted(loads.values(), key=lambda p: -p.open)[:8]


async def _attention(
    db: AsyncSession, scope: AccessScope, escs: list[Any], now: datetime
) -> list[Any]:
    rank = case(
        (Escalation.priority == "URGENT", 0),
        (Escalation.priority == "HIGH", 1),
        else_=2,
    )
    stmt = (
        select(Escalation)
        .where(*escs, OPEN)
        .order_by(overdue_filter(now).desc(), rank, Escalation.created_at)
        .limit(6)
    )
    return await to_items(db, scope, list((await db.execute(stmt)).scalars().all()))


# ── Monitoring ───────────────────────────────────────────────────────────────


async def _services(db: AsyncSession) -> list[ServiceState]:
    def configured(name: str, ok: bool, yes: str, no: str) -> ServiceState:
        return ServiceState(
            name=name, state="ok" if ok else "warn", detail=yes if ok else no
        )

    began = perf_counter()
    await db.execute(text("SELECT 1"))
    took = (perf_counter() - began) * 1000
    official = await _scalar(
        db, select(func.count(Document.id)).where(Document.college_id.is_(None))
    )
    llm = any(
        (
            settings.GEMINI_API_KEY,
            settings.GROQ_API_KEY,
            settings.LLM_API_KEY,
            settings.OPENAI_API_KEY,
            settings.NVIDIA_API_KEY,
            settings.DEEPSEEK_API_KEY,
        )
    )
    return [
        ServiceState(name="Database", state="ok", detail=f"Answered in {took:.0f} ms"),
        ServiceState(
            name="Official TNEA documents",
            state="ok" if official else "warn",
            detail=f"{official} in search" if official else "None loaded yet",
        ),
        configured(
            "Document search (embeddings)",
            bool(settings.GEMINI_API_KEY),
            "Key is set",
            "GEMINI_API_KEY is missing: uploads cannot be indexed",
        ),
        configured(
            "Answer model", llm, f"Provider: {settings.LLM_PROVIDER}", "No key is set"
        ),
        configured(
            "WhatsApp",
            bool(settings.WHATSAPP_PHONE_NUMBER_ID and settings.WHATSAPP_ACCESS_TOKEN),
            "Credentials are set",
            "Not connected: replies to WhatsApp students cannot be sent",
        ),
    ]


async def monitoring(
    db: AsyncSession, scope: AccessScope, college_id: int | None
) -> MonitoringResponse:
    ids = scope.filter_ids(college_id)
    docs = _college_filter(CollegeDocument.college_id, ids)
    today = datetime.now(IST).date()

    async def documents(*where: Any, order: Any) -> list[Any]:
        stmt = select(CollegeDocument).where(*docs, *where).order_by(order).limit(20)
        return await to_responses(db, list((await db.execute(stmt)).scalars().all()))

    unrouted_escalations = unrouted_conversations = 0
    if scope.is_super_admin:
        unrouted_escalations = await _scalar(
            db,
            select(func.count(Escalation.id)).where(
                OPEN, Escalation.college_id.is_(None)
            ),
        )
        unrouted_conversations = await _scalar(
            db,
            select(func.count(Conversation.id)).where(
                Conversation.college_id.is_(None)
            ),
        )
    return MonitoringResponse(
        services=await _services(db),
        processing=await _scalar(
            db,
            select(func.count(CollegeDocument.id)).where(
                *docs, CollegeDocument.status == IngestStatus.PROCESSING
            ),
        )
        or 0,
        failed=await documents(
            CollegeDocument.status == IngestStatus.FAILED,
            order=CollegeDocument.updated_at.desc(),
        ),
        expiring=await documents(
            CollegeDocument.valid_until <= today + timedelta(days=30),
            order=CollegeDocument.valid_until,
        ),
        unrouted_escalations=unrouted_escalations,
        unrouted_conversations=unrouted_conversations,
        storage_bytes=await _scalar(
            db,
            select(func.coalesce(func.sum(CollegeDocument.size_bytes), 0)).where(*docs),
        ),
        recent=(await list_audit(db, scope, 1, 12, college_id, None, None)).items,
    )


async def list_audit(
    db: AsyncSession,
    scope: AccessScope,
    page: int,
    size: int,
    college_id: int | None,
    target_type: str | None,
    search: str | None,
) -> Page[AuditItem]:
    # AuditEvent has no automatic row filter (see the model), so this is the
    # only place it is read and the college filter is always applied.
    where = _college_filter(AuditEvent.college_id, scope.filter_ids(college_id))
    if target_type:
        where.append(AuditEvent.target_type == target_type)
    if search and search.strip():
        term = f"%{search.strip()}%"
        where.append(
            AuditEvent.actor_name.ilike(term) | AuditEvent.target_name.ilike(term)
        )
    total = await _scalar(db, select(func.count(AuditEvent.id)).where(*where)) or 0
    stmt = (
        select(AuditEvent)
        .where(*where)
        .order_by(AuditEvent.id.desc())
        .offset((page - 1) * size)
        .limit(size)
    )
    rows = list((await db.execute(stmt)).scalars().all())
    names = await college_names(db, {r.college_id for r in rows if r.college_id})
    items = []
    for row in rows:
        item = AuditItem.model_validate(row)
        item.college_name = names.get(row.college_id or 0)
        items.append(item)
    return Page(items=items, total=total)


async def official_documents(db: AsyncSession) -> list[dict[str, Any]]:
    """The shared TNEA knowledge base, which belongs to no college."""
    stmt = (
        select(
            Document.id,
            Document.document_ref,
            Document.created_at,
            func.count(DocumentChunk.id).label("chunk_count"),
        )
        .outerjoin(DocumentChunk, DocumentChunk.document_id == Document.id)
        .where(Document.college_id.is_(None))
        .group_by(Document.id)
        .order_by(Document.document_ref)
    )
    return [dict(row._mapping) for row in (await db.execute(stmt)).all()]
