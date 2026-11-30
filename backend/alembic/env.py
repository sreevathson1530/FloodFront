"""Alembic environment. Run from backend/: `alembic upgrade head` (reads DATABASE_URL).

Tests and tools can pass an open synchronous connection in config.attributes["connection"].
"""

from __future__ import annotations

import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy.engine import Connection

from app.models import Base

config = context.config
if config.config_file_name is not None and config.attributes.get("configure_logger", True):
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata


def run_with_connection(connection: Connection, schema: str | None = None) -> None:
    # With DB_SCHEMA set, the search path is "<schema>, public" (public keeps PostGIS). The version
    # table must live in <schema> too: otherwise Alembic finds public's version table, decides the
    # schema is up to date, creates nothing there, and every query falls through to public.
    context.configure(connection=connection, target_metadata=target_metadata, compare_type=True,
                      version_table_schema=schema)
    with context.begin_transaction():
        context.run_migrations()


async def run_async() -> None:
    from app.config import get_settings
    from app.db import make_engine

    settings = get_settings()
    engine = make_engine(settings.async_database_url, settings.db_schema)
    async with engine.connect() as connection:
        await connection.run_sync(run_with_connection, settings.db_schema)
    await engine.dispose()


if context.is_offline_mode():
    raise SystemExit("Offline (--sql) migrations are not supported; run against a database.")

shared = config.attributes.get("connection")
if shared is not None:
    run_with_connection(shared)
else:
    asyncio.run(run_async())
