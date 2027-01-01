from datetime import date
from urllib.parse import quote

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    Query,
    Response,
    UploadFile,
    status,
)
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from api.core.access import AccessLevel, AccessScope, Module
from api.core.config import settings
from api.core.database import async_session_factory, get_db
from api.core.deps import require
from api.core.exceptions import BadRequestError, InvalidFileError
from api.core.ingest_policy import validate_remote_url
from api.models import CollegeDocument, DocumentChunk
from api.models.college_document import DocumentCategory, IngestStatus, Visibility
from api.schemas.brochure_extraction import BrochureExtractionResult
from api.schemas.portal import (
    AskBody,
    AskResponse,
    DocumentPage,
    DocumentResponse,
    DocumentUpdate,
    Message,
    OfficialDocument,
    Passage,
)
from api.services.brochure_extraction_service import extract_brochure_details
from api.services.portal import assistant, gaps, insights
from api.services.portal import documents as service
from api.services.web_scraper import scrape_college_urls

router = APIRouter(tags=["Portal: documents"])

view = require(Module.DOCUMENTS)
edit = require(Module.DOCUMENTS, AccessLevel.EDIT)


def get_sessions() -> async_sessionmaker[AsyncSession]:
    """Sessions for work that outlives the request (replaced in tests)."""
    return async_session_factory


async def _read(file: UploadFile) -> bytes:
    limit = settings.MAX_DOCUMENT_SIZE_MB * 1024 * 1024
    content = await file.read(limit + 1)
    if len(content) > limit:
        raise InvalidFileError(
            f"The file must be smaller than {settings.MAX_DOCUMENT_SIZE_MB} MB"
        )
    return content


async def _response(db: AsyncSession, document: CollegeDocument) -> DocumentResponse:
    return (await service.to_responses(db, [document]))[0]


@router.get("/documents", response_model=DocumentPage)
async def list_documents(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    college_id: int | None = None,
    search: str | None = Query(None, max_length=100),
    category: DocumentCategory | None = None,
    ingest_status: IngestStatus | None = Query(None, alias="status"),
    visibility: Visibility | None = None,
    scope: AccessScope = Depends(view),
    db: AsyncSession = Depends(get_db),
) -> DocumentPage:
    return await service.list_documents(
        db, scope, page, size, college_id, search, category, ingest_status, visibility
    )


@router.post(
    "/documents", response_model=DocumentResponse, status_code=status.HTTP_201_CREATED
)
async def upload_document(
    background: BackgroundTasks,
    file: UploadFile = File(...),
    title: str = Form(..., max_length=200),
    college_id: int = Form(...),
    category: DocumentCategory = Form(...),
    visibility: Visibility = Form(Visibility.PUBLIC),
    description: str | None = Form(None, max_length=2000),
    academic_year: str | None = Form(None, max_length=20),
    valid_until: date | None = Form(None),
    gap_id: int | None = Form(None),
    scope: AccessScope = Depends(edit),
    db: AsyncSession = Depends(get_db),
    sessions: async_sessionmaker[AsyncSession] = Depends(get_sessions),
) -> DocumentResponse:
    """Save the file and its name, then feed it to search in the background."""
    if gap_id is not None:
        await gaps.get_gap(db, scope, gap_id)
    document = await service.create_document(
        db,
        scope,
        college_id,
        title,
        category,
        visibility,
        file.filename or "document",
        await _read(file),
        description,
        academic_year,
        valid_until,
    )
    if gap_id is not None:
        await gaps.close_with(db, scope, gap_id, document)
    background.add_task(service.ingest, sessions, document.id)
    return await _response(db, document)


