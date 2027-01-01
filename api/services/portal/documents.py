"""College documents: upload, name, and feed straight into the search index."""

import asyncio
import hashlib
import io
import zipfile
from datetime import date, datetime, timezone
from pathlib import PurePath
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from api.core.access import AccessScope, Module
from api.core.config import settings
from api.core.exceptions import (
    BadRequestError,
    ConflictError,
    CorruptedDocumentError,
    DocumentProcessingError,
    EmptyDocumentTextError,
    InvalidFileError,
    ResourceNotFoundError,
)
from api.core.logging import get_logger
from api.models import (
    College,
    CollegeDocument,
    CollegeDocumentFile,
    Document,
    DocumentChunk,
)
from api.models.college_document import DocumentCategory, IngestStatus, Visibility
from api.schemas.portal import DocumentPage, DocumentResponse, DocumentUpdate
from api.services.chunker import (
    chunk_records,
    chunk_text,
    resolve_chunk_mode,
    stored_document_ref,
)
from api.services.document_service import store_document
from api.services.pdf_extractor import extract_text_from_pdf_bytes
from api.services.portal.audit import apply_changes, record
from api.services.portal.notifications import notify

logger = get_logger(__name__)

# Served back with these types, never the one the browser claimed.
TYPES = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".txt": "text/plain; charset=utf-8",
    ".md": "text/plain; charset=utf-8",
    ".csv": "text/plain; charset=utf-8",
}
MAX_UNZIPPED = 100 * 1024 * 1024
CATEGORY_LABELS = {c: c.value.replace("_", " ").capitalize() for c in DocumentCategory}


def _docx_text(content: bytes) -> str:
    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        if sum(i.file_size for i in archive.infolist()) > MAX_UNZIPPED:
            raise CorruptedDocumentError("This Word file is too large once opened")
    lines: list[str] = []
    for block in docx.Document(io.BytesIO(content)).iter_inner_content():
        if isinstance(block, Paragraph):
            lines.append(block.text)
        elif isinstance(block, Table):
            for row in block.rows:
                lines.append(" | ".join(c.text.strip() for c in row.cells))
    return "\n".join(lines)


def extract_text(filename: str, content: bytes) -> str:
    """Readable text of an uploaded file; raises DocumentProcessingError."""
    ext = PurePath(filename).suffix.lower()
    try:
        if ext == ".pdf":
            text = extract_text_from_pdf_bytes(content)
        elif ext == ".docx":
            text = _docx_text(content)
        else:
            text = content.decode("utf-8-sig", errors="replace")
    except EmptyDocumentTextError:
        text = ""
    except DocumentProcessingError:
        raise
    except Exception as e:
        raise CorruptedDocumentError("This file could not be opened") from e
    text = text.replace("\x00", "").strip()
    if not text:
        raise EmptyDocumentTextError(
            "No readable text was found. A scanned document needs text recognition "
            "(OCR) before it can be searched."
        )
    return text


def check_file(filename: str, content: bytes) -> tuple[str, str]:
    """Validate an upload; return (clean filename, content type)."""
    name = PurePath(filename.replace("\\", "/")).name[-255:] or "document"
    ext = PurePath(name).suffix.lower()
    if ext not in TYPES:
        raise InvalidFileError("Upload a PDF, Word (.docx), TXT, MD or CSV file")
    if not content:
        raise InvalidFileError("This file is empty")
    if len(content) > settings.MAX_DOCUMENT_SIZE_MB * 1024 * 1024:
        raise InvalidFileError(
            f"The file must be smaller than {settings.MAX_DOCUMENT_SIZE_MB} MB"
        )
    if ext == ".pdf" and b"%PDF" not in content[:1024]:
        raise InvalidFileError("This file is not a real PDF")
    if ext == ".docx" and not content.startswith(b"PK"):
        raise InvalidFileError("This file is not a real Word document")
    return name, TYPES[ext]


# ── Reading ──────────────────────────────────────────────────────────────────


async def college_names(db: AsyncSession, ids: set[int]) -> dict[int, str]:
    rows = await db.execute(
        select(College.id, College.college_name).where(College.id.in_(ids))
    )
    return {r[0]: r[1] for r in rows.all()}


