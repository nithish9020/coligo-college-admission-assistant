from datetime import datetime, timezone
from typing import Any, List

from pgvector.sqlalchemy import Vector
from sqlalchemy import DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from api.core.access import CollegeScoped, own_or_public
from api.core.database import Base


class Document(CollegeScoped, Base):
    """A searchable source. Official TNEA documents have no college and are
    public; college uploads carry their college and visibility."""

    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    document_ref: Mapped[str] = mapped_column(
        String(1024), unique=True, nullable=False, index=True
    )
    college_id: Mapped[int | None] = mapped_column(
        ForeignKey("colleges.id"), nullable=True, index=True
    )
    visibility: Mapped[str] = mapped_column(
        String(20), default="PUBLIC", server_default="PUBLIC", nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    chunks: Mapped[List["DocumentChunk"]] = relationship(
        "DocumentChunk",
        back_populates="document",
        cascade="all, delete-orphan",
    )

    @classmethod
    def scope_criteria(cls, college_ids: list[int]) -> Any:
        return own_or_public(cls, college_ids)


class DocumentChunk(Base):
    __tablename__ = "document_chunks"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"),
        nullable=False,
    )
    chunk_index: Mapped[int] = mapped_column(nullable=False)
    text_content: Mapped[str] = mapped_column(Text, nullable=False)
    embedding: Mapped[List[float]] = mapped_column(
        Vector(768),  # Gemini gemini-embedding-001 output dimension (768)
        nullable=False,
    )
    sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    document: Mapped["Document"] = relationship("Document", back_populates="chunks")
