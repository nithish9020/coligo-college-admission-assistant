"""Colleges and the hierarchy above and below them."""

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from api.core.access import AccessScope
from api.core.exceptions import (
    BadRequestError,
    ConflictError,
    NotAuthorizedError,
    ResourceNotFoundError,
)
from api.models import College, CollegeDocument, Course, Escalation, Facility, User
from api.schemas.brochure_extraction import ApplyBrochureExtractionRequest
from api.schemas.portal import CollegeCreate, CollegeResponse, CollegeUpdate
from api.services.portal.audit import apply_changes, record

Tree = dict[int, int | None]


async def _tree(db: AsyncSession) -> Tree:
    rows = await db.execute(
        select(College.id, College.parent_id).where(College.deleted_at.is_(None))
    )
    return {r[0]: r[1] for r in rows.all()}


def descendants(tree: Tree, root: int) -> set[int]:
    children: dict[int, list[int]] = {}
    for cid, parent in tree.items():
        if parent is not None:
            children.setdefault(parent, []).append(cid)
    found: set[int] = set()
    queue = [root]
    while queue:
        for child in children.get(queue.pop(), []):
            if child not in found:
                found.add(child)
                queue.append(child)
    return found


async def reachable_college_ids(db: AsyncSession, college_id: int) -> frozenset[int]:
    """Own college, everything below it, and the ones it manages."""
    tree = await _tree(db)
    if college_id not in tree:
        return frozenset()
    managed = await db.execute(
        select(College.id).where(
            College.managed_by_id == college_id, College.deleted_at.is_(None)
        )
    )
    ids = {college_id} | descendants(tree, college_id)
    return frozenset(ids | {cid for (cid,) in managed.all()})


async def get_college(db: AsyncSession, scope: AccessScope, college_id: int) -> College:
    scope.assert_can_access(college_id)
    college = await db.get(College, college_id)
    if college is None or college.deleted_at is not None:
        raise ResourceNotFoundError("College not found")
    return college


async def _counts(db: AsyncSession, column: Any, *where: Any) -> dict[int, int]:
    rows = await db.execute(
        select(column, func.count()).where(column.is_not(None), *where).group_by(column)
    )
    return {r[0]: r[1] for r in rows.all()}


async def list_colleges(db: AsyncSession, scope: AccessScope) -> list[CollegeResponse]:
    stmt = select(College).where(College.deleted_at.is_(None))
    if not scope.is_super_admin:
        stmt = stmt.where(College.id.in_(scope.college_ids))
    colleges = list(
        (await db.execute(stmt.order_by(College.college_name))).scalars().all()
    )
    users = await _counts(db, User.college_id, User.deleted_at.is_(None))
    documents = await _counts(db, CollegeDocument.college_id)
    courses = await _counts(db, Course.college_id)
    facilities = await _counts(db, Facility.college_id)
    open_esc = await _counts(db, Escalation.college_id, Escalation.status != "resolved")
    names = {c.id: c.college_name for c in colleges}
    items = []
    for c in colleges:
        item = CollegeResponse.model_validate(c)
        # Names of units outside the person's reach are not revealed.
        item.parent_name = names.get(c.parent_id or 0)
        item.managed_by_name = names.get(c.managed_by_id or 0)
        item.user_count = users.get(c.id, 0)
        item.document_count = documents.get(c.id, 0)
        item.course_count = courses.get(c.id, 0)
        item.facility_count = facilities.get(c.id, 0)
        item.open_escalations = open_esc.get(c.id, 0)
        item.can_edit = scope.can_manage_college(c.id)
        item.can_move = scope.is_super_admin or (
            item.can_edit and c.id != scope.college_id
        )
        items.append(item)
    return items


async def _check_links(
    db: AsyncSession,
    scope: AccessScope,
    college_id: int | None,
    parent_id: int | None,
    managed_by_id: int | None,
) -> None:
    tree = await _tree(db)
    for linked in (parent_id, managed_by_id):
        if linked is not None and linked not in tree:
            raise BadRequestError("The selected unit does not exist")
        if linked is not None:
            scope.assert_can_access(linked)
    if college_id is None:
        return
    if college_id in (parent_id, managed_by_id):
        raise BadRequestError("A unit cannot be linked to itself")
    if parent_id is not None and parent_id in descendants(tree, college_id):
        raise BadRequestError("A unit cannot sit below one of its own sub-units")