async def to_responses(
    db: AsyncSession, documents: list[CollegeDocument]
) -> list[DocumentResponse]:
    names = await college_names(db, {d.college_id for d in documents})
    items = []
    for document in documents:
        item = DocumentResponse.model_validate(document)
        item.college_name = names.get(document.college_id)
        items.append(item)
    return items


async def list_documents(
    db: AsyncSession,
    scope: AccessScope,
    page: int,
    size: int,
    college_id: int | None,
    search: str | None,
    category: DocumentCategory | None,
    status: IngestStatus | None,
    visibility: Visibility | None,
) -> DocumentPage:
    where: list[Any] = []
    ids = scope.filter_ids(college_id)
    if ids is not None:
        where.append(CollegeDocument.college_id.in_(ids))
    if category:
        where.append(CollegeDocument.category == category)
    if visibility:
        where.append(CollegeDocument.visibility == visibility)
    if search and search.strip():
        term = f"%{search.strip()}%"
        where.append(
            or_(
                CollegeDocument.title.ilike(term),
                CollegeDocument.filename.ilike(term),
                CollegeDocument.description.ilike(term),
            )
        )
    counts = await db.execute(
        select(CollegeDocument.status, func.count())
        .where(*where)
        .group_by(CollegeDocument.status)
    )
    status_counts = {s.value: n for s, n in counts.all()}
    total = sum(status_counts.values())
    if status:
        where.append(CollegeDocument.status == status)
        total = status_counts.get(status.value, 0)
    stmt = (
        select(CollegeDocument)
        .where(*where)
        .order_by(CollegeDocument.created_at.desc(), CollegeDocument.id.desc())
        .offset((page - 1) * size)
        .limit(size)
    )
    documents = list((await db.execute(stmt)).scalars().all())
    return DocumentPage(
        items=await to_responses(db, documents),
        total=total,
        status_counts=status_counts,
    )


async def get_document(
    db: AsyncSession, scope: AccessScope, document_id: int
) -> CollegeDocument:
    document = await db.get(CollegeDocument, document_id)
    if document is None or not scope.can_access(document.college_id):
        raise ResourceNotFoundError("Document not found")
    return document


async def file_content(db: AsyncSession, document_id: int) -> bytes:
    content = (
        await db.execute(
            select(CollegeDocumentFile.content).where(
                CollegeDocumentFile.document_id == document_id
            )
        )
    ).scalar()
    if content is None:
        raise ResourceNotFoundError("The original file is missing")
    return content


async def passages(
    db: AsyncSession, document: CollegeDocument, limit: int = 30
) -> list[DocumentChunk]:
    if document.rag_document_id is None:
        return []
    stmt = (
        select(DocumentChunk)
        .where(DocumentChunk.document_id == document.rag_document_id)
        .order_by(DocumentChunk.chunk_index)
        .limit(limit)
    )
    return list((await db.execute(stmt)).scalars().all())


# ── Writing ──────────────────────────────────────────────────────────────────


async def _assert_new(
    db: AsyncSession, college_id: int, sha256: str, own_id: int = 0
) -> None:
    stmt = select(CollegeDocument.title).where(
        CollegeDocument.college_id == college_id,
        CollegeDocument.sha256 == sha256,
        CollegeDocument.id != own_id,
    )
    title = (await db.execute(stmt)).scalar()
    if title:
        raise ConflictError(f"This exact file is already uploaded as “{title}”")


