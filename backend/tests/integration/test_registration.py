"""Public self-registration and automatic organisation onboarding tests (D-047)."""

from __future__ import annotations

import hashlib
import uuid
from typing import Any

import asyncpg
import httpx2
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.db import Database
from app.core.security import PasswordHashing, csrf_token_for_session
from app.core.tenancy import TenantContext, global_session, tenant_session
from app.main import create_app
from app.modules.identity import repository as repo
from app.modules.identity.service import REGISTRATION_CONFLICT_DETAIL, IdentityService
from tests.integration.authkit import PASSWORD, comparable, csrf, login, problem, unique_email
from tests.integration.conftest import MemoryEmailSender, auth_test_settings
from tests.testdb import TestDatabase

pytestmark = pytest.mark.integration


def _register_client(
    test_db: TestDatabase, *, public_registration_enabled: bool = True, **overrides: Any
) -> TestClient:
    values: dict[str, Any] = {
        "public_registration_enabled": public_registration_enabled,
        "register_max_attempts_per_email": 5,
        "register_max_attempts_per_ip": 100,
    } | overrides
    settings = auth_test_settings(test_db, **values)
    return TestClient(
        create_app(settings, email=MemoryEmailSender()), raise_server_exceptions=False
    )


def _register(
    client: httpx2.Client,
    *,
    full_name: str = "Asha Operator",
    email: str | None = None,
    password: str = PASSWORD,
    organization_name: str = "Delhi Recovery Yard",
    organization_kind: str | None = "recovery_facility",
    include_csrf: bool = True,
) -> httpx2.Response:
    if include_csrf:
        csrf(client)
    payload: dict[str, Any] = {
        "full_name": full_name,
        "email": email if email is not None else unique_email("reg"),
        "password": password,
        "organization_name": organization_name,
    }
    if organization_kind is not None:
        payload["organization_kind"] = organization_kind
    response = client.post("/api/v1/auth/register", json=payload)
    if response.status_code == 201:
        client.headers["X-CSRF-Token"] = response.json()["csrf_token"]
    return response


async def _migrator_counts(test_db: TestDatabase, email: str) -> dict[str, int]:
    url = test_db.migrator_url
    conn = await asyncpg.connect(
        host=url.host,
        port=url.port,
        user=url.username,
        password=url.password,
        database=url.database,
    )
    try:
        user_count = await conn.fetchval(
            'SELECT count(*) FROM core."user" WHERE email = $1', email.strip().lower()
        )
        org_count = await conn.fetchval("SELECT count(*) FROM core.organization")
        membership_count = await conn.fetchval("SELECT count(*) FROM core.membership")
        session_count = await conn.fetchval("SELECT count(*) FROM core.session")
        return {
            "users": int(user_count),
            "orgs": int(org_count),
            "memberships": int(membership_count),
            "sessions": int(session_count),
        }
    finally:
        await conn.close()


async def _auth_events_for_user(test_db: TestDatabase, user_id: uuid.UUID) -> list[str]:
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


async def test_registration_is_disabled_by_default_fail_closed(
    test_database: TestDatabase,
) -> None:
    email = unique_email("disabled")
    with TestClient(
        create_app(auth_test_settings(test_database), email=MemoryEmailSender()),
        raise_server_exceptions=False,
    ) as client:
        assert client.get("/api/v1/auth/options").json() == {"public_registration_enabled": False}
        before = await _migrator_counts(test_database, email)
        r = _register(client, email=email)
        assert r.status_code == 404
        assert problem(r)["code"] == "not_found"
        assert await _migrator_counts(test_database, email) == before


