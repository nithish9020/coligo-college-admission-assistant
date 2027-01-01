"""Student questions that need a person: queue, replies and passing up."""

from datetime import datetime, timezone
from typing import Any, Literal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from api.core.access import (
    AccessScope,
    UserRole,
)
from api.core.database import system_session
from api.core.exceptions import (
    BadRequestError,
    NotAuthorizedError,
    ResourceNotFoundError,
)
from api.core.logging import get_logger
from api.models import (
    Conversation,
    ConversationMessage,
    Escalation,
    EscalationMessage,
    User,
)
from api.models.escalation import EscalationMessageKind, EscalationPriority
from api.schemas.portal import (
    ChatTurn,
    EscalationDetail,
    EscalationItem,
    EscalationPage,
    EscalationUpdate,
    PersonOption,
    ThreadMessage,
)
from api.services.conversation_service import append_turn, get_or_create_conversation
from api.services.portal.assignees import (
    can_answer,
    next_responder,
    people_for,
    responsible_units,
)
from api.services.portal.audit import apply_changes, record
from api.services.portal.documents import college_names
from api.services.portal.notifications import notify_escalation
from api.services.portal.routing import due_time
from api.services.whatsapp_service import send_text

logger = get_logger(__name__)

OPEN = Escalation.status != "resolved"


def whatsapp_number(sender: str) -> str | None:
    number = sender.removeprefix("whatsapp:").lstrip("+").strip()
    return number if number.isdigit() else None


def student_label(sender: str, scope: AccessScope) -> str:
    """How a student is shown. Phone numbers are masked except for admins."""
    number = whatsapp_number(sender)
    if number is None:
        return f"Web visitor {sender.split(':')[-1][-4:]}"
    if scope.role in (UserRole.SUPER_ADMIN, UserRole.ADMIN):
        return f"+{number}"
    return f"+{number[:2]} •••••• {number[-4:]}"


def is_overdue(escalation: Escalation, now: datetime) -> bool:
    """Late means nobody has answered by the due time."""
    return (
        escalation.status != "resolved"
        and escalation.first_reply_at is None
        and escalation.due_at is not None
        and escalation.due_at < now
    )


def overdue_filter(now: datetime) -> Any:
    return OPEN & Escalation.first_reply_at.is_(None) & (Escalation.due_at < now)


async def to_items(
    db: AsyncSession, scope: AccessScope, rows: list[Escalation]
) -> list[EscalationItem]:
    now = datetime.now(timezone.utc)
    names = await college_names(db, {r.college_id for r in rows if r.college_id})
    people: dict[int, str] = {}
    assignees = {r.assigned_to_id for r in rows if r.assigned_to_id}
    if assignees:
        # The owner can sit in a parent unit the viewer cannot open.
        async with system_session(db) as system_db:
            found = await system_db.execute(
                select(User.id, User.name).where(User.id.in_(assignees))
            )
            people = {r[0]: r[1] for r in found.all()}
    return [
        EscalationItem(
            id=r.id,
            sender=student_label(r.sender, scope),
            channel="whatsapp" if whatsapp_number(r.sender) else "web",
            query_text=r.query_text,
            reason=r.reason,
            status=r.status,  # type: ignore[arg-type]
            priority=EscalationPriority(r.priority),
            college_id=r.college_id,
            college_name=names.get(r.college_id or 0),
            assigned_to_id=r.assigned_to_id,
            assigned_to_name=people.get(r.assigned_to_id or 0),
            level=r.level,
            created_at=r.created_at,
            due_at=r.due_at,
            first_reply_at=r.first_reply_at,
            resolved_at=r.resolved_at,
            overdue=is_overdue(r, now),
        )
        for r in rows
    ]


