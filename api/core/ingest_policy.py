"""What the ingestion endpoints may read: allowlisted https URLs, or local files
inside the project's data/ directory. Applied in document_service (covers
/documents/process, the WhatsApp /ingest admin command) and in the web
scraper (covers /documents/scrape, including redirects and crawled sub-pages).
"""

from __future__ import annotations

import os
from urllib.parse import urlparse

from api.core.config import settings
from api.core.exceptions import InvalidDocumentRefError

DATA_DIR = "data"


def allowed_domains() -> list[str]:
    return [
        d.strip().lower().lstrip(".")
        for d in settings.INGEST_ALLOWED_DOMAINS.split(",")
        if d.strip()
    ]


def is_allowed_host(host: str, domains: list[str] | None = None) -> bool:
    host = host.lower().rstrip(".")
    for domain in domains if domains is not None else allowed_domains():
        if host == domain or host.endswith("." + domain):
            return True
    return False


def validate_remote_url(url: str) -> str:
    """Require https, no credentials, default port, and an allowlisted host."""
    parsed = urlparse(url)
    if parsed.scheme != "https":
        raise InvalidDocumentRefError(f"Only https URLs may be ingested: {url}")
    if parsed.username or parsed.password:
        raise InvalidDocumentRefError("URLs with embedded credentials are not allowed")
    if parsed.port not in (None, 443):
        raise InvalidDocumentRefError("Only the default https port is allowed")
    host = parsed.hostname or ""
    if not is_allowed_host(host):
        raise InvalidDocumentRefError(
            f"Domain '{host}' is not in INGEST_ALLOWED_DOMAINS"
        )
    return url


def validate_local_path(path: str, data_dir: str = DATA_DIR) -> str:
    """Return the real path if it lies inside data/, else raise.

    realpath() resolves '..' and symlinks first, so neither can escape data/.
    """
    root = os.path.realpath(data_dir)
    real = os.path.realpath(path)
    if os.path.commonpath([root, real]) != root:
        raise InvalidDocumentRefError(
            f"Local documents must be inside the '{data_dir}/' directory: {path}"
        )
    return real
