"""Login, sessions, CSRF, logout, expiry and throttling, through the real API.

The app connects as ``core_app`` to the dedicated test database. Direct SQL
here also runs as ``core_app`` (``app_db``). Only ``auth_event`` checks read
with the migrator role, because the application role may not read that table.
"""

from __future__ import annotations

import asyncio
import hashlib
import uuid
from typing import Any

import asyncpg
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.core.config import Settings
from app.core.db import Database
from app.core.security import (
    InvalidEmailError,
    PasswordHashing,
    csrf_token_for_session,
    normalize_email,
)
from app.core.tenancy import global_session
from app.main import create_app
from app.modules.identity.service import (
    ClientInfo,
    IdentityService,
    InvalidCredentials,
    TooManyAttempts,
)
from tests.integration.authkit import (
    PASSWORD,
    add_member,
    comparable,
    create_org,
    create_user,
    csrf,
    login,
    problem,
    set_cookie,
    unique_email,
)
from tests.integration.conftest import MemoryEmailSender, auth_test_settings
from tests.testdb import TestDatabase

pytestmark = pytest.mark.integration


async def _auth_events(test_db: TestDatabase, user_id: uuid.UUID) -> list[str]:
    """Read-only check with the migrator: core_app has INSERT only on auth_event."""
    url = test_db.migrator_url
    conn = await asyncpg.connect(
        host=url.host,
        port=url.port,
        user=url.username,
        password=url.password,
        database=url.database,
    )
    try:
        rows = await conn.fetch(
            "SELECT event FROM core.auth_event WHERE user_id = $1 ORDER BY occurred_at, id",
            user_id,
        )
        return [r["event"] for r in rows]
    finally:
        await conn.close()


async def _session_rows(db: Database, user_id: uuid.UUID) -> list[Any]:
    async with global_session(db) as s:
        return list(
            (
                await s.execute(
                    text("SELECT token_hash FROM core.session WHERE user_id = :u"), {"u": user_id}
                )
            ).all()
        )


# ------------------------------------------------------------------ login


async def test_login_success_sets_safe_cookies_and_stores_only_a_hash(
    api: TestClient, app_db: Database, auth_settings: Settings, test_database: TestDatabase
) -> None:
    org = await create_org(app_db)
    member = await add_member(app_db, auth_settings, org, "operator")

    r = login(api, member.email)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["user"] == {
        "id": str(member.user_id),
        "email": member.email,
        "display_name": "operator",
    }
    assert [m["organization_id"] for m in body["memberships"]] == [str(org.id)]
    assert body["memberships"][0]["role"] == "operator"
    for secret_field in ("password_hash", "token_hash", "session_id", "is_platform_admin"):
        assert secret_field not in r.text
    assert r.headers["cache-control"] == "no-store"

    cookies = r.headers.get_list("set-cookie")
    session_cookie = next(c for c in cookies if c.startswith("core_session="))
    csrf_cookie = next(c for c in cookies if c.startswith("core_csrf="))
    for flag in ("HttpOnly", "Path=/", "SameSite=lax"):
        assert flag.lower() in session_cookie.lower(), session_cookie
    assert "httponly" not in csrf_cookie.lower()  # readable by the SPA
    assert "secure" not in session_cookie.lower()  # plain-http test settings

    token = api.cookies["core_session"]
    assert body["csrf_token"] == csrf_token_for_session(token)
    rows = await _session_rows(app_db, member.user_id)
    assert [bytes(r.token_hash) for r in rows] == [hashlib.sha256(token.encode()).digest()]
    assert await _auth_events(test_database, member.user_id) == ["login_succeeded"]


def test_secure_cookies_when_enabled(test_database: TestDatabase, clean_env: Any) -> None:
    settings = auth_test_settings(test_database, session_cookie_secure=True)
    with TestClient(create_app(settings), base_url="https://testserver") as client:
        r = client.get("/api/v1/auth/csrf")
    cookie = r.headers["set-cookie"]
    assert cookie.startswith("__Host-core_csrf=")
    assert "secure" in cookie.lower()


