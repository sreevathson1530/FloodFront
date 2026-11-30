"""Admin commands. Run from backend/ with the virtualenv active:

    python -m app.cli migrate
    python -m app.cli create-admin --username asha --display-name "Asha R"
    python -m app.cli status
    python -m app.cli import-hotspots ../data/hotspots/hyderabad-waterlogging-areas.csv
    python -m app.cli refresh-rain

There are no default accounts or passwords (BUILD_PROMPT §11).
"""

from __future__ import annotations

import argparse
import asyncio
import getpass
import re
import sys
from pathlib import Path

from sqlalchemy import func, select

from app.config import get_settings
from app.db import make_engine, make_sessionmaker
from app.models import Gateway, Node, User
from app.schemas.api import USERNAME_PATTERN
from app.services import audit
from app.services.security import hash_password, password_problem
from app.timeutil import utcnow

BACKEND_DIR = Path(__file__).resolve().parents[1]


def _read_password(from_stdin: bool) -> str:
    if from_stdin:
        password = sys.stdin.readline().rstrip("\r\n")
    else:
        password = getpass.getpass("Password (12+ characters): ")
        if getpass.getpass("Repeat it: ") != password:
            raise SystemExit("The passwords don't match.")
    problem = password_problem(password)
    if problem:
        raise SystemExit(problem)
    return password


async def _create_admin(username: str, display_name: str, password: str) -> None:
    engine = make_engine(get_settings().async_database_url, get_settings().db_schema)
    try:
        async with make_sessionmaker(engine)() as db:
            if await db.scalar(select(User).where(User.username == username)):
                raise SystemExit(f"The username {username} is taken.")
            user = User(username=username, display_name=display_name, role="admin", active=True,
                        password_hash=hash_password(password), created_at=utcnow())
            db.add(user)
            await db.flush()
            await audit.record(db, actor=None, actor_label="cli", entity_type="user", entity_id=user.id,
                               action="created", after={"username": username, "display_name": display_name, "role": "admin"})
            await db.commit()
            print(f"Admin {username} created. Sign in at the console, then add the other accounts in Settings > Users.")
    finally:
        await engine.dispose()


async def _status() -> None:
    engine = make_engine(get_settings().async_database_url, get_settings().db_schema)
    try:
        async with make_sessionmaker(engine)() as db:
            users = await db.scalar(select(func.count()).select_from(User))
            nodes = await db.scalar(select(func.count()).select_from(Node))
            gateways = await db.scalar(select(func.count()).select_from(Gateway))
            print(f"Database reachable. Users: {users}, nodes: {nodes}, gateways: {gateways}.")
    finally:
        await engine.dispose()


async def _import_hotspots(path: Path) -> None:
    from app.services import hotspot_import

    try:
        rows = hotspot_import.parse(path.read_text(encoding="utf-8"))
    except hotspot_import.ImportProblem as exc:
        lines = "".join(f"\n  {p}" for p in exc.problems)
        raise SystemExit(f"Nothing imported. Fix these and run it again:{lines}") from None
    engine = make_engine(get_settings().async_database_url, get_settings().db_schema)
    try:
        async with make_sessionmaker(engine)() as db:
            result = await hotspot_import.apply(db, rows, actor=None, actor_label="cli", file_name=path.name)
            await db.commit()
        print(f"Hotspots from {path.name}: {result.added} added, {result.updated} updated, "
              f"{result.unchanged} unchanged.")
    finally:
        await engine.dispose()


async def _refresh_rain() -> None:
    from app.services import rain

    class _NoHub:
        def publish(self, *_: object) -> None:
            pass

    settings = get_settings()
    if not settings.open_meteo_url:
        raise SystemExit("OPEN_METEO_URL is empty, so the rain source is off.")
    engine = make_engine(settings.async_database_url, settings.db_schema)
    try:
        stored = await rain.refresh(make_sessionmaker(engine), settings, _NoHub())
        print(f"Rain estimates stored for {stored} hotspot(s). Errors, if any, are on the System Health page.")
    finally:
        await engine.dispose()


def _migrate() -> None:
    from alembic import command
    from alembic.config import Config

    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    command.upgrade(cfg, "head")
    print("Database schema is up to date.")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m app.cli", description="FloodFront admin commands")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("migrate", help="create or upgrade the database schema")
    sub.add_parser("status", help="check the database connection")
    admin = sub.add_parser("create-admin", help="create an admin account")
    admin.add_argument("--username", required=True)
    admin.add_argument("--display-name", required=True)
    admin.add_argument("--password-stdin", action="store_true", help="read the password from stdin (no prompt)")
    hotspots = sub.add_parser("import-hotspots", help="import or update hotspots from a CSV (DATA_IMPORT.md)")
    hotspots.add_argument("csv", type=Path)
    sub.add_parser("refresh-rain", help="fetch rain estimates for every hotspot now (Open-Meteo)")
    args = parser.parse_args(argv)

    if args.command == "migrate":
        _migrate()
    elif args.command == "status":
        asyncio.run(_status())
    elif args.command == "create-admin":
        username = args.username.strip().lower()
        if not re.fullmatch(USERNAME_PATTERN, username):
            raise SystemExit("Usernames are 3-64 characters: lower-case letters, digits, '.', '_' or '-'.")
        password = _read_password(args.password_stdin)
        asyncio.run(_create_admin(username, args.display_name.strip(), password))
    elif args.command == "import-hotspots":
        asyncio.run(_import_hotspots(args.csv))
    elif args.command == "refresh-rain":
        asyncio.run(_refresh_rain())


if __name__ == "__main__":
    main()
