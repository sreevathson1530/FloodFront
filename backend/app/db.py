from __future__ import annotations

from collections.abc import AsyncIterator

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool


def make_engine(url: str, schema: str | None = None, pool: str = "queue") -> AsyncEngine:
    connect_args = {"server_settings": {"search_path": f"{schema},public"}} if schema else {}
    if pool == "null":
        # Serverless: no connection outlives the request that opened it.
        return create_async_engine(url, poolclass=NullPool, connect_args=connect_args)
    return create_async_engine(url, pool_size=10, max_overflow=5, pool_pre_ping=True, connect_args=connect_args)


def make_sessionmaker(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


async def get_db(request: Request) -> AsyncIterator[AsyncSession]:
    """One session per request. Routes commit explicitly."""
    async with request.app.state.sessionmaker() as session:
        yield session