async def test_failures_are_indistinguishable(
    api: TestClient, app_db: Database, auth_settings: Settings, test_database: TestDatabase
) -> None:
    org = await create_org(app_db)
    member = await add_member(app_db, auth_settings, org, "viewer")
    no_password = await create_user(app_db, auth_settings, label="nopw", password=None)
    disabled = await create_user(app_db, auth_settings, label="disabled", disabled=True)

    attempts = {
        "wrong password": (member.email, "wrong password entirely"),
        "unknown email": (unique_email("nobody"), PASSWORD),
        "no password yet": (no_password[1], PASSWORD),
        "disabled, correct password": (disabled[1], PASSWORD),
    }
    bodies = {}
    for label, (email, password) in attempts.items():
        r = login(api, email, password)
        assert r.status_code == 401, label
        assert "core_session" not in r.headers.get("set-cookie", "")
        bodies[label] = comparable(problem(r))
    assert len({str(b) for b in bodies.values()}) == 1, bodies
    assert bodies["unknown email"]["code"] == "invalid_credentials"
    assert await _auth_events(test_database, member.user_id) == ["login_failed"]
    assert await _auth_events(test_database, disabled[0]) == ["login_failed"]


async def test_email_is_normalised_like_the_database(
    api: TestClient, app_db: Database, auth_settings: Settings
) -> None:
    org = await create_org(app_db)
    member = await add_member(app_db, auth_settings, org, "viewer")
    assert login(api, f"  {member.email.upper()}  ").status_code == 200


# ------------------------------------------------------------------- CSRF


async def test_login_requires_double_submit_csrf(
    api: TestClient, app_db: Database, auth_settings: Settings
) -> None:
    member = await add_member(app_db, auth_settings, await create_org(app_db), "viewer")
    body = {"email": member.email, "password": PASSWORD}
    r = api.post("/api/v1/auth/login", json=body)
    assert r.status_code == 403
    assert problem(r)["code"] == "csrf_failed"
    csrf(api)
    r = api.post("/api/v1/auth/login", json=body, headers={"X-CSRF-Token": "x" * 43})
    assert problem(r)["code"] == "csrf_failed"


async def test_authenticated_requests_need_the_session_bound_token(
    api: TestClient, app_db: Database, auth_settings: Settings
) -> None:
    org = await create_org(app_db)
    admin = await add_member(app_db, auth_settings, org, "org_admin")
    assert login(api, admin.email).status_code == 200
    # A planted cookie + matching header passes double-submit but not the session binding.
    planted = "p" * 43
    set_cookie(api, "core_csrf", planted)
    r = api.post(
        f"/api/v1/orgs/{org.id}/invitations",
        json={"email": unique_email("x"), "role": "viewer"},
        headers={"X-CSRF-Token": planted},
    )
    assert r.status_code == 403
    assert problem(r)["code"] == "csrf_failed"


# --------------------------------------------------------------- sessions


async def test_csrf_endpoint_keeps_a_signed_in_client_working(
    api: TestClient, app_db: Database, auth_settings: Settings
) -> None:
    """Even if the CSRF cookie is lost, /auth/csrf restores the session-bound token."""
    _, email = await create_user(app_db, auth_settings)
    assert login(api, email).status_code == 200
    bound = api.headers["X-CSRF-Token"]
    api.cookies.delete("core_csrf")
    assert csrf(api) == bound
    assert api.post("/api/v1/auth/logout").status_code == 204


async def test_me_requires_a_session(api: TestClient) -> None:
    r = api.get("/api/v1/auth/me")
    assert r.status_code == 401
    assert problem(r)["code"] == "not_authenticated"
    set_cookie(api, "core_session", "A" * 43)
    assert api.get("/api/v1/auth/me").status_code == 401


async def test_session_answers_200_signed_in_or_not(
    api: TestClient, app_db: Database, auth_settings: Settings
) -> None:
    """D-055: the first page load of a signed-out visitor makes no failed request."""
    r = api.get("/api/v1/auth/session")
    assert r.status_code == 200
    assert r.json() is None
    assert r.headers["cache-control"] == "no-store"
    set_cookie(api, "core_session", "A" * 43)  # unknown or expired: still null, still 200
    assert api.get("/api/v1/auth/session").json() is None
    member = await add_member(app_db, auth_settings, await create_org(app_db), "viewer")
    assert login(api, member.email).status_code == 200
    me = api.get("/api/v1/auth/session").json()
    assert me == api.get("/api/v1/auth/me").json()
    assert me["user"]["email"] == member.email


