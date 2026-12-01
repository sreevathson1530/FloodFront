"""Backend test fixtures. Integration tests run against TEST_DATABASE_URL (from the environment
or the repo's .env) inside a throwaway schema per test, so they never touch the real database.

Fixture values (users, nodes, packets) are defined here and in the tests only: app code never
imports from tests/ (BUILD_PROMPT rule 1).
"""

from __future__ import annotations

import asyncio
import os
import secrets
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

REPO = Path(__file__).resolve().parents[2]
BACKEND = REPO / "backend"


def _test_database_url() -> str | None:
    url = os.environ.get("TEST_DATABASE_URL")
    env_file = REPO / ".env"
    if not url and env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("TEST_DATABASE_URL="):
                url = line.split("=", 1)[1].strip()
    return url


TEST_DATABASE_URL = _test_database_url()
requires_db = pytest.mark.skipif(not TEST_DATABASE_URL, reason="TEST_DATABASE_URL is not set")


async def _create_schema(schema: str) -> None:
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import text

    from app.db import make_engine

    admin = make_engine(TEST_DATABASE_URL)
    async with admin.begin() as conn:
        await conn.execute(text(f'CREATE SCHEMA "{schema}"'))
    await admin.dispose()

    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    cfg.attributes["configure_logger"] = False
    engine = make_engine(TEST_DATABASE_URL, schema)
    async with engine.begin() as conn:
        def upgrade(sync_conn):
            cfg.attributes["connection"] = sync_conn
            command.upgrade(cfg, "head")

        await conn.run_sync(upgrade)
    await engine.dispose()


async def _drop_schema(schema: str) -> None:
    from sqlalchemy import text

    from app.db import make_engine

    admin = make_engine(TEST_DATABASE_URL)
    async with admin.begin() as conn:
        await conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
    await admin.dispose()


@pytest.fixture
def db_schema() -> Iterator[str]:
    if not TEST_DATABASE_URL:
        pytest.skip("TEST_DATABASE_URL is not set")
    schema = "t_" + secrets.token_hex(6)
    asyncio.run(_create_schema(schema))
    try:
        yield schema
    finally:
        asyncio.run(_drop_schema(schema))


@pytest.fixture
def client(db_schema: str) -> Iterator[TestClient]:
    from app.config import Settings
    from app.main import create_app

    settings = Settings(database_url=TEST_DATABASE_URL, db_schema=db_schema, run_scheduler=False)
    with TestClient(create_app(settings), base_url="http://testserver") as c:
        yield c


def run(client: TestClient, fn, *args):
    """Run an async function inside the app's event loop (where its database engine lives)."""
    return client.portal.call(fn, *args)


async def _add_user(app, username: str, role: str, password: str) -> None:
    from app.models import User
    from app.services.security import hash_password

    async with app.state.sessionmaker() as db:
        db.add(User(username=username, display_name=username.title(), role=role, active=True,
                    password_hash=hash_password(password)))
        await db.commit()


PASSWORD = "correct horse battery"


def add_user(client: TestClient, username: str, role: str) -> None:
    run(client, _add_user, client.app, username, role, PASSWORD)


def login(client: TestClient, username: str) -> None:
    client.cookies.clear()
    r = client.post("/api/v1/auth/login", json={"username": username, "password": PASSWORD})
    assert r.status_code == 200, r.text


@pytest.fixture
def admin(client: TestClient) -> TestClient:
    add_user(client, "admin", "admin")
    login(client, "admin")
    return client
