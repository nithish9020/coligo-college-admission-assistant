"""Who may see and change what. Ported from InvoAI (scope.py and tenancy.py).

Three layers, all applied on the server:

1. Role: what kind of account it is (super admin, college admin, ...).
2. Module access: NONE, VIEW or EDIT for each part of the portal.
3. Row-level scope: the colleges a person can reach are their own, everything
   below it in the hierarchy, and the ones it manages.

Once ``bind_scope`` has run on a session, every ORM SELECT, UPDATE and DELETE on
a :class:`CollegeScoped` model is limited to those colleges, and a flush that
would write a row outside them is refused. A forgotten check in a service then
returns nothing instead of leaking another college's data.

Sessions without a bound scope (the student chat, WhatsApp webhook, sign-in and
background ingestion) are system contexts and run unfiltered by design.
"""

from dataclasses import dataclass, field
from enum import StrEnum
from functools import cache
from typing import Any

from sqlalchemy import event, or_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import ORMExecuteState, Session, with_loader_criteria

from api.core.exceptions import NotAuthorizedError

SCOPE_KEY = "coligo.access_scope"
MSG_OUT_OF_SCOPE = "You do not have access to this college"
MSG_READ_ONLY = "Read-only access: changes are not allowed"


class UserRole(StrEnum):
    SUPER_ADMIN = "SUPER_ADMIN"
    ADMIN = "ADMIN"  # runs one college (and whatever sits below it)
    MANAGER = "MANAGER"  # department head
    STAFF = "STAFF"
    AUDITOR = "AUDITOR"  # reads everything in its colleges; may expire


class UserStatus(StrEnum):
    ACTIVE = "ACTIVE"
    INACTIVE = "INACTIVE"


class Module(StrEnum):
    DASHBOARD = "DASHBOARD"
    DOCUMENTS = "DOCUMENTS"
    ASSISTANT = "ASSISTANT"
    ESCALATIONS = "ESCALATIONS"
    CONVERSATIONS = "CONVERSATIONS"
    MONITORING = "MONITORING"
    COLLEGES = "COLLEGES"
    USERS = "USERS"


class AccessLevel(StrEnum):
    NONE = "NONE"
    VIEW = "VIEW"
    EDIT = "EDIT"


LEVEL_RANK = {AccessLevel.NONE: 0, AccessLevel.VIEW: 1, AccessLevel.EDIT: 2}


class CollegeScoped:
    """Mixin for models whose rows belong to a college (``college_id``).

    A row with no college is visible to super admins only, unless the model
    overrides ``scope_criteria``.
    """

    @classmethod
    def scope_criteria(cls, college_ids: list[int]) -> Any:
        return cls.college_id.in_(college_ids)  # type: ignore[attr-defined]


@dataclass(frozen=True)
class AccessScope:
    user_id: int
    role: UserRole
    user_name: str
    college_id: int | None
    college_ids: frozenset[int] = field(default_factory=frozenset)
    module_access: dict[Module, AccessLevel] = field(default_factory=dict)
    ip_address: str | None = None

    @property
    def is_super_admin(self) -> bool:
        return self.role == UserRole.SUPER_ADMIN

    @property
    def is_read_only(self) -> bool:
        return self.role == UserRole.AUDITOR

    def can_access(self, college_id: int | None) -> bool:
        return self.is_super_admin or (
            college_id is not None and college_id in self.college_ids
        )

    def assert_can_access(self, college_id: int | None) -> None:
        if not self.can_access(college_id):
            raise NotAuthorizedError(MSG_OUT_OF_SCOPE)

    def can_manage_college(self, college_id: int | None) -> bool:
        return self.is_super_admin or (
            self.role == UserRole.ADMIN and self.can_access(college_id)
        )

    def assert_can_manage_college(self, college_id: int | None) -> None:
        if not self.can_manage_college(college_id):
            raise NotAuthorizedError("Only a college admin can change this college")

    def level(self, module: Module) -> AccessLevel:
        if self.is_super_admin:
            return AccessLevel.EDIT
        if self.is_read_only:
            return AccessLevel.VIEW
        return self.module_access.get(module, AccessLevel.NONE)

    def assert_module(self, module: Module, needed: AccessLevel) -> None:
        if LEVEL_RANK[self.level(module)] < LEVEL_RANK[needed]:
            if self.is_read_only:
                raise NotAuthorizedError(MSG_READ_ONLY)
            raise NotAuthorizedError(
                f"You do not have {needed.value.lower()} access to "
                f"{module.value.lower()}"
            )

    def filter_ids(self, college_id: int | None) -> list[int] | None:
        """College ids a list should cover; None means every college."""
        if college_id is not None:
            self.assert_can_access(college_id)
            return [college_id]
        return None if self.is_super_admin else sorted(self.college_ids)


def bind_scope(session: AsyncSession | Session, scope: AccessScope) -> None:
    """Enforce ``scope`` on everything this session reads or writes from now on."""
    target = session.sync_session if isinstance(session, AsyncSession) else session
    target.info[SCOPE_KEY] = scope


def bound_scope(session: Session) -> AccessScope | None:
    value = session.info.get(SCOPE_KEY)
    return value if isinstance(value, AccessScope) else None


@cache
def _scoped_models() -> tuple[type[CollegeScoped], ...]:
    from api.core.database import Base

    return tuple(
        m.class_ for m in Base.registry.mappers if issubclass(m.class_, CollegeScoped)
    )


@event.listens_for(Session, "do_orm_execute")
def _scope_statement(state: ORMExecuteState) -> None:
    scope = bound_scope(state.session)
    if scope is None or scope.is_super_admin:
        return
    if state.is_select and (state.is_column_load or state.is_relationship_load):
        return
    if state.is_select or state.is_update or state.is_delete:
        ids = sorted(scope.college_ids)
        state.statement = state.statement.options(
            *(
                with_loader_criteria(
                    model, model.scope_criteria(ids), include_aliases=True
                )
                for model in _scoped_models()
            )
        )


@event.listens_for(Session, "before_flush")
def _guard_writes(session: Session, _context: object, _instances: object) -> None:
    scope = bound_scope(session)
    if scope is None or scope.is_super_admin:
        return
    for obj in (*session.new, *session.dirty, *session.deleted):
        if not isinstance(obj, CollegeScoped):
            continue
        if scope.is_read_only:
            raise NotAuthorizedError(MSG_READ_ONLY)
        if not scope.can_access(getattr(obj, "college_id", None)):
            raise NotAuthorizedError(MSG_OUT_OF_SCOPE)


def own_or_public(model: Any, college_ids: list[int]) -> Any:
    """Search passages: your colleges' documents plus the public ones."""
    return or_(model.college_id.in_(college_ids), model.visibility == "PUBLIC")