async def test_login_rotates_the_session(
    api: TestClient, app_db: Database, auth_settings: Settings
) -> None:
    member = await add_member(app_db, auth_settings, await create_org(app_db), "viewer")
    # Session fixation: a cookie chosen before login is never adopted.
    set_cookie(api, "core_session", "F" * 43)
    assert login(api, member.email).status_code == 200
    first = api.cookies["core_session"]
    assert first != "F" * 43
    assert login(api, member.email).status_code == 200
    second = api.cookies["core_session"]
    assert second != first
    rows = await _session_rows(app_db, member.user_id)
    assert len(rows) == 1  # the first session was deleted, not kept alongside
    set_cookie(api, "core_session", first)
    assert api.get("/api/v1/auth/me").status_code == 401


async def test_logout_revokes_the_session(
    api: TestClient, app_db: Database, auth_settings: Settings, test_database: TestDatabase
) -> None:
    member = await add_member(app_db, auth_settings, await create_org(app_db), "viewer")
    assert login(api, member.email).status_code == 200
    token = api.cookies["core_session"]
    r = api.post("/api/v1/auth/logout")
    assert r.status_code == 204
    assert any("core_session=" in c and "Max-Age=0" in c for c in r.headers.get_list("set-cookie"))
    assert await _session_rows(app_db, member.user_id) == []
    set_cookie(api, "core_session", token)  # a copied cookie is now worthless
    assert api.get("/api/v1/auth/me").status_code == 401
    assert await _auth_events(test_database, member.user_id) == ["login_succeeded", "logout"]


async def test_logout_requires_csrf(
    api: TestClient, app_db: Database, auth_settings: Settings
) -> None:
    member = await add_member(app_db, auth_settings, await create_org(app_db), "viewer")
    assert login(api, member.email).status_code == 200
    r = api.post("/api/v1/auth/logout", headers={"X-CSRF-Token": ""})
    assert r.status_code == 403
    assert api.get("/api/v1/auth/me").status_code == 200  # still signed in


@pytest.mark.parametrize(
    "expire_sql",
    [
        "UPDATE core.session SET last_seen_at = now() - interval '13 hours' WHERE user_id = :u",
        "UPDATE core.session SET created_at = now() - interval '8 days', "
        "expires_at = now() - interval '1 second' WHERE user_id = :u",
    ],
    ids=["idle", "absolute"],
)
async def test_expired_sessions_are_rejected_and_deleted(
    api: TestClient, app_db: Database, auth_settings: Settings, expire_sql: str
) -> None:
    member = await add_member(app_db, auth_settings, await create_org(app_db), "viewer")
    assert login(api, member.email).status_code == 200
    async with global_session(app_db) as s:
        await s.execute(text(expire_sql), {"u": member.user_id})
    assert api.get("/api/v1/auth/me").status_code == 401
    assert await _session_rows(app_db, member.user_id) == []


async def test_disabling_a_user_ends_their_sessions(
    api: TestClient, app_db: Database, auth_settings: Settings
) -> None:
    member = await add_member(app_db, auth_settings, await create_org(app_db), "viewer")
    assert login(api, member.email).status_code == 200
    async with global_session(app_db) as s:
        await s.execute(
            text('UPDATE core."user" SET disabled_at = now() WHERE id = :u'), {"u": member.user_id}
        )
    assert api.get("/api/v1/auth/me").status_code == 401


async def test_me_lists_only_active_memberships(
    api: TestClient, app_db: Database, auth_settings: Settings
) -> None:
    active_org, invited_org, revoked_org = [await create_org(app_db) for _ in range(3)]
    user = await create_user(app_db, auth_settings, label="multi")
    await add_member(app_db, auth_settings, active_org, "reviewer", user=user)
    await add_member(app_db, auth_settings, invited_org, "viewer", user=user, status="invited")
    await add_member(app_db, auth_settings, revoked_org, "viewer", user=user, status="revoked")
    assert login(api, user[1]).status_code == 200
    me = api.get("/api/v1/auth/me").json()
    assert [(m["organization_id"], m["role"]) for m in me["memberships"]] == [
        (str(active_org.id), "reviewer")
    ]