async def list_escalations(
    db: AsyncSession,
    scope: AccessScope,
    page: int,
    size: int,
    college_id: int | None,
    status: str | None,
    priority: EscalationPriority | None,
    mine: bool,
    overdue: bool,
    search: str | None,
) -> EscalationPage:
    now = datetime.now(timezone.utc)
    where: list[Any] = []
    ids = scope.filter_ids(college_id)
    if ids is not None:
        where.append(Escalation.college_id.in_(ids))
    if priority:
        where.append(Escalation.priority == priority.value)
    if mine:
        where.append(Escalation.assigned_to_id == scope.user_id)
    if search and search.strip():
        where.append(Escalation.query_text.ilike(f"%{search.strip()}%"))
    counts = await db.execute(
        select(Escalation.status, func.count())
        .where(*where)
        .group_by(Escalation.status)
    )
    status_counts = {r[0]: r[1] for r in counts.all()}
    late = (
        await db.execute(
            select(func.count(Escalation.id)).where(*where, overdue_filter(now))
        )
    ).scalar() or 0
    if status:
        where.append(Escalation.status == status)
    if overdue:
        where.append(overdue_filter(now))
    total = (
        await db.execute(select(func.count(Escalation.id)).where(*where))
    ).scalar() or 0
    stmt = (
        select(Escalation)
        .where(*where)
        .order_by(
            (Escalation.status == "resolved"),
            Escalation.created_at.desc(),
            Escalation.id.desc(),
        )
        .offset((page - 1) * size)
        .limit(size)
    )
    rows = list((await db.execute(stmt)).scalars().all())
    return EscalationPage(
        items=await to_items(db, scope, rows),
        total=total,
        status_counts=status_counts,
        overdue=late,
    )


async def get_escalation(
    db: AsyncSession, scope: AccessScope, escalation_id: int
) -> Escalation:
    escalation = await db.get(Escalation, escalation_id)
    if escalation is None or not scope.can_access(escalation.college_id):
        raise ResourceNotFoundError("Escalation not found")
    return escalation


async def _transcript(db: AsyncSession, escalation: Escalation) -> list[ChatTurn]:
    """The chat the question came from. Read in a system session: the chat may
    have moved on to another college since, but this question is the viewer's."""
    async with system_session(db) as system_db:
        conversation_id = (
            await system_db.execute(
                select(Conversation.id)
                .where(
                    Conversation.session_key == escalation.sender,
                    Conversation.created_at <= escalation.created_at,
                )
                .order_by(Conversation.created_at.desc())
                .limit(1)
            )
        ).scalar()
        if conversation_id is None:
            return []
        stmt = (
            select(ConversationMessage)
            .where(ConversationMessage.conversation_id == conversation_id)
            .order_by(ConversationMessage.id.desc())
            .limit(40)
        )
        turns = list((await system_db.execute(stmt)).scalars().all())
    return [ChatTurn.model_validate(t) for t in reversed(turns)]


async def get_detail(
    db: AsyncSession, scope: AccessScope, escalation_id: int
) -> EscalationDetail:
    escalation = await get_escalation(db, scope, escalation_id)
    item = (await to_items(db, scope, [escalation]))[0]
    thread = (
        (
            await db.execute(
                select(EscalationMessage)
                .where(EscalationMessage.escalation_id == escalation.id)
                .order_by(EscalationMessage.id)
            )
        )
        .scalars()
        .all()
    )
    messages = [ThreadMessage.model_validate(m) for m in thread]
    if escalation.counselor_reply and not any(m.kind == "REPLY" for m in messages):
        # Answered before replies were kept as a thread.
        messages.append(
            ThreadMessage(
                id=0,
                kind="REPLY",
                body=escalation.counselor_reply,
                author_name=None,
                delivered=None,
                created_at=escalation.resolved_at or escalation.created_at,
            )
        )
    return EscalationDetail(
        **item.model_dump(),
        thread=messages,
        transcript=await _transcript(db, escalation),
    )


def _event(db: AsyncSession, scope: AccessScope, escalation_id: int, body: str) -> None:
    db.add(
        EscalationMessage(
            escalation_id=escalation_id,
            kind=EscalationMessageKind.SYSTEM,
            body=body,
            author_id=scope.user_id,
            author_name=scope.user_name,
        )
    )


def _set_status(escalation: Escalation, status: str, now: datetime) -> None:
    escalation.status = status
    escalation.resolved_at = now if status == "resolved" else None


