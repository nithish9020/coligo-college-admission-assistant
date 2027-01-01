"""Serve the built web app (web/dist) from the API process.

One process and one origin: the sign-in cookies need no cross-site setup.
"""

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from api.core.config import settings
from api.core.logging import get_logger

logger = get_logger(__name__)
DIST = Path(__file__).resolve().parents[2] / "web" / "dist"


def mount_web_app(app: FastAPI, dist: Path = DIST) -> None:
    """Register last: the page route matches every path the API does not."""
    index = dist / "index.html"
    if not index.is_file():
        logger.warning("web_app_not_built", expected=str(index))

        @app.get("/", include_in_schema=False)
        async def root() -> dict[str, str | None]:
            return {
                "message": "Coligo API. The web app is not built: see web/README.md",
                "docs": settings.DOCS_URL,
                "health": "/health",
            }

        return

    # File names carry a content hash, so they can be cached for good.
    app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")
    public = {p.name for p in dist.iterdir() if p.is_file()}

    @app.get("/{path:path}", include_in_schema=False)
    async def page(path: str) -> FileResponse:
        if path in public:
            return FileResponse(dist / path)
        if path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not found")
        return FileResponse(
            index,
            headers={
                "Cache-Control": "no-cache",
                "X-Frame-Options": "DENY",
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "same-origin",
            },
        )
