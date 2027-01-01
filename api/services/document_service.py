import os
import urllib.error
import urllib.request
from collections.abc import Awaitable, Callable
from typing import Any, Tuple
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from api.core.config import settings
from api.core.exceptions import (
    DocumentNotFoundError,
    InvalidDocumentRefError,
)
from api.core.ingest_policy import validate_local_path, validate_remote_url
from api.core.logging import get_logger
from api.models import Document, DocumentChunk
from api.services.chunker import (
    chunk_records,
    chunk_text,
    resolve_chunk_mode,
    stored_document_ref,
)
from api.services.embedding_service import get_embeddings
from api.services.pdf_extractor import extract_text_from_pdf_bytes

logger = get_logger(__name__)


def _is_url(ref: str) -> bool:
    """Helper to check if a reference string is a valid URL."""
    try:
        result = urlparse(ref)
        return all([result.scheme, result.netloc])
    except ValueError:
        return False


class _AllowlistRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Re-check every redirect target against the ingest allowlist."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        validate_remote_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_url_opener = urllib.request.build_opener(_AllowlistRedirectHandler)


def _fetch_from_url(url: str) -> bytes:
    """Download PDF bytes from an allowlisted https URL (redirects re-checked)."""
    validate_remote_url(url)
    logger.debug("fetching_document_from_url", url=url)
    try:
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124"
                )
            },
        )
        # Using a 10-second timeout to prevent blocking indefinitely
        with _url_opener.open(req, timeout=10) as response:
            return bytes(response.read())
    except InvalidDocumentRefError:
        raise
    except urllib.error.HTTPError as e:
        logger.error(
            "url_fetch_http_error", url=url, status_code=e.code, reason=e.reason
        )
        raise DocumentNotFoundError(
            f"Failed to fetch document from URL. HTTP status {e.code}: {e.reason}"
        ) from e
    except urllib.error.URLError as e:
        logger.error("url_fetch_url_error", url=url, reason=str(e.reason))
        raise DocumentNotFoundError(
            f"Failed to fetch document from URL. Network error: {e.reason}"
        ) from e
    except TimeoutError as e:
        logger.error("url_fetch_timeout", url=url)
        raise DocumentNotFoundError(
            "Failed to fetch document from URL. Request timed out."
        ) from e
    except Exception as e:
        logger.error("url_fetch_unexpected_error", url=url, error=str(e))
        raise DocumentNotFoundError(
            f"Failed to fetch document from URL: {str(e)}"
        ) from e


def _fetch_from_local_path(path: str) -> bytes:
    """Read PDF bytes from a local file path."""
    logger.debug("reading_document_from_local_path", path=path)

    # Only files inside data/ (after resolving '..' and symlinks).
    abs_path = validate_local_path(path)

    if not os.path.exists(abs_path):
        logger.error("local_file_not_found", path=abs_path)
        raise DocumentNotFoundError(f"Local document file not found at path: {path}")

    if os.path.isdir(abs_path):
        logger.error("local_path_is_directory", path=abs_path)
        raise InvalidDocumentRefError(
            f"Document reference path points to a directory: {path}"
        )

    try:
        with open(abs_path, "rb") as f:
            return f.read()
    except PermissionError as e:
        logger.error("local_file_permission_denied", path=abs_path, error=str(e))
        raise DocumentNotFoundError(
            f"Permission denied reading local document: {path}"
        ) from e
    except Exception as e:
        logger.error("local_file_read_error", path=abs_path, error=str(e))
        raise DocumentNotFoundError(
            f"Failed to read local document file: {str(e)}"
        ) from e


