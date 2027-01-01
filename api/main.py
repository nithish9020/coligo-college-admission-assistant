import asyncio
import os
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from api.core import settings
from api.core.config import cors_settings, enforce_production_settings
from api.core.exceptions import (
    AccountLockedError,
    AdministrationPortalError,
    BadRequestError,
    BrochureExtractionError,
    ConflictError,
    CorruptedDocumentError,
    DocumentNotFoundError,
    DocumentProcessingError,
    EmptyDocumentTextError,
    InvalidCredentialsError,
    InvalidDocumentRefError,
    InvalidFileError,
    NotAuthenticatedError,
    NotAuthorizedError,
    ResourceNotFoundError,
)
from api.core.logging import configure_logging, get_logger
from api.core.middleware import RequestLoggingMiddleware
from api.core.web import mount_web_app
from api.routers import (
    auth_router,
    chat_router,
    cutoff_router,
    document_router,
    health_router,
    portal_router,
    whatsapp_router,
)

configure_logging()
logger = get_logger(__name__)

# Fail fast: never serve production traffic with default secrets or without
# webhook signature verification.
enforce_production_settings(settings)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncGenerator[None, None]:
    logger.info(
        "app_started", environment=settings.ENVIRONMENT, docs_url=settings.DOCS_URL
    )
    from sqlalchemy import text

    import api.models  # noqa: F401
    from api.core.database import Base, async_session_factory, engine
    from api.core.schema_upgrade import bootstrap_accounts, upgrade_schema
    from api.services.portal.documents import resume_interrupted
    from api.services.portal.gaps import backfill
    from api.services.portal.notifications import sweep_forever

    tasks: list[asyncio.Task[None]] = []

    logger.info("initializing_database_tables_at_startup")
    try:
        async with engine.begin() as conn:
            # Create vector extension if not present
            await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector;"))
            # Enable pg_trgm for fast ILIKE filters on text_content
            await conn.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm;"))
            # Create all mapped tables safely (if not already existing)
            await conn.run_sync(Base.metadata.create_all)
            # GIN trigram index accelerates the ILIKE college-name filter
            # in rag_service.  Idempotent (IF NOT EXISTS).
            await conn.execute(
                text(
                    "CREATE INDEX IF NOT EXISTS ix_document_chunks_text_trgm "
                    "ON document_chunks USING gin (text_content gin_trgm_ops);"
                )
            )
            # Blank source cells are stored as NULL cutoffs (tables created
            # before this change had NOT NULL). Idempotent.
            await conn.execute(
                text("ALTER TABLE tnea_cutoffs ALTER COLUMN cutoff_mark DROP NOT NULL;")
            )
            await conn.execute(
                text("ALTER TABLE tnea_cutoffs ALTER COLUMN round_no DROP NOT NULL;")
            )
            # Expression GIN index for PostgreSQL full-text search (ts_rank_cd)
            # used by the keyword side of hybrid retrieval. The expression must
            # match hybrid_search._fts_vector() exactly.
            await conn.execute(
                text(
                    "CREATE INDEX IF NOT EXISTS ix_chunks_fts ON document_chunks "
                    "USING gin (to_tsvector('simple'::regconfig, text_content));"
                )
            )
            await upgrade_schema(conn)
        logger.info("database_tables_initialized_successfully")

        async with async_session_factory() as db:
            await bootstrap_accounts(db)
        # Kept in a variable: asyncio holds only a weak reference to tasks.
        tasks = [
            asyncio.create_task(job(async_session_factory))
            for job in (resume_interrupted, backfill, sweep_forever)
        ]

        # Automatically seed structured TNEA cutoffs from knowledge base if table empty
        try:
            from api.services.cutoff_service import seed_cutoffs_from_file

            async with async_session_factory() as db:
                seeded = await seed_cutoffs_from_file(db)
                logger.info("startup_cutoff_seed_checked", total_records=seeded)
        except Exception as e:
            logger.warning("cutoff_auto_seed_failed", error=str(e))
    except Exception as e:
        logger.error("database_table_initialization_failed", error=str(e))

    yield
    for task in tasks:
        task.cancel()
    logger.info("app_stopped")


app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    description="""
### Coligo College Admission Assistant API
Modern, scalable backend service providing API endpoints for college admission
counseling, RAG document search, and user interactions.

#### Key Features:
* **Health Checks**: Endpoint `/health` and `/health/detailed` for monitoring.
* **WhatsApp Webhook**: `/webhook` receives and routes Meta Cloud API events.
* **Staff portal**: `/api/...`, used by the web app (cookie sign-in).
* **Interactive Swagger Documentation**: Available at `/docs`.
* **ReDoc Documentation**: Available at `/redoc`.
""",
    docs_url=settings.DOCS_URL,
    redoc_url=settings.REDOC_URL,
    openapi_url=settings.OPENAPI_URL,
    swagger_ui_parameters={"docExpansion": "list", "deepLinking": True},
    lifespan=lifespan,
)

# CORS Middleware setup
# CORS: never "*" together with credentials (see config.cors_settings).
app.add_middleware(
    CORSMiddleware,
    allow_methods=["*"],
    allow_headers=["*"],
    **cors_settings(settings),  # type: ignore[arg-type]
)

# Request logging (equivalent of pino-http) — added last so it wraps
# everything else and captures true end-to-end request duration.
app.add_middleware(RequestLoggingMiddleware)

# Include Routers
app.include_router(health_router)
app.include_router(document_router)
app.include_router(chat_router)
app.include_router(whatsapp_router)
app.include_router(auth_router)
app.include_router(cutoff_router)
app.include_router(portal_router)

# Mount static files directory so official brochures and PDFs are accessible
if os.path.exists("data"):
    app.mount("/files", StaticFiles(directory="data"), name="static")


# Errors raised by services, and the status each one is sent with. An exception
# class not listed here uses its parent's entry.
ERROR_STATUS: dict[type[Exception], int] = {
    DocumentProcessingError: status.HTTP_502_BAD_GATEWAY,
    InvalidDocumentRefError: status.HTTP_422_UNPROCESSABLE_ENTITY,
    DocumentNotFoundError: status.HTTP_404_NOT_FOUND,
    CorruptedDocumentError: status.HTTP_400_BAD_REQUEST,
    EmptyDocumentTextError: status.HTTP_422_UNPROCESSABLE_ENTITY,
    BrochureExtractionError: status.HTTP_502_BAD_GATEWAY,
    AdministrationPortalError: status.HTTP_400_BAD_REQUEST,
    BadRequestError: status.HTTP_400_BAD_REQUEST,
    ConflictError: status.HTTP_409_CONFLICT,
    AccountLockedError: status.HTTP_429_TOO_MANY_REQUESTS,
    InvalidCredentialsError: status.HTTP_401_UNAUTHORIZED,
    NotAuthenticatedError: status.HTTP_401_UNAUTHORIZED,
    NotAuthorizedError: status.HTTP_403_FORBIDDEN,
    ResourceNotFoundError: status.HTTP_404_NOT_FOUND,
    InvalidFileError: status.HTTP_422_UNPROCESSABLE_ENTITY,
}


async def service_error(_: Request, exc: Exception) -> JSONResponse:
    code = next(ERROR_STATUS[c] for c in type(exc).__mro__ if c in ERROR_STATUS)
    return JSONResponse(status_code=code, content={"detail": str(exc)})


for error_class in ERROR_STATUS:
    app.add_exception_handler(error_class, service_error)

mount_web_app(app)