# -------------------------------------------------------------- throttling


async def test_account_lockout_applies_even_to_the_right_password(
    api: TestClient, app_db: Database, auth_settings: Settings, test_database: TestDatabase
) -> None:
    member = await add_member(app_db, auth_settings, await create_org(app_db), "viewer")
    for _ in range(3):  # login_max_attempts_per_account = 3 in tests
        assert login(api, member.email, "wrong password entirely").status_code == 401
    r = login(api, member.email)
    assert r.status_code == 429
    assert problem(r)["code"] == "too_many_attempts"
    assert int(r.headers["retry-after"]) > 0


async def test_unknown_accounts_are_throttled_the_same_way(api: TestClient) -> None:
    email = unique_email("ghost")
    codes = [login(api, email, "whatever-password").status_code for _ in range(4)]
    assert codes == [401, 401, 401, 429]


async def test_success_resets_the_account_counter(
    api: TestClient, app_db: Database, auth_settings: Settings
) -> None:
    member = await add_member(app_db, auth_settings, await create_org(app_db), "viewer")
    for _ in range(2):
        login(api, member.email, "wrong password entirely")
    assert login(api, member.email).status_code == 200
    for _ in range(2):
        assert login(api, member.email, "wrong password entirely").status_code == 401
    assert login(api, member.email).status_code == 200


async def test_per_ip_limit(app_db: Database, test_database: TestDatabase, clean_env: Any) -> None:
    settings = auth_test_settings(
        test_database, login_max_attempts_per_account=100, login_max_attempts_per_ip=3
    )
    service = IdentityService(
        app_db, settings, PasswordHashing.from_settings(settings), MemoryEmailSender()
    )
    client = ClientInfo(
        ip=f"203.0.113.{uuid.uuid4().int % 250 + 1}", user_agent=None, request_id=None
    )
    # Spread over different accounts from one address.
    for _ in range(3):
        with pytest.raises(InvalidCredentials):
            await service.login(unique_email("spray"), "pw-123456789", client, None)
    with pytest.raises(TooManyAttempts):
        await service.login(unique_email("spray"), "pw-123456789", client, None)


async def test_throttle_counts_survive_concurrent_attempts(
    identity: IdentityService, app_db: Database, auth_settings: Settings
) -> None:
    email = unique_email("burst")
    client = ClientInfo(ip=None, user_agent=None, request_id=None)

    async def attempt() -> str:
        try:
            await identity.login(email, "wrong-password-1", client, None)
        except TooManyAttempts:
            return "429"
        except InvalidCredentials:
            return "401"
        return "200"

    results = await asyncio.gather(*(attempt() for _ in range(6)))
    assert sorted(results) == ["401", "401", "401", "429", "429", "429"]


# ------------------------------------------------------- append-only, email


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE core.auth_event SET event = 'logout'",
        "DELETE FROM core.auth_event",
        "TRUNCATE core.auth_event",
        "SELECT count(*) FROM core.auth_event",
    ],
)
async def test_auth_events_are_write_only_for_core_app(app_db: Database, sql: str) -> None:
    async def run() -> None:
        async with global_session(app_db) as s:
            await s.execute(text(sql))

    with pytest.raises(DBAPIError) as info:
        await run()
    assert getattr(info.value.orig, "sqlstate", None) == "42501"


@pytest.mark.parametrize(
    "raw",
    [
        "  Mixed.Case@Example.TEST ",
        "a@b.co",
        "first.last+tag@sub.example.test",
        "x" * 60 + "@e.test",
    ],
)
async def test_normalised_emails_satisfy_the_database_check(app_db: Database, raw: str) -> None:
    email = normalize_email(raw)
    async with global_session(app_db) as s:
        await s.execute(
            text("INSERT INTO core.\"user\" (id, email, display_name) VALUES (:id, :e, 'n')"),
            {"id": uuid.uuid7(), "e": f"{uuid.uuid4().hex[:8]}.{email}"},
        )


@pytest.mark.parametrize("raw", ["", "no-at-sign", "a@b", "ünïcode@example.test", "a b@c.de"])
def test_unsupported_emails_are_rejected(raw: str) -> None:
    with pytest.raises(InvalidEmailError):
        normalize_email(raw)