async def create_document(
    db: AsyncSession,
    scope: AccessScope,
    college_id: int,
    title: str,
    category: DocumentCategory,
    visibility: Visibility,
    filename: str,
    content: bytes,
    description: str | None = None,
    academic_year: str | None = None,
    valid_until: date | None = None,
) -> CollegeDocument:
    scope.assert_can_access(college_id)
    college = await db.get(College, college_id)
    if college is None or college.deleted_at is not None:
        raise ResourceNotFoundError("College not found")
    name, content_type = check_file(filename, content)
    title = " ".join(title.split())
    if not 2 <= len(title) <= 200:
        raise BadRequestError("Give the document a name of 2 to 200 characters")
    sha256 = hashlib.sha256(content).hexdigest()
    await _assert_new(db, college_id, sha256)
    document = CollegeDocument(
        college_id=college_id,
        title=title,
        description=(description or "").strip() or None,
        category=category,
        visibility=visibility,
        academic_year=(academic_year or "").strip()[:20] or None,
        valid_until=valid_until,
        filename=name,
        content_type=content_type,
        size_bytes=len(content),
        sha256=sha256,
        status=IngestStatus.PROCESSING,
        uploaded_by_id=scope.user_id,
        uploaded_by_name=scope.user_name,
    )
    db.add(document)
    await db.flush()
    db.add(CollegeDocumentFile(document_id=document.id, content=content))
    record(
        db,
        scope,
        "DOCUMENT_UPLOADED",
        "document",
        document.id,
        title,
        college_id,
        {"visibility": [None, visibility.value]},
    )
    await db.commit()
    return document


async def update_document(
    db: AsyncSession, scope: AccessScope, document_id: int, data: DocumentUpdate
) -> tuple[CollegeDocument, bool]:
    """Change the details. Returns (document, needs indexing again)."""
    document = await get_document(db, scope, document_id)
    updates = data.model_dump(exclude_unset=True)
    for required in ("title", "category", "visibility"):
        if required in updates and updates[required] is None:
            del updates[required]
    changes = apply_changes(document, updates)
    # The name, category and year are part of every passage.
    reindex = bool({"title", "category", "academic_year"} & changes.keys())
    if "visibility" in changes and document.rag_document_id:
        source = await db.get(Document, document.rag_document_id)
        if source:
            source.visibility = document.visibility.value
    if reindex:
        document.status = IngestStatus.PROCESSING
        document.error = None
    if changes:
        record(
            db,
            scope,
            "DOCUMENT_UPDATED",
            "document",
            document.id,
            document.title,
            document.college_id,
            changes,
        )
    await db.commit()
    if changes:
        _clear_answers()
    return document, reindex


async def replace_file(
    db: AsyncSession,
    scope: AccessScope,
    document_id: int,
    filename: str,
    content: bytes,
) -> CollegeDocument:
    document = await get_document(db, scope, document_id)
    name, content_type = check_file(filename, content)
    sha256 = hashlib.sha256(content).hexdigest()
    if sha256 == document.sha256:
        raise ConflictError("This is the same file as the current version")
    await _assert_new(db, document.college_id, sha256, document.id)
    stored = await db.get(CollegeDocumentFile, document.id)
    if stored is None:
        db.add(CollegeDocumentFile(document_id=document.id, content=content))
    else:
        stored.content = content
    document.filename, document.content_type = name, content_type
    document.size_bytes, document.sha256 = len(content), sha256
    document.version += 1
    document.status, document.error = IngestStatus.PROCESSING, None
    record(
        db,
        scope,
        "DOCUMENT_REPLACED",
        "document",
        document.id,
        document.title,
        document.college_id,
        {"version": [document.version - 1, document.version]},
    )
    await db.commit()
    return document


async def retry_document(
    db: AsyncSession, scope: AccessScope, document_id: int
) -> CollegeDocument:
    document = await get_document(db, scope, document_id)
    document.status, document.error = IngestStatus.PROCESSING, None
    await db.commit()
    return document


async def delete_document(
    db: AsyncSession, scope: AccessScope, document_id: int
) -> None:
    document = await get_document(db, scope, document_id)
    source = (
        await db.get(Document, document.rag_document_id)
        if document.rag_document_id
        else None
    )
    record(
        db,
        scope,
        "DOCUMENT_DELETED",
        "document",
        document.id,
        document.title,
        document.college_id,
    )
    await db.delete(document)
    await db.flush()
    if source is not None:
        await db.delete(source)
    await db.commit()
    _clear_answers()


def _clear_answers() -> None:
    from api.services.rag_service import clear_rag_response_cache

    clear_rag_response_cache()


# ── Indexing (runs in the background, outside any request) ───────────────────


