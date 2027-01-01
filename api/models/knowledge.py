"""Questions the assistant could not answer, and messages to staff."""

from datetime import datetime
from enum import StrEnum

from sqlalchemy import DateTime, Enum, ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from api.core.access import CollegeScoped, Module
from api.core.database import Base
from api.models.access import now_utc


class GapStatus(StrEnum):
    OPEN = "OPEN"
    ANSWERED = "ANSWERED"  # a document was added for it
    DISMISSED = "DISMISSED"


class KnowledgeGap(CollegeScoped, Base):
    """One question without an answer; asked again, it is counted, not copied."""

    __tablename__ = "knowledge_gaps"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    # None = the student named no college; only super admins see it.
    college_id: Mapped[int | None] = mapped_column(
        ForeignKey("colleges.id", ondelete="CASCADE"), index=True
    )
    question: Mapped[str] = mapped_column(Text, nullable=False)
    # The question's words, sorted: finds the same question in another order.
    match_key: Mapped[str] = mapped_column(String(300), nullable=False)
    times: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    status: Mapped[GapStatus] = mapped_column(
        Enum(GapStatus, native_enum=False, length=20),
        default=GapStatus.OPEN,
        nullable=False,
    )
    first_seen: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, nullable=False
    )
    last_seen: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, nullable=False
    )
    closed_by_name: Mapped[str | None] = mapped_column(String(120))
    document_id: Mapped[int | None] = mapped_column(
        ForeignKey("college_documents.id", ondelete="SET NULL")
    )

    __table_args__ = (
        Index(
            "uq_knowledge_gaps_question",
            text("coalesce(college_id, 0)"),
            "match_key",
            unique=True,
        ),
    )


class Notification(CollegeScoped, Base):
    """Shown under the bell. College and module are kept so that a person who
    loses access also stops seeing the message."""

    __tablename__ = "portal_notifications"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("portal_users.id", ondelete="CASCADE"), nullable=False
    )
    college_id: Mapped[int | None] = mapped_column(
        ForeignKey("colleges.id", ondelete="CASCADE")
    )
    module: Mapped[Module] = mapped_column(
        Enum(Module, native_enum=False, length=30), nullable=False
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str] = mapped_column(String(300), nullable=False)
    # The question or document to open.
    target_id: Mapped[int | None] = mapped_column(Integer)
    # The same event is never announced twice to one person.
    event_key: Mapped[str] = mapped_column(String(100), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, nullable=False
    )
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        Index("uq_portal_notifications_event", "user_id", "event_key", unique=True),
        Index("ix_portal_notifications_recent", "user_id", "created_at"),
    )