async def reply(
    db: AsyncSession,
    scope: AccessScope,
    escalation_id: int,
    message: str,
    kind: Literal["REPLY", "NOTE"],
    resolve: bool,
) -> None:
    """Answer the student, or leave a note for colleagues.

    A reply is saved before it is sent, so a failed send is visible in the
    thread and the question stays open."""
    escalation = await get_escalation(db, scope, escalation_id)
    text = message.strip()
    if not text:
        raise BadRequestError("Write a message first")
    entry = EscalationMessage(
        escalation_id=escalation.id,
        kind=kind,
        body=text,
        author_id=scope.user_id,
        author_name=scope.user_name,
    )
    db.add(entry)
    if kind == "NOTE":
        await db.commit()
        return
    names = await college_names(db, {escalation.college_id or 0})
    sender, number = escalation.sender, whatsapp_number(escalation.sender)
    await db.commit()

    if number:
        who = names.get(escalation.college_id or 0) or "the admission team"
        entry.delivered = await send_text(
            number,
            f"*Message from {who}:*\n\n{text}\n\n"
            "_(You can reply directly to continue chatting with the counselor)_",
        )
        if not entry.delivered:
            await db.commit()
            return

    now = datetime.now(timezone.utc)
    escalation.counselor_reply = text
    escalation.first_reply_at = escalation.first_reply_at or now
    if escalation.assigned_to_id is None:
        escalation.assigned_to_id = scope.user_id
    _set_status(escalation, "resolved" if resolve else "in_progress", now)
    record(
        db,
        scope,
        "ESCALATION_RESOLVED" if resolve else "ESCALATION_REPLIED",
        "escalation",
        escalation.id,
        f"Question #{escalation.id}",
        escalation.college_id,
    )
    await db.commit()
    await _remember_reply(db, sender, escalation.college_id, text)


async def _remember_reply(
    db: AsyncSession, sender: str, college_id: int | None, text: str
) -> None:
    """Add the reply to the chat, so the assistant knows what was said."""
    try:
        async with system_session(db) as system_db:
            conversation = await get_or_create_conversation(system_db, sender)
            if conversation.college_id is None:
                conversation.college_id = college_id
            await append_turn(
                system_db, conversation, "assistant", f"[Counselor Reply]: {text}"
            )
            await system_db.commit()
    except Exception as e:
        logger.error("failed_to_append_counselor_turn", error=str(e))


# ── Who can take a question ──────────────────────────────────────────────────


async def assignable_people(
    db: AsyncSession, scope: AccessScope, escalation_id: int
) -> list[PersonOption]:
    escalation = await get_escalation(db, scope, escalation_id)
    async with system_session(db) as system_db:
        units = await responsible_units(system_db, escalation.college_id)
        users = await people_for(system_db, units)
        names = await college_names(
            system_db, {u.college_id for u in users if u.college_id}
        )
    return [
        PersonOption(
            id=u.id,
            name=u.name,
            role=u.role,
            college_name=names.get(u.college_id or 0),
        )
        for u in users
        # Platform admins are reached by passing the question up.
        if scope.is_super_admin or u.role != UserRole.SUPER_ADMIN
    ]


async def _assign(
    db: AsyncSession, scope: AccessScope, escalation: Escalation, user_id: int | None
) -> dict[str, Any]:
    if user_id == escalation.assigned_to_id:
        return {}
    text = "Unassigned"
    if user_id is not None:
        async with system_session(db) as system_db:
            units = await responsible_units(system_db, escalation.college_id)
            user = await system_db.get(User, user_id)
        if user is None or not can_answer(user, units):
            raise BadRequestError("This person cannot answer for this college")
        if user.role == UserRole.SUPER_ADMIN and not scope.is_super_admin:
            raise NotAuthorizedError("Use “Pass up” to reach a platform admin")
        text = f"Assigned to {user.name}"
        if user.id != scope.user_id:
            await notify_escalation(
                db,
                escalation,
                [user.id],
                f"{scope.user_name} gave you a question",
                f"assigned:{datetime.now(timezone.utc):%Y%m%d%H%M%S}",
            )
    _event(db, scope, escalation.id, text)
    return apply_changes(escalation, {"assigned_to_id": user_id})


