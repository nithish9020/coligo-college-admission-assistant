"""Accounts, per-module access, sessions and the audit trail."""

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from api.core.access import (
    AccessLevel,
    CollegeScoped,
    Module,
    UserRole,
    UserStatus,
)
from api.core.database import Base


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


NOT_DELETED = text("deleted_at IS NULL")


class User(CollegeScoped, Base):
    __tablename__ = "portal_users"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    college_id: Mapped[int | None] = mapped_column(ForeignKey("colleges.id"))
    employee_id: Mapped[str] = mapped_column(String(40), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    phone_number: Mapped[str | None] = mapped_column(String(30))
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[UserRole] = mapped_column(
        Enum(UserRole, native_enum=False, length=20), nullable=False
    )
    status: Mapped[UserStatus] = mapped_column(
        Enum(UserStatus, native_enum=False, length=20),
        default=UserStatus.ACTIVE,
        nullable=False,
    )
    # Line manager: where "escalate" sends a question next.
    manager_id: Mapped[int | None] = mapped_column(
        ForeignKey("portal_users.id", ondelete="SET NULL")
    )
    must_change_password: Mapped[bool] = mapped_column(
        Boolean, default=True, nullable=False
    )
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Time-boxed access (an external auditor's visit); None = no end.
    access_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failed_login_attempts: Mapped[int] = mapped_column(
        Integer, default=0, nullable=False
    )
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, onupdate=now_utc, nullable=False
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    module_access: Mapped[list["UserModuleAccess"]] = relationship(
        lazy="selectin", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index(
            "uq_portal_users_email",
            text("lower(email)"),
            unique=True,
            postgresql_where=NOT_DELETED,
        ),
        Index(
            "uq_portal_users_employee",
            "college_id",
            "employee_id",
            unique=True,
            postgresql_where=NOT_DELETED,
        ),
        CheckConstraint(
            "(role = 'SUPER_ADMIN') = (college_id IS NULL)",
            name="chk_super_admin_no_college",
        ),
    )

    def access_expired(self, now: datetime) -> bool:
        return self.access_expires_at is not None and self.access_expires_at <= now


class UserModuleAccess(Base):
    __tablename__ = "portal_user_module_access"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("portal_users.id", ondelete="CASCADE"), nullable=False
    )
    module: Mapped[Module] = mapped_column(
        Enum(Module, native_enum=False, length=30), nullable=False
    )
    access: Mapped[AccessLevel] = mapped_column(
        Enum(AccessLevel, native_enum=False, length=10),
        default=AccessLevel.NONE,
        nullable=False,
    )

    __table_args__ = (UniqueConstraint("user_id", "module"),)


class RefreshToken(Base):
    __tablename__ = "portal_refresh_tokens"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("portal_users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AuditEvent(Base):
    """Who did what, to which record, in which college. Never updated."""

    __tablename__ = "portal_audit_events"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    # Not CollegeScoped: an auditor signing in must still be recorded.
    college_id: Mapped[int | None] = mapped_column(
        ForeignKey("colleges.id", ondelete="SET NULL"), index=True
    )
    actor_id: Mapped[int | None] = mapped_column(Integer)
    actor_name: Mapped[str] = mapped_column(String(120), nullable=False)
    actor_role: Mapped[str | None] = mapped_column(String(20))
    action: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    target_type: Mapped[str] = mapped_column(String(30), nullable=False)
    target_id: Mapped[int | None] = mapped_column(Integer)
    target_name: Mapped[str | None] = mapped_column(Text)
    changes: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    ip_address: Mapped[str | None] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, nullable=False, index=True
    )
