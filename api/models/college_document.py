"""Documents that colleges upload: details, and the original file."""

from datetime import date, datetime
from enum import StrEnum

from sqlalchemy import (
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column

from api.core.access import CollegeScoped
from api.core.database import Base
from api.models.access import now_utc


class DocumentCategory(StrEnum):
    ADMISSIONS = "ADMISSIONS"
    FEES = "FEES"
    COURSES = "COURSES"
    PLACEMENTS = "PLACEMENTS"
    HOSTEL = "HOSTEL"
    SCHOLARSHIPS = "SCHOLARSHIPS"
    ACCREDITATION = "ACCREDITATION"
    CIRCULARS = "CIRCULARS"
    POLICIES = "POLICIES"
    OTHER = "OTHER"


class Visibility(StrEnum):
    PUBLIC = "PUBLIC"  # the student assistant may quote it
    INTERNAL = "INTERNAL"  # only staff of the college can search it


class IngestStatus(StrEnum):
    PROCESSING = "PROCESSING"
    READY = "READY"
    FAILED = "FAILED"


class CollegeDocument(CollegeScoped, Base):
    __tablename__ = "college_documents"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    college_id: Mapped[int] = mapped_column(
        ForeignKey("colleges.id"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    category: Mapped[DocumentCategory] = mapped_column(
        Enum(DocumentCategory, native_enum=False, length=30), nullable=False
    )
    visibility: Mapped[Visibility] = mapped_column(
        Enum(Visibility, native_enum=False, length=20), nullable=False
    )
    academic_year: Mapped[str | None] = mapped_column(String(20))
    valid_until: Mapped[date | None] = mapped_column(Date)

    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(120), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    status: Mapped[IngestStatus] = mapped_column(
        Enum(IngestStatus, native_enum=False, length=20),
        default=IngestStatus.PROCESSING,
        nullable=False,
        index=True,
    )
    error: Mapped[str | None] = mapped_column(Text)
    chunk_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # How often its passages were used to answer a student.
    times_used: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0", nullable=False
    )
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The searchable copy (passages and vectors) in the knowledge base.
    rag_document_id: Mapped[int | None] = mapped_column(
        ForeignKey("documents.id", ondelete="SET NULL")
    )

    uploaded_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("portal_users.id", ondelete="SET NULL")
    )
    uploaded_by_name: Mapped[str | None] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, onupdate=now_utc, nullable=False
    )


class CollegeDocumentFile(Base):
    """The original bytes, kept apart so lists never load them.

    Stored in Postgres because the hosting plan's disk is wiped on every deploy.
    """

    __tablename__ = "college_document_files"

    document_id: Mapped[int] = mapped_column(
        ForeignKey("college_documents.id", ondelete="CASCADE"), primary_key=True
    )
    content: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