async def update_escalation(
    db: AsyncSession, scope: AccessScope, escalation_id: int, data: EscalationUpdate
) -> None:
    escalation = await get_escalation(db, scope, escalation_id)
    updates = data.model_dump(exclude_unset=True)
    now = datetime.now(timezone.utc)
    changes: dict[str, Any] = {}

    if "college_id" in updates and updates["college_id"] != escalation.college_id:
        if updates["college_id"] is None:
            raise BadRequestError("Choose the college this question belongs to")
        scope.assert_can_access(updates["college_id"])
        name = (await college_names(db, {updates["college_id"]})).get(
            updates["college_id"]
        )
        if name is None:
            raise BadRequestError("The selected college does not exist")
        changes |= apply_changes(escalation, {"college_id": updates["college_id"]})
        escalation.assigned_to_id = None
        _event(db, scope, escalation.id, f"Moved to {name}")
        if "assigned_to_id" not in updates:
            async with system_session(db) as system_db:
                person = await next_responder(system_db, escalation.college_id)
            if person is not None:
                updates["assigned_to_id"] = person.id

    if "assigned_to_id" in updates:
        changes |= await _assign(db, scope, escalation, updates["assigned_to_id"])

    priority = updates.get("priority")
    if priority is not None and priority.value != escalation.priority:
        changes |= apply_changes(escalation, {"priority": priority.value})
        escalation.due_at = due_time(priority, escalation.created_at)
        _event(db, scope, escalation.id, f"Priority set to {priority.value.lower()}")

    status = updates.get("status")
    if status is not None and status != escalation.status:
        changes["status"] = [escalation.status, status]
        _set_status(escalation, status, now)
        words = {
            "pending": "Reopened",
            "in_progress": "Took over the chat",
            "resolved": "Marked as resolved",
        }
        _event(db, scope, escalation.id, words[status])

    if changes:
        record(
            db,
            scope,
            "ESCALATION_UPDATED",
            "escalation",
            escalation.id,
            f"Question #{escalation.id}",
            escalation.college_id,
            changes,
        )
    await db.commit()


async def _next_person(
    system_db: AsyncSession, escalation: Escalation, actor_id: int
) -> User | None:
    """The line manager of whoever holds it; failing that, the nearest admin
    going up the hierarchy; failing that, a platform admin."""
    units = await responsible_units(system_db, escalation.college_id)
    skip = {actor_id, escalation.assigned_to_id}
    holder = await system_db.get(User, escalation.assigned_to_id or actor_id)
    seen: set[int] = set()
    while holder is not None and holder.manager_id and holder.manager_id not in seen:
        seen.add(holder.manager_id)
        holder = await system_db.get(User, holder.manager_id)
        if holder and holder.id not in skip and can_answer(holder, units):
            return holder
    # Where the current holder sits: never pass a question back down.
    current = await system_db.get(User, escalation.assigned_to_id or actor_id)
    if current is not None and current.role == UserRole.SUPER_ADMIN:
        return None
    people = [u for u in await people_for(system_db, units) if u.id not in skip]
    order = {unit: i for i, unit in enumerate(units)}
    floor = order.get(current.college_id or 0, 0) if current else 0
    above_admin = current is not None and current.role == UserRole.ADMIN
    admins = [
        u
        for u in people
        if u.role == UserRole.ADMIN
        and (order[u.college_id or 0] > floor or not above_admin)
        and order[u.college_id or 0] >= floor
    ]
    if admins:
        return min(admins, key=lambda u: order[u.college_id or 0])
    return next((u for u in people if u.role == UserRole.SUPER_ADMIN), None)


async def escalate(
    db: AsyncSession, scope: AccessScope, escalation_id: int, note: str | None
) -> None:
    escalation = await get_escalation(db, scope, escalation_id)
    if escalation.status == "resolved":
        raise BadRequestError("This question is already resolved")
    async with system_session(db) as system_db:
        target = await _next_person(system_db, escalation, scope.user_id)
    if target is None:
        raise BadRequestError("There is nobody above you to pass this to")
    now = datetime.now(timezone.utc)
    escalation.assigned_to_id = target.id
    escalation.level += 1
    if escalation.priority in (EscalationPriority.LOW, EscalationPriority.NORMAL):
        escalation.priority = EscalationPriority.HIGH.value
        sooner = due_time(EscalationPriority.HIGH, now)
        escalation.due_at = min(escalation.due_at or sooner, sooner)
    _event(db, scope, escalation.id, f"Passed up to {target.name}")
    await notify_escalation(
        db,
        escalation,
        [target.id],
        f"{scope.user_name} passed a question up to you",
        f"level:{escalation.level}",
    )
    if note and note.strip():
        db.add(
            EscalationMessage(
                escalation_id=escalation.id,
                kind=EscalationMessageKind.NOTE,
                body=note.strip(),
                author_id=scope.user_id,
                author_name=scope.user_name,
            )
        )
    record(
        db,
        scope,
        "ESCALATION_PASSED_UP",
        "escalation",
        escalation.id,
        f"Question #{escalation.id}",
        escalation.college_id,
        {"assigned_to": [None, target.name]},
    )
    await db.commit()
