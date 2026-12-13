import asyncio
from typing import List

from google import genai
from google.genai import errors as genai_errors

from api.core.config import settings
from api.core.exceptions import DocumentProcessingError
from api.core.logging import get_logger
from api.services.trace import timed

logger = get_logger(__name__)

# Module-level singleton — genai.Client is stateless and thread-safe.
_embed_client: genai.Client | None = None


def _get_embed_client() -> genai.Client:
    """Return (and lazily create) the shared Gemini embedding client."""
    global _embed_client
    if _embed_client is None:
        if not settings.GEMINI_API_KEY:
            raise DocumentProcessingError(
                "GEMINI_API_KEY is not configured in the application environment."
            )
        _embed_client = genai.Client(api_key=settings.GEMINI_API_KEY)
    return _embed_client


async def get_embeddings(texts: List[str]) -> List[List[float]]:
    """Fetch text embeddings using Google Gemini API (google-genai SDK)."""
    with timed("embed"):
        return await _get_embeddings(texts)


MAX_EMBED_ATTEMPTS = 5
EMBED_BATCH_SIZE = 20
RATE_LIMIT_BACKOFF_SECONDS = 12


def _embed_batch_sync(client: genai.Client, batch: List[str]) -> List[List[float]]:
    result = client.models.embed_content(
        model=settings.GEMINI_EMBEDDING_MODEL,
        contents=batch,  # type: ignore[arg-type]
        config={"output_dimensionality": settings.EMBEDDING_DIMENSION},
    )
    embeddings = result.embeddings or []
    if not embeddings:
        raise DocumentProcessingError(
            "Gemini embedding API returned no embedding for a chunk."
        )
    return [list(emb.values or []) for emb in embeddings]


def _is_rate_limit(err: Exception) -> bool:
    return "429" in str(err) or "RESOURCE_EXHAUSTED" in str(err)


async def _embed_batch_with_retry(
    client: genai.Client, batch: List[str]
) -> List[List[float]]:
    """Embed one batch, retrying up to MAX_EMBED_ATTEMPTS times.

    Rate limits (429) back off 12, 24, 36, 48 s; other errors wait 2 s. After
    the final attempt a DocumentProcessingError is raised — a batch is never
    silently skipped (the old `attempt >= 5` check inside range(5) could never
    fire, so five 429s returned fewer vectors than inputs).
    """
    for attempt in range(MAX_EMBED_ATTEMPTS):
        last_attempt = attempt == MAX_EMBED_ATTEMPTS - 1
        try:
            vectors = await asyncio.to_thread(_embed_batch_sync, client, batch)
            if len(vectors) != len(batch):
                raise DocumentProcessingError(
                    f"Mismatch: expected {len(batch)}, got {len(vectors)}"
                )
            return vectors
        except genai_errors.ClientError as e:
            if not _is_rate_limit(e):
                logger.error("gemini_embedding_api_failed", error=str(e))
                raise DocumentProcessingError(
                    f"Gemini embedding API error: {str(e)}"
                ) from e
            if last_attempt:
                logger.error("gemini_embedding_api_rate_limit_exhausted")
                raise DocumentProcessingError(
                    "Gemini API rate limit exhausted after "
                    f"{MAX_EMBED_ATTEMPTS} attempts."
                ) from e
            wait_sec = (attempt + 1) * RATE_LIMIT_BACKOFF_SECONDS
            logger.warning(
                "gemini_embedding_rate_limited_retrying",
                attempt=attempt + 1,
                wait_seconds=wait_sec,
            )
            await asyncio.sleep(wait_sec)
        except Exception as e:
            if last_attempt:
                logger.error("gemini_embedding_api_failed", error=str(e))
                raise DocumentProcessingError(
                    f"Failed to generate embeddings from Gemini API: {str(e)}"
                ) from e
            await asyncio.sleep(2)
    raise DocumentProcessingError("unreachable: embedding retry loop exited")


async def _get_embeddings(texts: List[str]) -> List[List[float]]:
    client = _get_embed_client()
    all_embeddings: List[List[float]] = []

    # google-genai embed_content supports batches natively; 20 per request.
    for i in range(0, len(texts), EMBED_BATCH_SIZE):
        batch = texts[i : i + EMBED_BATCH_SIZE]
        logger.debug(
            "sending_gemini_embedding_batch",
            batch_index=i // EMBED_BATCH_SIZE,
            batch_size=len(batch),
        )
        all_embeddings.extend(await _embed_batch_with_retry(client, batch))
        if i + EMBED_BATCH_SIZE < len(texts):
            await asyncio.sleep(0.5)

    if len(all_embeddings) != len(texts):
        raise DocumentProcessingError(
            f"Embedding count mismatch: {len(texts)} inputs, "
            f"{len(all_embeddings)} vectors."
        )
    return all_embeddings