async def _check_code(db: AsyncSession, code: str | None, own_id: int | None) -> None:
    if not code:
        return
    stmt = select(College.id).where(
        College.code == code, College.deleted_at.is_(None), College.id != (own_id or 0)
    )
    if (await db.execute(stmt)).first():
        raise ConflictError(f"Code {code} is already used by another unit")


async def apply_extraction(
    db: AsyncSession,
    scope: AccessScope,
    college_id: int,
    data: ApplyBrochureExtractionRequest,
) -> None:
    """Save the details a person reviewed after reading them from a document:
    profile fields, plus new programmes and facilities."""
    scope.assert_can_manage_college(college_id)
    college = await get_college(db, scope, college_id)
    changes: dict[str, Any] = {}
    if data.college_profile is not None:
        changes = apply_changes(
            college,
            data.college_profile.model_dump(exclude_unset=True, exclude_none=True),
        )
    for course in data.courses:
        db.add(Course(college_id=college_id, **course.model_dump()))
    for facility in data.facilities:
        db.add(Facility(college_id=college_id, **facility.model_dump()))
    changes["programmes_added"] = [0, len(data.courses)]
    changes["facilities_added"] = [0, len(data.facilities)]
    record(
        db,
        scope,
        "DETAILS_IMPORTED",
        "college",
        college.id,
        college.college_name,
        college.id,
        changes,
    )
    await db.commit()


async def create_college(
    db: AsyncSession, scope: AccessScope, data: CollegeCreate
) -> CollegeResponse:
    if not scope.is_super_admin:
        # A college admin grows their own tree; only super admins add a new one.
        if data.parent_id is None:
            raise NotAuthorizedError("Choose the unit this one sits under")
        scope.assert_can_manage_college(data.parent_id)
    await _check_links(db, scope, None, data.parent_id, data.managed_by_id)
    await _check_code(db, data.code, None)
    college = College(**data.model_dump())
    db.add(college)
    await db.flush()
    record(
        db,
        scope,
        "COLLEGE_CREATED",
        "college",
        college.id,
        college.college_name,
        college.id,
    )
    await db.commit()
    item = CollegeResponse.model_validate(college)
    item.can_edit = item.can_move = True
    return item


async def update_college(
    db: AsyncSession, scope: AccessScope, college_id: int, data: CollegeUpdate
) -> College:
    scope.assert_can_manage_college(college_id)
    college = await get_college(db, scope, college_id)
    updates = data.model_dump(exclude_unset=True)
    moved = {
        k
        for k in ("parent_id", "managed_by_id", "is_active")
        if k in updates and updates[k] != getattr(college, k)
    }
    if moved and not scope.is_super_admin:
        # Moving your own unit would change what you yourself can reach.
        if college_id == scope.college_id:
            raise NotAuthorizedError("Only a super admin can move your own unit")
        if "parent_id" in moved and updates["parent_id"] is None:
            raise NotAuthorizedError("Only a super admin can make a top-level unit")
    await _check_links(
        db,
        scope,
        college_id,
        updates.get("parent_id") if "parent_id" in moved else None,
        updates.get("managed_by_id") if "managed_by_id" in moved else None,
    )
    if "code" in updates:
        await _check_code(db, updates["code"], college_id)
    changes = apply_changes(college, updates)
    if changes:
        record(
            db,
            scope,
            "COLLEGE_UPDATED",
            "college",
            college.id,
            college.college_name,
            college.id,
            changes,
        )
    await db.commit()
    return college


async def delete_college(db: AsyncSession, scope: AccessScope, college_id: int) -> None:
    if not scope.is_super_admin:
        raise NotAuthorizedError("Only a super admin can remove a unit")
    college = await get_college(db, scope, college_id)
    if descendants(await _tree(db), college_id):
        raise BadRequestError("Move or remove the units below this one first")
    for model, label in ((CollegeDocument, "documents"), (User, "people")):
        stmt = select(func.count(model.id)).where(model.college_id == college_id)
        if model is User:
            stmt = stmt.where(User.deleted_at.is_(None))
        if (await db.execute(stmt)).scalar():
            raise BadRequestError(f"This unit still has {label}. Remove them first.")
    await db.execute(
        update(College)
        .where(College.managed_by_id == college_id)
        .values(managed_by_id=None)
    )
    college.deleted_at = datetime.now(timezone.utc)
    record(
        db,
        scope,
        "COLLEGE_REMOVED",
        "college",
        college.id,
        college.college_name,
        college.id,
    )
    await db.commit()