def build_passages(
    text: str, college: College, document: CollegeDocument
) -> list[dict[str, Any]]:
    """Split the text and put the college and document name on every passage,
    so "hostel fees at X" finds a fee table that never repeats the name."""
    mode = resolve_chunk_mode(None)
    chunks = (chunk_records if mode == "record" else chunk_text)(
        text, chunk_size=settings.CHUNK_SIZE, overlap=settings.CHUNK_OVERLAP
    )
    who = college.college_name
    extra = ", ".join(
        x
        for x in (college.short_name, f"code {college.code}" if college.code else None)
        if x
    )
    if extra:
        who += f" ({extra})"
    label = f"{document.title} · {CATEGORY_LABELS[document.category]}"
    if document.academic_year:
        label += f" · {document.academic_year}"
    for chunk in chunks:
        chunk["text_content"] = f"[{who} · {label}]\n{chunk['text_content']}"
        chunk["sha256"] = hashlib.sha256(chunk["text_content"].encode()).hexdigest()
    return chunks


async def ingest(sessions: async_sessionmaker[AsyncSession], document_id: int) -> None:
    """Extract, split, embed and store one document. Failures are saved on the
    document, where staff can read them and press Retry."""
    try:
        async with sessions() as db:
            document = await db.get(CollegeDocument, document_id)
            if document is None:
                return
            version, filename = document.version, document.filename
            college = await db.get(College, document.college_id)
            content = await file_content(db, document_id)
            assert college is not None
            text = await asyncio.to_thread(extract_text, filename, content)
            chunks = build_passages(text, college, document)
            reference = stored_document_ref(
                f"{college.college_name} — {document.title} [#{document.id}]",
                resolve_chunk_mode(None),
            )
            # Embedding calls an outside service; hold no transaction meanwhile.
            await db.rollback()
            await store_document(
                db,
                reference,
                chunks,
                before_save=lambda s: _finish(s, document_id, version, len(chunks)),
            )
        logger.info("college_document_indexed", document_id=document_id)
    except _Superseded:
        logger.info("college_document_superseded", document_id=document_id)
    except Exception as e:
        known = isinstance(e, DocumentProcessingError)
        logger.error("college_document_failed", document_id=document_id, error=str(e))
        message = (
            str(e)
            if known
            else "The search service could not index this file. Try again in a minute."
        )
        async with sessions() as db:
            document = await db.get(CollegeDocument, document_id)
            if document is not None:
                document.status, document.error = IngestStatus.FAILED, message[:500]
                await notify(
                    db,
                    [document.uploaded_by_id],
                    Module.DOCUMENTS,
                    document.college_id,
                    "A document could not be read",
                    f"{document.title}: {message}",
                    document.id,
                    f"document:{document.id}:failed:{document.version}",
                )
                await db.commit()


class _Superseded(Exception):
    """The document was deleted or replaced while it was being indexed."""


async def _finish(db: AsyncSession, document_id: int, version: int, count: int) -> Any:
    """Under a row lock: drop the old index entry and mark the document ready.
    Returns a function that links the new entry."""
    stmt = (
        select(CollegeDocument)
        .where(CollegeDocument.id == document_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    document = (await db.execute(stmt)).scalars().first()
    if document is None or document.version != version:
        raise _Superseded
    if document.rag_document_id:
        old = await db.get(Document, document.rag_document_id)
        if old is not None:
            await db.delete(old)
            await db.flush()
    document.status, document.error = IngestStatus.READY, None
    document.chunk_count = count
    document.updated_at = datetime.now(timezone.utc)

    def link(source: Document) -> None:
        source.college_id = document.college_id
        source.visibility = document.visibility.value
        document.rag_document_id = source.id

    return link


async def resume_interrupted(sessions: async_sessionmaker[AsyncSession]) -> None:
    """Finish documents that were being indexed when the server stopped."""
    async with sessions() as db:
        stmt = select(CollegeDocument.id).where(
            CollegeDocument.status == IngestStatus.PROCESSING
        )
        waiting = [i for (i,) in (await db.execute(stmt)).all()]
    for document_id in waiting:
        await ingest(sessions, document_id)
