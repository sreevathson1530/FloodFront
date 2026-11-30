"""DEV_AUTO_LOGIN: local development only. A visitor on this computer is signed in as the named
account; anyone else, and every install without the setting, still has to sign in."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from conftest import TEST_DATABASE_URL, add_user, requires_db

pytestmark = requires_db


def _client(db_schema: str, *, auto: str | None, peer: str, base_url: str) -> Iterator[TestClient]:
    from app.config import Settings
    from app.main import create_app

    settings = Settings(database_url=TEST_DATABASE_URL, db_schema=db_schema, run_scheduler=False, dev_auto_login=auto)
    with TestClient(create_app(settings), base_url=base_url, client=(peer, 50000)) as c:
        add_user(c, "admin", "admin")
        yield c


@pytest.fixture
def local_auto(db_schema: str) -> Iterator[TestClient]:
    yield from _client(db_schema, auto="admin", peer="127.0.0.1", base_url="http://127.0.0.1:5190")


def test_off_by_default_even_on_this_computer(db_schema):
    for c in _client(db_schema, auto=None, peer="127.0.0.1", base_url="http://127.0.0.1:5190"):
        assert c.get("/api/v1/auth/me").status_code == 401


def test_signs_in_a_local_visitor_with_a_real_session_and_an_audit_entry(local_auto):
    r = local_auto.get("/api/v1/auth/me")
    assert r.status_code == 200, r.text
    assert r.json()["user"]["username"] == "admin"
    assert "ff_session" in local_auto.cookies
    # The session works for the rest of the app, like a normal sign-in.
    assert local_auto.get("/api/v1/nodes").status_code == 200
    # The second visit reuses the session instead of creating another one.
    assert local_auto.get("/api/v1/auth/me").status_code == 200
    events = local_auto.get("/api/v1/audit", params={"entity_type": "user"}).json()["events"]
    assert [e["action"] for e in events].count("signed_in_automatically") == 1


@pytest.mark.parametrize(
    "peer, base_url, headers",
    [
        ("192.168.1.20", "http://127.0.0.1:5190", {}),  # another machine
        ("127.0.0.1", "http://192.168.1.5:5190", {}),  # the site opened by its network address
        ("127.0.0.1", "http://127.0.0.1:5190", {"X-Forwarded-For": "192.168.1.20"}),  # through a proxy
        ("127.0.0.1", "http://127.0.0.1:5190", {"Forwarded": "for=192.168.1.20"}),
        ("127.0.0.1", "http://127.0.0.1:5190", {"X-Real-IP": "192.168.1.20"}),
        ("127.0.0.1", "http://127.0.0.1:5190", {"Via": "1.1 proxy"}),
        # the dev website opened to the network with --host: a visitor there can fake Host: 127.0.0.1
        ("127.0.0.1", "http://127.0.0.1:5190", {"X-FloodFront-Exposed": "1"}),
    ],
)
def test_anyone_else_still_has_to_sign_in(db_schema, peer, base_url, headers):
    for c in _client(db_schema, auto="admin", peer=peer, base_url=base_url):
        r = c.get("/api/v1/auth/me", headers=headers)
        assert r.status_code == 401
        assert r.json()["error"] == "not_signed_in"


def test_an_unknown_username_signs_no_one_in(db_schema):
    for c in _client(db_schema, auto="nobody", peer="127.0.0.1", base_url="http://127.0.0.1:5190"):
        assert c.get("/api/v1/auth/me").status_code == 401
