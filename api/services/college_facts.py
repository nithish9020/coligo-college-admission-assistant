"""Lines with figures from the documents that a college made public."""

import re
from typing import Any

from sqlalchemy import ColumnElement, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from api.models.college import College
from api.models.college_document import CollegeDocument, DocumentCategory, Visibility
from api.models.document import Document, DocumentChunk

TOPICS = {
    DocumentCategory.FEES: "Fees",
    DocumentCategory.HOSTEL: "Hostel",
    DocumentCategory.PLACEMENTS: "Placements",
    DocumentCategory.SCHOLARSHIPS: "Scholarships",
    DocumentCategory.ACCREDITATION: "Accreditation",
}
LINES = 3  # for each topic
LONGEST = 240


async def portal_college(
    db: AsyncSession, name: str, code: str | None = None
) -> College | None:
    """The college in the staff portal: by TNEA code, short name or full name."""
    words = name.strip()
    same: list[ColumnElement[bool]] = [
        College.short_name.ilike(words),
        College.college_name.ilike(words),
    ]
    if code or words.isdigit():
        same = [College.code == (code or words)]
    elif len(words) > 5:
        same.append(College.college_name.ilike(f"%{words}%"))
    return (
        await db.scalars(
            select(College)
            .where(
                or_(*same),
                College.entity_type == "COLLEGE",
                College.deleted_at.is_(None),
                College.is_active,
            )
            .order_by(College.id)
            .limit(1)
        )
    ).first()


def figure_lines(text: str) -> list[str]:
    """The sentences that state a figure, without the passage's own heading."""
    body = re.sub(r"^\[[^\]]*\]\s*", "", text)
    sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z])|\n+", body)
    return [
        s.strip()
        for s in sentences
        if re.search(r"\d", s) and 12 < len(s.strip()) <= LONGEST
    ]


async def college_facts(db: AsyncSession, college: College) -> list[dict[str, Any]]:
    rows = await db.execute(
        select(
            CollegeDocument.category, CollegeDocument.title, DocumentChunk.text_content
        )
        .join(Document, Document.id == CollegeDocument.rag_document_id)
        .join(DocumentChunk, DocumentChunk.document_id == Document.id)
        .where(
            CollegeDocument.college_id == college.id,
            CollegeDocument.category.in_(TOPICS),
            CollegeDocument.visibility == Visibility.PUBLIC,
            Document.visibility == Visibility.PUBLIC.value,
        )
        .order_by(CollegeDocument.updated_at.desc(), DocumentChunk.chunk_index)
    )
    found: dict[str, list[dict[str, Any]]] = {}
    for category, title, text in rows.all():
        topic = TOPICS[category]
        lines = found.setdefault(topic, [])
        for line in figure_lines(text):
            if len(lines) < LINES and all(line != f["text"] for f in lines):
                lines.append({"topic": topic, "text": line, "source": title})
    return [fact for topic in TOPICS.values() for fact in found.get(topic, [])]
