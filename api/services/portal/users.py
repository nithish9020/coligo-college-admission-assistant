"""Accounts: who can create, change and remove whom."""

from datetime import datetime, timezone

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from api.core.access import (
    LEVEL_RANK,
    AccessLevel,
    AccessScope,
    Module,
    UserRole,
    UserStatus,
)
from api.core.database import system_session
from api.core.exceptions import (
    BadRequestError,
    ConflictError,
    NotAuthorizedError,
    ResourceNotFoundError,
)
from api.core.security import hash_password
from api.models import College, User, UserModuleAccess
from api.schemas.portal import (
    ModuleAccessItem,
    Page,
    UserCreate,
    UserResponse,
    UserUpdate,
)
from api.services.portal.audit import apply_changes, record
from api.services.portal.auth import check_password_rules, revoke_sessions


def may_manage(
    scope: AccessScope, role: UserRole, college_id: int | None, user_id: int | None
) -> bool:
    """Whether the signed-in person may manage an account with this role and
    college. Nobody manages themselves here, and nobody manages a peer."""
    if user_id is not None and user_id == scope.user_id:
        return False
    if scope.is_super_admin:
        return True
    if LEVEL_RANK[scope.level(Module.USERS)] < LEVEL_RANK[AccessLevel.EDIT]:
        return False
    if not scope.can_access(college_id):
        return False
    if scope.role == UserRole.ADMIN:
        if role == UserRole.ADMIN:  # only in the units below their own
            return college_id != scope.college_id
        return role != UserRole.SUPER_ADMIN
    if scope.role == UserRole.MANAGER:
        return role == UserRole.STAFF and college_id == scope.college_id
    return False


def _assert_may_manage(
    scope: AccessScope, role: UserRole, college_id: int | None, user_id: int | None
) -> None:
    if not may_manage(scope, role, college_id, user_id):
        raise NotAuthorizedError("You cannot manage this account")


def _assert_grants(
    scope: AccessScope, items: list[ModuleAccessItem], before: dict[Module, AccessLevel]
) -> None:
    """Nobody can hand out more access than they have themselves."""
    for item in items:
        raised = (
            LEVEL_RANK[item.access]
            > LEVEL_RANK[before.get(item.module, AccessLevel.NONE)]
        )
        if raised and LEVEL_RANK[item.access] > LEVEL_RANK[scope.level(item.module)]:
            raise NotAuthorizedError(
                f"You cannot give {item.access.value.lower()} access to "
                f"{item.module.value.lower()}: you do not have it yourself"
            )


async def _check_unique(
    db: AsyncSession,
    college_id: int | None,
    email: str | None,
    employee_id: str | None,
    own_id: int = 0,
) -> None:
    # Emails are unique across all colleges, including ones out of reach, so
    # this looks at every account.
    checks = []
    if email:
        checks.append((func.lower(User.email) == email.lower(), "Email"))
    if employee_id:
        same = (
            User.college_id.is_(None)
            if college_id is None
            else User.college_id == college_id
        )
        checks.append((same & (User.employee_id == employee_id), "Employee ID"))
    async with system_session(db) as system_db:
        for condition, label in checks:
            stmt = select(User.id).where(
                condition, User.deleted_at.is_(None), User.id != own_id
            )
            if (await system_db.execute(stmt)).first():
                raise ConflictError(f"{label} already registered. Try a different one.")


async def _check_manager(
    db: AsyncSession, manager_id: int | None, user_id: int | None
) -> None:
    if manager_id is None:
        return
    if manager_id == user_id:
        raise BadRequestError("A person cannot be their own line manager")
    manager = await db.get(User, manager_id)
    if manager is None or manager.deleted_at is not None:
        raise BadRequestError("The line manager must be someone in your colleges")
    seen = {user_id}
    current: User | None = manager
    while current is not None and current.manager_id is not None:
        if current.manager_id in seen:
            raise BadRequestError("This would make a loop of line managers")
        seen.add(current.id)
        current = await db.get(User, current.manager_id)


async def _get(db: AsyncSession, scope: AccessScope, user_id: int) -> User:
    user = await db.get(User, user_id)
    if (
        user is None
        or user.deleted_at is not None
        or not scope.can_access(user.college_id)
    ):
        raise ResourceNotFoundError("User not found")
    return user


async def _to_response(
    db: AsyncSession, scope: AccessScope, users: list[User]
) -> list[UserResponse]:
    ids = {u.college_id for u in users if u.college_id}
    rows = await db.execute(
        select(College.id, College.college_name).where(College.id.in_(ids))
    )
    names = {r[0]: r[1] for r in rows.all()}
    items = []
    for user in users:
        item = UserResponse.model_validate(user)
        item.college_name = names.get(user.college_id or 0)
        item.can_manage = may_manage(scope, user.role, user.college_id, user.id)
        items.append(item)
    return items


async def list_users(
    db: AsyncSession,
    scope: AccessScope,
    page: int,
    size: int,
    search: str | None,
    college_id: int | None,
    role: UserRole | None,
    status: UserStatus | None,
) -> Page[UserResponse]:
    stmt = select(User).where(User.deleted_at.is_(None))
    ids = scope.filter_ids(college_id)
    if ids is not None:
        stmt = stmt.where(User.college_id.in_(ids))
    if role:
        stmt = stmt.where(User.role == role)
    if status:
        stmt = stmt.where(User.status == status)
    if search and search.strip():
        term = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                User.name.ilike(term),
                User.email.ilike(term),
                User.employee_id.ilike(term),
            )
        )
    total = (
        await db.execute(select(func.count()).select_from(stmt.subquery()))
    ).scalar() or 0
    stmt = stmt.order_by(User.created_at.desc(), User.id.desc())
    users = list(
        (await db.execute(stmt.offset((page - 1) * size).limit(size))).scalars().all()
    )
    return Page(items=await _to_response(db, scope, users), total=total)


