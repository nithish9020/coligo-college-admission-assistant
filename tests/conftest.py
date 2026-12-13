"""Shared fixtures. DB tests use a throw-away `coligo_test` database on the
compose Postgres (pgvector/pgvector:pg16, host port 5433) and are skipped when
it is unreachable. Override with COLIGO_TEST_DATABASE_URL."""

import asyncio
import os
from collections.abc import Awaitable, Callable
from typing import Any

import pytest

TEST_DB_URL = os.environ.get(
    "COLIGO_TEST_DATABASE_URL",
    "postgresql+asyncpg://dte:dte_secret@localhost:5433/coligo_test",
)


async def _ensure_database() -> None:
    import asyncpg

    base, dbname = TEST_DB_URL.replace("postgresql+asyncpg", "postgresql").rsplit(
        "/", 1
    )
    conn = await asyncpg.connect(f"{base}/postgres", timeout=3)
    try:
        exists = await conn.fetchval(
            "SELECT 1 FROM pg_database WHERE datname = $1", dbname
        )
        if not exists:
            await conn.execute(f'CREATE DATABASE "{dbname}"')
    finally:
        await conn.close()


async def _reset_schema(engine: Any) -> None:
    from sqlalchemy import text

    import api.models  # noqa: F401
    from api.core.database import Base

    async with engine.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
        await conn.execute(
            text(
                "CREATE INDEX IF NOT EXISTS ix_chunks_fts ON document_chunks "
                "USING gin (to_tsvector('simple'::regconfig, text_content))"
            )
        )


@pytest.fixture(scope="session")
def pg_available() -> bool:
    try:
        asyncio.run(_ensure_database())
        return True
    except Exception:
        return False


@pytest.fixture
def run_db(pg_available: bool) -> Callable[[Callable[[Any], Awaitable[Any]]], Any]:
    """Run `async fn(session)` against a freshly reset test database."""
    if not pg_available:
        pytest.skip("compose Postgres (localhost:5433) not reachable")

    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

    def runner(fn: Callable[[Any], Awaitable[Any]]) -> Any:
        async def _go() -> Any:
            engine = create_async_engine(TEST_DB_URL)
            try:
                await _reset_schema(engine)
                async with AsyncSession(engine, expire_on_commit=False) as session:
                    return await fn(session)
            finally:
                await engine.dispose()

        return asyncio.run(_go())

    return runner
