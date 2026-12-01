"""OPEN_ACCESS_USER: the site opens without sign-in (a public demo; ARCHITECTURE §14)."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from conftest import TEST_DATABASE_URL, requires_db

pytestmark = requires_db


@pytest.fixture
def open_site(db_schema: str) -> Iterator[TestClient]:
    from app.config import Settings
    from app.main import create_app

    settings = Settings(database_url=TEST_DATABASE_URL, db_schema=db_schema, run_scheduler=False,
                        open_access_user="guest", dev_auto_login=None)
    with TestClient(create_app(settings), base_url="https://floodfront.example") as c:
        yield c


def test_any_visitor_is_the_shared_account_with_full_access(open_site):
    me = open_site.get("/api/v1/auth/me", headers={"X-Forwarded-For": "203.0.113.9"})
    assert me.status_code == 200, me.text
    body = me.json()
    assert body["open_access"] is True
    assert body["user"]["username"] == "guest" and body["user"]["role"] == "admin"
    assert body["user"]["display_name"] == "Guest (no sign-in)"
    # the session works for everything after that, including admin actions
    r = open_site.post("/api/v1/gateways", json={"gateway_id": "FF-GW09", "name": "Demo gateway"})
    assert r.status_code == 201, r.text

    open_site.cookies.clear()  # a second visitor gets the same account, not a second one
    assert open_site.get("/api/v1/auth/me").json()["user"]["id"] == body["user"]["id"]


def test_sign_in_and_accounts_are_switched_off(open_site):
    r = open_site.post("/api/v1/auth/login", json={"username": "guest", "password": "anything at all 123"})
    assert r.status_code == 404 and r.json()["error"] == "sign_in_off"
    open_site.get("/api/v1/auth/me")
    r = open_site.get("/api/v1/users")
    assert r.status_code == 404 and r.json()["error"] == "accounts_off"
    assert open_site.post("/api/v1/users", json={"username": "x", "display_name": "X", "role": "admin",
                                                 "password": "long enough password 1"}).status_code == 404


def test_the_shared_account_is_in_the_audit_log(open_site):
    open_site.get("/api/v1/auth/me")
    actions = [e["action"] for e in open_site.get("/api/v1/audit").json()["events"]]
    assert "created_for_open_access" in actions and "opened_without_sign_in" in actions


def test_switching_open_access_off_ends_guest_sessions(open_site, db_schema):
    from app.config import Settings
    from app.main import create_app

    assert open_site.get("/api/v1/auth/me").status_code == 200
    cookies = dict(open_site.cookies)
    closed = Settings(database_url=TEST_DATABASE_URL, db_schema=db_schema, run_scheduler=False,
                      open_access_user=None, dev_auto_login=None)
    with TestClient(create_app(closed), base_url="https://floodfront.example") as c:
        c.cookies.update(cookies)
        assert c.get("/api/v1/auth/me").status_code == 401
        assert c.get("/api/v1/nodes").status_code == 401
    # back on: the same account is reopened for new visitors
    open_site.cookies.clear()
    assert open_site.get("/api/v1/auth/me").json()["user"]["username"] == "guest"