async def store_document(
    db: AsyncSession,
    document_ref: str,
    chunks: list[dict[str, Any]],
    before_save: Callable[[AsyncSession], Awaitable[Callable[[Document], None]]]
    | None = None,
) -> Tuple[Document, int]:
    """Embed the chunks and store them as one searchable document, replacing any
    earlier copy with the same reference. Returns (document, vectors reused).

    `before_save` runs in the same transaction, after embedding and before
    anything is written; the function it returns receives the new document.
    """
    # Reuse existing embeddings by sha256 to save API calls, while every
    # document still owns its own DocumentChunk rows.
    vectors: dict[str, Any] = {}
    hashes = [c["sha256"] for c in chunks]
    if hashes:
        known = await db.execute(
            select(DocumentChunk.sha256, DocumentChunk.embedding).where(
                DocumentChunk.sha256.in_(hashes)
            )
        )
        for sha256_hash, emb in known.all():
            vectors.setdefault(sha256_hash, emb)
    missing = [c for c in chunks if c["sha256"] not in vectors]
    if missing:
        embedded = await get_embeddings([c["text_content"] for c in missing])
        for c, emb in zip(missing, embedded, strict=True):
            vectors[c["sha256"]] = emb

    link = await before_save(db) if before_save else None

    existing_query = select(Document).where(Document.document_ref == document_ref)
    existing = (await db.execute(existing_query)).scalars().first()
    if existing:
        logger.info(
            "document_reprocessing_deleting_old_record", document_ref=document_ref
        )
        await db.delete(existing)
        await db.flush()

    document = Document(document_ref=document_ref)
    db.add(document)
    await db.flush()  # Populates document.id
    if link:
        link(document)
    for c in chunks:
        db.add(
            DocumentChunk(
                document_id=document.id,
                chunk_index=c["chunk_index"],
                text_content=c["text_content"],
                sha256=c["sha256"],
                embedding=vectors[c["sha256"]],
            )
        )
    await db.commit()

    # New documents must be retrievable at once, so drop remembered answers.
    from api.services.rag_service import clear_rag_response_cache

    clear_rag_response_cache()
    return document, len(chunks) - len(missing)


async def process_document(
    db: AsyncSession, document_ref: str, chunk_mode: str | None = None
) -> Tuple[str, int, int, int]:
    """Fetch PDF document, extract text, chunk it, embed it, and store in database.

    Handles deduplication of chunks globally: if a chunk SHA-256 already exists,
    it skips storing that chunk again and avoids generating its embedding.

    Returns:
        Tuple of (extracted_text, total_chunks, inserted_chunks, skipped_chunks)
    """
    logger.info("processing_document_start", document_ref=document_ref)

    if _is_url(document_ref):
        doc_bytes = _fetch_from_url(document_ref)
    else:
        doc_bytes = _fetch_from_local_path(document_ref)

    if document_ref.endswith(".txt"):
        extracted_text = doc_bytes.decode("utf-8", errors="ignore")
    else:
        extracted_text = extract_text_from_pdf_bytes(doc_bytes)

    # Structured logging of extracted text for verification
    preview_len = min(200, len(extracted_text))
    logger.info(
        "document_text_extracted_for_db",
        document_ref=document_ref,
        extracted_length=len(extracted_text),
        text_preview=extracted_text[:preview_len]
        + ("..." if len(extracted_text) > preview_len else ""),
    )

    # 1. Split text into chunks (CHUNK_MODE: word512 | record)
    mode = resolve_chunk_mode(chunk_mode)
    chunker = chunk_records if mode == "record" else chunk_text
    chunks = chunker(
        extracted_text,
        chunk_size=settings.CHUNK_SIZE,
        overlap=settings.CHUNK_OVERLAP,
    )
    total_chunks = len(chunks)
    # The file is read from `document_ref`; record-mode chunks are stored under
    # "<ref>#record" so both chunkings of the same file can coexist.
    document_ref = stored_document_ref(document_ref, mode)

    _, reused_embeddings_count = await store_document(db, document_ref, chunks)
    logger.info(
        "document_processing_db_success",
        document_ref=document_ref,
        total_chunks=total_chunks,
        inserted_chunks=total_chunks,
        reused_embeddings_count=reused_embeddings_count,
    )

    return (
        extracted_text,
        total_chunks,
        total_chunks,
        reused_embeddings_count,
    )


async def delete_document(db: AsyncSession, document_id: int) -> bool:
    """Delete a document and its owned chunks safely."""
    doc = await db.get(Document, document_id)
    if not doc:
        return False

    await db.delete(doc)
    await db.commit()

    from api.services.rag_service import clear_rag_response_cache

    clear_rag_response_cache()

    logger.info("document_deleted", document_id=document_id)
    return True