async def test_registration_creates_user_org_admin_session_and_cookies(
    test_database: TestDatabase, app_db: Database
) -> None:
    email = unique_email("NewUser")
    raw_email = f"  {email.upper()}  "
    with _register_client(test_database) as client:
        assert client.get("/api/v1/auth/options").json() == {"public_registration_enabled": True}
        r = _register(
            client,
            full_name="  Asha Operator  ",
            email=raw_email,
            organization_name="North Yard Recovery",
            organization_kind="contractor",
        )
        assert r.status_code == 201, r.text
        assert r.headers["cache-control"] == "no-store"
        body = r.json()
        assert body["user"]["email"] == email.lower()
        assert body["user"]["display_name"] == "Asha Operator"
        assert len(body["memberships"]) == 1
        membership = body["memberships"][0]
        assert membership["organization_name"] == "North Yard Recovery"
        assert membership["role"] == "org_admin"
        for secret in ("password_hash", "token_hash", "session_id", "is_platform_admin"):
            assert secret not in r.text

        cookies = r.headers.get_list("set-cookie")
        session_cookie = next(c for c in cookies if c.startswith("core_session="))
        csrf_cookie = next(c for c in cookies if c.startswith("core_csrf="))
        assert "httponly" in session_cookie.lower()
        assert "samesite=lax" in session_cookie.lower()
        assert "httponly" not in csrf_cookie.lower()

        token = client.cookies["core_session"]
        assert body["csrf_token"] == csrf_token_for_session(token)

        # Immediately authenticated against /me and /orgs/{org_id}.
        me_resp = client.get("/api/v1/auth/me")
        assert me_resp.status_code == 200
        assert me_resp.json()["user"]["email"] == email.lower()

        org_id = membership["organization_id"]
        org_resp = client.get(f"/api/v1/orgs/{org_id}")
        assert org_resp.status_code == 200
        assert org_resp.json()["kind"] == "contractor"

        # Logout and sign back in with the registered credentials.
        assert client.post("/api/v1/auth/logout").status_code == 204
        assert client.get("/api/v1/auth/me").status_code == 401
        relogin = login(client, email.lower(), PASSWORD)
        assert relogin.status_code == 200

    user_id = uuid.UUID(body["user"]["id"])
    assert await _auth_events_for_user(test_database, user_id) == [
        "register_succeeded",
        "logout",
        "login_succeeded",
    ]
    async with global_session(app_db) as s:
        stored_hashes = list(
            (
                await s.execute(
                    text("SELECT token_hash FROM core.session WHERE user_id = :u"), {"u": user_id}
                )
            ).scalars()
        )
    assert len(stored_hashes) == 1
    assert (
        bytes(stored_hashes[0]) == hashlib.sha256(client.cookies["core_session"].encode()).digest()
    )
    assert bytes(stored_hashes[0]) != hashlib.sha256(token.encode()).digest()


def test_registration_secure_cookies_when_enabled(test_database: TestDatabase) -> None:
    settings = auth_test_settings(
        test_database, public_registration_enabled=True, session_cookie_secure=True
    )
    with TestClient(
        create_app(settings, email=MemoryEmailSender()),
        base_url="https://testserver",
        raise_server_exceptions=False,
    ) as client:
        r = _register(client)
    assert r.status_code == 201
    cookies = r.headers.get_list("set-cookie")
    assert any(c.startswith("__Host-core_session=") and "secure" in c.lower() for c in cookies)
    assert any(c.startswith("__Host-core_csrf=") and "secure" in c.lower() for c in cookies)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("password", "short"),
        ("password", "            "),  # 12 spaces (whitespace-only)
        ("email", "not-an-email"),
        ("full_name", "   "),
        ("organization_name", "   "),
        ("organization_kind", "invalid_kind"),
    ],
)
def test_registration_rejects_invalid_inputs(
    test_database: TestDatabase, field: str, value: str
) -> None:
    payload: dict[str, Any] = {
        "full_name": "Asha Operator",
        "email": unique_email("invalid"),
        "password": PASSWORD,
        "organization_name": "Delhi Recovery Yard",
        "organization_kind": "recovery_facility",
    }
    payload[field] = value
    with _register_client(test_database) as client:
        csrf(client)
        r = client.post("/api/v1/auth/register", json=payload)
        assert r.status_code == 422


def test_registration_rejects_untrusted_extra_fields(test_database: TestDatabase) -> None:
    with _register_client(test_database) as client:
        csrf(client)
        r = client.post(
            "/api/v1/auth/register",
            json={
                "full_name": "Evil User",
                "email": unique_email("extra"),
                "password": PASSWORD,
                "organization_name": "Evil Org",
                "role": "org_admin",
                "organization_id": str(uuid.uuid4()),
            },
        )
        assert r.status_code == 422


async def test_duplicate_email_returns_neutral_409_and_rolls_back(
    test_database: TestDatabase,
) -> None:
    email = unique_email("dup")
    with _register_client(test_database) as client:
        first = _register(client, email=email, organization_name="First Org")
        assert first.status_code == 201
        snapshot_before = await _migrator_counts(test_database, email)

        # Fresh anonymous client tries to register with the same email (different case).
        with _register_client(test_database) as second_client:
            second = _register(
                second_client,
                email=email.upper(),
                password="another very long password",
                organization_name="Second Org",
            )
            assert second.status_code == 409
            body = problem(second)
            assert body["code"] == "conflict"
            assert body["detail"] == REGISTRATION_CONFLICT_DETAIL
            assert "core_session" not in second_client.cookies

        assert await _migrator_counts(test_database, email) == snapshot_before


