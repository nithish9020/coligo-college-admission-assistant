"""Messages under the bell: new, passed up, late, failed and expiring."""

import asyncio
from collections.abc import Iterable
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from api.core.access import AccessLevel, AccessScope, Module
from api.core.logging import get_logger
from api.models import CollegeDocument, Escalation, Notification, User
from api.schemas.portal import NotificationItem, NotificationList
from api.services.portal.assignees import responders

logger = get_logger(__name__)

SWEEP_SECONDS = 300
# After a long stop, old events are not announced all at once.
SWEEP_WINDOW = timedelta(days=7)
EXPIRY_NOTICE = timedelta(days=7)


async def notify(
    db: AsyncSession,
    user_ids: Iterable[int | None],
    module: Module,
    college_id: int | None,
    title: str,
    body: str,
    target_id: int | None,
    event_key: str,
) -> None:
    """Tell people once about one event (the caller commits)."""
    rows = [
        {
            "user_id": user_id,
            "module": module,
            "college_id": college_id,
            "title": title[:200],
            "body": " ".join(body.split())[:300],
            "target_id": target_id,
            "event_key": event_key,
        }
        for user_id in {u for u in user_ids if u}
    ]
    if rows:
        await db.execute(insert(Notification).values(rows).on_conflict_do_nothing())


async def notify_escalation(
    db: AsyncSession,
    escalation: Escalation,
    user_ids: Iterable[int | None],
    title: str,
    event: str,
) -> None:
    await notify(
        db,
        user_ids,
        Module.ESCALATIONS,
        escalation.college_id,
        title,
        escalation.query_text,
        escalation.id,
        f"escalation:{escalation.id}:{event}",
    )


def _mine(scope: AccessScope) -> list[Any]:
    modules = [m for m in Module if scope.level(m) != AccessLevel.NONE]
    return [Notification.user_id == scope.user_id, Notification.module.in_(modules)]


async def list_notifications(db: AsyncSession, scope: AccessScope) -> NotificationList:
    mine = _mine(scope)
    unread = await db.execute(
        select(func.count(Notification.id)).where(*mine, Notification.read_at.is_(None))
    )
    rows = await db.execute(
        select(Notification).where(*mine).order_by(Notification.id.desc()).limit(30)
    )
    return NotificationList(
        unread=unread.scalar() or 0,
        items=[NotificationItem.model_validate(n) for n in rows.scalars()],
    )


async def mark_read(
    db: AsyncSession, scope: AccessScope, notification_id: int | None
) -> None:
    """One message, or all of them."""
    stmt = update(Notification).where(
        Notification.user_id == scope.user_id, Notification.read_at.is_(None)
    )
    if notification_id is not None:
        stmt = stmt.where(Notification.id == notification_id)
    await db.execute(stmt.values(read_at=datetime.now(timezone.utc)))
    await db.commit()


# ── Events that come from time passing ───────────────────────────────────────


async def sweep(db: AsyncSession) -> None:
    """Announce late answers and documents about to expire."""
    now = datetime.now(timezone.utc)
    late = select(Escalation).where(
        Escalation.status != "resolved",
        Escalation.first_reply_at.is_(None),
        Escalation.due_at < now,
        Escalation.due_at > now - SWEEP_WINDOW,
    )
    for escalation in (await db.execute(late)).scalars().all():
        people: list[int | None] = [escalation.assigned_to_id]
        if escalation.assigned_to_id:
            owner = await db.get(User, escalation.assigned_to_id)
            people.append(owner.manager_id if owner else None)
        else:
            people.extend(u.id for u in await responders(db, escalation.college_id))
        await notify_escalation(
            db, escalation, people, "A student is still waiting", "late"
        )

    today = now.date()
    expiring = select(CollegeDocument).where(
        CollegeDocument.valid_until >= today,
        CollegeDocument.valid_until <= today + EXPIRY_NOTICE,
    )
    for document in (await db.execute(expiring)).scalars().all():
        await notify(
            db,
            [document.uploaded_by_id],
            Module.DOCUMENTS,
            document.college_id,
            "A document is about to expire",
            f"{document.title}, valid until {document.valid_until:%d %b %Y}",
            document.id,
            f"document:{document.id}:expiry:{document.valid_until}",
        )
    await db.commit()


async def sweep_forever(sessions: async_sessionmaker[AsyncSession]) -> None:
    while True:
        try:
            async with sessions() as db:
                await sweep(db)
        except Exception as e:
            logger.error("notification_sweep_failed", error=str(e))
        await asyncio.sleep(SWEEP_SECONDS)