@router.post(
    "/documents/from-web",
    response_model=DocumentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def import_web_pages(
    background: BackgroundTasks,
    urls: list[str] = Form(..., min_length=1, max_length=10),
    title: str = Form(..., max_length=200),
    college_id: int = Form(...),
    category: DocumentCategory = Form(...),
    visibility: Visibility = Form(Visibility.PUBLIC),
    scope: AccessScope = Depends(edit),
    db: AsyncSession = Depends(get_db),
    sessions: async_sessionmaker[AsyncSession] = Depends(get_sessions),
) -> DocumentResponse:
    """Read pages of the college's website and store them as one document."""
    scope.assert_can_access(college_id)
    for url in urls:
        validate_remote_url(url)
    text, pages = await scrape_college_urls(urls, title)
    if not pages:
        raise BadRequestError("No text could be read from these pages")
    document = await service.create_document(
        db,
        scope,
        college_id,
        title,
        category,
        visibility,
        "web-pages.txt",
        text.encode(),
        "Imported from " + ", ".join(urls),
    )
    background.add_task(service.ingest, sessions, document.id)
    return await _response(db, document)


@router.get("/documents/official", response_model=list[OfficialDocument])
async def official_documents(
    _: AccessScope = Depends(view), db: AsyncSession = Depends(get_db)
) -> list[OfficialDocument]:
    return [OfficialDocument(**d) for d in await insights.official_documents(db)]


@router.get("/documents/{document_id}", response_model=DocumentResponse)
async def get_document(
    document_id: int,
    scope: AccessScope = Depends(view),
    db: AsyncSession = Depends(get_db),
) -> DocumentResponse:
    return await _response(db, await service.get_document(db, scope, document_id))


@router.patch("/documents/{document_id}", response_model=DocumentResponse)
async def update_document(
    document_id: int,
    body: DocumentUpdate,
    background: BackgroundTasks,
    scope: AccessScope = Depends(edit),
    db: AsyncSession = Depends(get_db),
    sessions: async_sessionmaker[AsyncSession] = Depends(get_sessions),
) -> DocumentResponse:
    document, reindex = await service.update_document(db, scope, document_id, body)
    if reindex:
        background.add_task(service.ingest, sessions, document.id)
    return await _response(db, document)


@router.put("/documents/{document_id}/file", response_model=DocumentResponse)
async def replace_file(
    document_id: int,
    background: BackgroundTasks,
    file: UploadFile = File(...),
    scope: AccessScope = Depends(edit),
    db: AsyncSession = Depends(get_db),
    sessions: async_sessionmaker[AsyncSession] = Depends(get_sessions),
) -> DocumentResponse:
    document = await service.replace_file(
        db, scope, document_id, file.filename or "document", await _read(file)
    )
    background.add_task(service.ingest, sessions, document.id)
    return await _response(db, document)


@router.post("/documents/{document_id}/retry", response_model=DocumentResponse)
async def retry_document(
    document_id: int,
    background: BackgroundTasks,
    scope: AccessScope = Depends(edit),
    db: AsyncSession = Depends(get_db),
    sessions: async_sessionmaker[AsyncSession] = Depends(get_sessions),
) -> DocumentResponse:
    document = await service.retry_document(db, scope, document_id)
    background.add_task(service.ingest, sessions, document.id)
    return await _response(db, document)


@router.delete("/documents/{document_id}", response_model=Message)
async def delete_document(
    document_id: int,
    scope: AccessScope = Depends(edit),
    db: AsyncSession = Depends(get_db),
) -> Message:
    await service.delete_document(db, scope, document_id)
    return Message(message="Document deleted")


@router.get("/documents/{document_id}/file", response_class=Response)
async def download_file(
    document_id: int,
    inline: bool = False,
    scope: AccessScope = Depends(view),
    db: AsyncSession = Depends(get_db),
) -> Response:
    document = await service.get_document(db, scope, document_id)
    # Only PDFs open in the browser; anything else is always a download.
    show = inline and document.content_type == "application/pdf"
    return Response(
        await service.file_content(db, document.id),
        media_type=document.content_type,
        headers={
            "Content-Disposition": f"{'inline' if show else 'attachment'}; "
            f"filename*=UTF-8''{quote(document.filename)}",
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )


@router.get("/documents/{document_id}/passages", response_model=list[Passage])
async def document_passages(
    document_id: int,
    scope: AccessScope = Depends(view),
    db: AsyncSession = Depends(get_db),
) -> list[DocumentChunk]:
    document = await service.get_document(db, scope, document_id)
    return await service.passages(db, document)


@router.post(
    "/documents/{document_id}/extract", response_model=BrochureExtractionResult
)
async def extract_details(
    document_id: int,
    scope: AccessScope = Depends(edit),
    db: AsyncSession = Depends(get_db),
) -> BrochureExtractionResult:
    """Suggest college details, programmes and facilities found in a document.
    Nothing is saved until a person reviews them."""
    document = await service.get_document(db, scope, document_id)
    text = service.extract_text(
        document.filename, await service.file_content(db, document.id)
    )
    return BrochureExtractionResult(**await extract_brochure_details(text))


@router.post("/ask", response_model=AskResponse)
async def ask(
    body: AskBody,
    scope: AccessScope = Depends(require(Module.ASSISTANT)),
    db: AsyncSession = Depends(get_db),
) -> AskResponse:
    return await assistant.ask(db, scope, body)