async def test_pending_invitation_cannot_be_claimed_via_registration(
    test_database: TestDatabase, app_db: Database
) -> None:
    settings = auth_test_settings(test_database, public_registration_enabled=True)
    outbox = MemoryEmailSender()
    service = IdentityService(app_db, settings, PasswordHashing.from_settings(settings), outbox)

    invitee_email = unique_email("invited")
    org_id, _, raw_token = await service.create_organization(
        name="Invited Only Org",
        slug=f"inv-org-{uuid.uuid4().hex[:8]}",
        kind="recovery_facility",
        admin_email=invitee_email,
        admin_display_name="Invited Admin",
    )
    before = await _migrator_counts(test_database, invitee_email)

    with TestClient(create_app(settings, email=outbox), raise_server_exceptions=False) as client:
        hijack = _register(
            client,
            email=invitee_email,
            password="attacker chosen password",
            organization_name="Attacker Org",
        )
        assert hijack.status_code == 409
        assert problem(hijack)["detail"] == REGISTRATION_CONFLICT_DETAIL
        assert "core_session" not in client.cookies
        assert await _migrator_counts(test_database, invitee_email) == before

        # Original invitation token still works as designed.
        csrf(client)
        accept = client.post(
            "/api/v1/auth/invitations/accept",
            json={"token": raw_token, "password": "real invitee password"},
        )
        assert accept.status_code == 200
        assert accept.json()["memberships"][0]["organization_id"] == str(org_id)


async def test_registration_rolls_back_atomically_on_mid_tx_error(
    test_database: TestDatabase, app_db: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    email = unique_email("rollback")
    before = await _migrator_counts(test_database, email)

    async def boom(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("simulated mid-transaction failure")

    monkeypatch.setattr(repo, "insert_membership", boom)
    with _register_client(test_database) as client:
        r = _register(client, email=email, organization_name="Rollback Yard")
        assert r.status_code == 500
    assert await _migrator_counts(test_database, email) == before


def test_registration_csrf_and_throttling(test_database: TestDatabase) -> None:
    email = unique_email("throttle")
    with _register_client(
        test_database,
        register_max_attempts_per_email=2,
        register_max_attempts_per_ip=2,
    ) as client:
        no_csrf = _register(client, email=email, include_csrf=False)
        assert no_csrf.status_code == 403
        assert problem(no_csrf)["code"] == "csrf_failed"

        # Two attempts for the same email (1st creates, 2nd conflicts), 3rd triggers 429.
        assert _register(client, email=email).status_code == 201
        assert _register(client, email=email).status_code == 409
        throttled = _register(client, email=email)
        assert throttled.status_code == 429
        assert int(throttled.headers["retry-after"]) >= 1
        assert comparable(problem(throttled))["code"] == "too_many_attempts"


async def test_registration_ip_throttling(test_database: TestDatabase, app_db: Database) -> None:
    from app.modules.identity.service import ClientInfo, TooManyAttempts

    settings = auth_test_settings(
        test_database,
        public_registration_enabled=True,
        register_max_attempts_per_ip=2,
        register_max_attempts_per_email=10,
    )
    service = IdentityService(
        app_db, settings, PasswordHashing.from_settings(settings), MemoryEmailSender()
    )
    client = ClientInfo(
        ip=f"203.0.113.{uuid.uuid4().int % 250 + 1}", user_agent=None, request_id=None
    )
    for _ in range(2):
        await service.register(
            full_name="Asha",
            email=unique_email("spray"),
            password=PASSWORD,
            organization_name="Yard",
            organization_kind="recovery_facility",
            client=client,
            presented_token=None,
        )
    with pytest.raises(TooManyAttempts):
        await service.register(
            full_name="Asha",
            email=unique_email("spray"),
            password=PASSWORD,
            organization_name="Yard",
            organization_kind="recovery_facility",
            client=client,
            presented_token=None,
        )


async def test_duplicate_org_names_and_cross_org_isolation(
    test_database: TestDatabase, app_db: Database
) -> None:
    with (
        _register_client(test_database) as client_a,
        _register_client(test_database) as client_b,
    ):
        reg_a = _register(client_a, organization_name="Same Yard Name")
        reg_b = _register(client_b, organization_name="Same Yard Name")
        assert reg_a.status_code == 201
        assert reg_b.status_code == 201

        org_a = reg_a.json()["memberships"][0]
        org_b = reg_b.json()["memberships"][0]
        assert org_a["organization_id"] != org_b["organization_id"]
        assert org_a["organization_slug"] != org_b["organization_slug"]

        # API isolation: A cannot read or invite into B (gets 404).
        assert client_a.get(f"/api/v1/orgs/{org_b['organization_id']}").status_code == 404
        assert client_a.get(f"/api/v1/orgs/{org_b['organization_id']}/members").status_code == 404
        invite_b = client_a.post(
            f"/api/v1/orgs/{org_b['organization_id']}/invitations",
            json={"email": unique_email("intruder"), "role": "viewer"},
        )
        assert invite_b.status_code == 404

    # Database RLS isolation under core_app.
    org_a_id = uuid.UUID(org_a["organization_id"])
    org_b_id = uuid.UUID(org_b["organization_id"])
    async with tenant_session(app_db, TenantContext(org_a_id)) as s:
        row_b = await repo.get_organization(s, org_b_id)
        assert row_b is None
        members_b = await repo.list_members(s, org_b_id)
        assert members_b == []
