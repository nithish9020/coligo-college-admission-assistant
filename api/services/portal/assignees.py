"""Who can answer a college's questions, and who gets the next one."""

from datetime import datetime, timezone

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from api.core.access import (
    LEVEL_RANK,
    AccessLevel,
    Module,
    UserRole,
    UserStatus,
)
from api.models import College, Escalation, User

# Front line first; admins get a question only when nobody else can answer.
_ORDER = {UserRole.STAFF: 0, UserRole.MANAGER: 1, UserRole.ADMIN: 2}


async def responsible_units(db: AsyncSession, college_id: int | None) -> list[int]:
    """The college, the units above it, then the unit that manages it."""
    if college_id is None:
        return []
    rows = await db.execute(
        select(College.id, College.parent_id, College.managed_by_id).where(
            College.deleted_at.is_(None)
        )
    )
    tree = {cid: (parent, manager) for cid, parent, manager in rows.all()}
    units: list[int] = []
    current: int | None = college_id
    while current is not None and current in tree and current not in units:
        units.append(current)
        current = tree[current][0]
    manager = tree.get(college_id, (None, None))[1]
    if manager and manager not in units:
        units.append(manager)
    return units


def can_answer(user: User, units: list[int]) -> bool:
    if (
        user.deleted_at is not None
        or user.status != UserStatus.ACTIVE
        or user.access_expired(datetime.now(timezone.utc))
    ):
        return False
    if user.role == UserRole.SUPER_ADMIN:
        return True
    if user.role == UserRole.AUDITOR or user.college_id not in units:
        return False
    levels = {m.module: m.access for m in user.module_access}
    level = levels.get(Module.ESCALATIONS, AccessLevel.NONE)
    return LEVEL_RANK[level] >= LEVEL_RANK[AccessLevel.EDIT]


async def people_for(system_db: AsyncSession, units: list[int]) -> list[User]:
    stmt = select(User).where(
        User.deleted_at.is_(None),
        or_(User.college_id.in_(units), User.role == UserRole.SUPER_ADMIN),
    )
    users = (await system_db.execute(stmt.order_by(User.name))).scalars().all()
    return [u for u in users if can_answer(u, units)]


async def responders(system_db: AsyncSession, college_id: int | None) -> list[User]:
    """Everyone who can answer in the nearest unit that has somebody, going up
    the hierarchy. Platform admins only when there is no one else."""
    units = await responsible_units(system_db, college_id)
    people = await people_for(system_db, units)
    for unit in units:
        found = [u for u in people if u.college_id == unit]
        if found:
            return found
    return [u for u in people if u.role == UserRole.SUPER_ADMIN]


async def next_responder(
    system_db: AsyncSession, college_id: int | None
) -> User | None:
    """The person with the fewest open questions, front line first."""
    people = [u for u in await responders(system_db, college_id) if u.role in _ORDER]
    if not people:
        return None
    rows = await system_db.execute(
        select(Escalation.assigned_to_id, func.count())
        .where(
            Escalation.status != "resolved",
            Escalation.assigned_to_id.in_([u.id for u in people]),
        )
        .group_by(Escalation.assigned_to_id)
    )
    load = {r[0]: r[1] for r in rows.all()}
    return min(people, key=lambda u: (_ORDER[u.role], load.get(u.id, 0), u.id))