async def create_user(
    db: AsyncSession, scope: AccessScope, data: UserCreate
) -> UserResponse:
    college_id = data.college_id
    if data.role == UserRole.SUPER_ADMIN:
        college_id = None
    elif college_id is None:
        college_id = scope.college_id
        if college_id is None:
            raise BadRequestError("Choose a college for this person")
    _assert_may_manage(scope, data.role, college_id, None)
    granted = {i.module: i.access for i in data.module_access}
    if data.role in (UserRole.SUPER_ADMIN, UserRole.ADMIN):
        # Admins start with everything the person creating them has.
        for m in Module:
            granted.setdefault(m, scope.level(m))
    _assert_grants(
        scope, [ModuleAccessItem(module=m, access=a) for m, a in granted.items()], {}
    )
    check_password_rules(data.password)
    if college_id is not None:
        college = await db.get(College, college_id)
        if college is None or college.deleted_at is not None:
            raise BadRequestError("The selected college does not exist")
    await _check_unique(db, college_id, data.email, data.employee_id)
    await _check_manager(db, data.manager_id, None)

    user = User(
        college_id=college_id,
        employee_id=data.employee_id.strip(),
        name=data.name.strip(),
        email=data.email.lower(),
        phone_number=data.phone_number,
        password_hash=hash_password(data.password),
        role=data.role,
        manager_id=data.manager_id,
        access_expires_at=data.access_expires_at,
        must_change_password=True,
        module_access=[
            UserModuleAccess(module=m, access=granted.get(m, AccessLevel.NONE))
            for m in Module
        ],
    )
    db.add(user)
    await db.flush()
    record(
        db,
        scope,
        "USER_CREATED",
        "user",
        user.id,
        user.name,
        college_id,
        {"role": [None, user.role.value]},
    )
    await db.commit()
    return (await _to_response(db, scope, [user]))[0]


def _set_module_access(
    scope: AccessScope, user: User, items: list[ModuleAccessItem] | None
) -> dict[str, list[str]]:
    current = {m.module: m for m in user.module_access}
    _assert_grants(scope, items or [], {k: v.access for k, v in current.items()})
    changes = {}
    for item in items or []:
        row = current.get(item.module)
        before = row.access if row else AccessLevel.NONE
        if row is None:
            user.module_access.append(
                UserModuleAccess(module=item.module, access=item.access)
            )
        else:
            row.access = item.access
        if before != item.access:
            changes[f"access.{item.module.value}"] = [before.value, item.access.value]
    return changes


async def update_user(
    db: AsyncSession, scope: AccessScope, user_id: int, data: UserUpdate
) -> UserResponse:
    user = await _get(db, scope, user_id)
    _assert_may_manage(scope, user.role, user.college_id, user.id)
    updates = data.model_dump(exclude_unset=True, exclude={"module_access"})
    required = ("name", "email", "employee_id", "role", "status")
    updates = {k: v for k, v in updates.items() if v is not None or k not in required}
    role = updates.get("role", user.role)
    if role != user.role:
        if UserRole.SUPER_ADMIN in (role, user.role):
            raise BadRequestError("A super admin's role cannot be changed here")
        _assert_may_manage(scope, role, user.college_id, user.id)
    if "email" in updates:
        updates["email"] = updates["email"].lower()
    await _check_unique(
        db, user.college_id, updates.get("email"), updates.get("employee_id"), user.id
    )
    await _check_manager(db, updates.get("manager_id"), user.id)

    changes = apply_changes(user, updates)
    changes |= _set_module_access(scope, user, data.module_access)
    if "status" in changes and user.status == UserStatus.INACTIVE:
        await revoke_sessions(db, user.id)
    if changes:
        record(
            db,
            scope,
            "USER_UPDATED",
            "user",
            user.id,
            user.name,
            user.college_id,
            changes,
        )
    await db.commit()
    return (await _to_response(db, scope, [user]))[0]


async def reset_password(
    db: AsyncSession, scope: AccessScope, user_id: int, password: str
) -> None:
    user = await _get(db, scope, user_id)
    _assert_may_manage(scope, user.role, user.college_id, user.id)
    check_password_rules(password)
    user.password_hash = hash_password(password)
    user.must_change_password = True
    user.failed_login_attempts = 0
    user.locked_until = None
    await revoke_sessions(db, user.id)
    record(db, scope, "PASSWORD_RESET", "user", user.id, user.name, user.college_id)
    await db.commit()


async def delete_user(db: AsyncSession, scope: AccessScope, user_id: int) -> None:
    user = await _get(db, scope, user_id)
    _assert_may_manage(scope, user.role, user.college_id, user.id)
    user.deleted_at = datetime.now(timezone.utc)
    user.status = UserStatus.INACTIVE
    await revoke_sessions(db, user.id)
    record(db, scope, "USER_REMOVED", "user", user.id, user.name, user.college_id)
    await db.commit()
