"""Invitations: creation, delivery, acceptance, reuse, expiry, races, and the
token-scoped RLS policy that lets an invitee find exactly one invitation.

Everything runs as ``core_app``.
"""

from __future__ import annotations

import asyncio
import hashlib
import uuid
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.core.config import Settings
from app.core.db import Database
from app.core.security import token_hash
from app.core.tenancy import TenantContext, global_session, invitation_token_session, tenant_session
from app.modules.identity.permissions import Role
from app.modules.identity.service import (
    AuthenticatedUser,
    ClientInfo,
    IdentityService,
    InvitationInvalid,
)
from tests.integration.authkit import (
    PASSWORD,
    Org,
    add_member,
    create_org,
    create_user,
    csrf,
    login,
    problem,
    unique_email,
)
from tests.integration.conftest import MemoryEmailSender

pytestmark = pytest.mark.integration

NEW_PASSWORD = "a brand new passphrase"


async def _invite(api: TestClient, org: Org, email: str, role: str = "reviewer") -> dict[str, Any]:
    r = api.post(f"/api/v1/orgs/{org.id}/invitations", json={"email": email, "role": role})
    assert r.status_code == 201, r.text
    body: dict[str, Any] = r.json()
    return body


async def _admin_session(api: TestClient, db: Database, settings: Settings) -> Org:
    org = await create_org(db)
    admin = await add_member(db, settings, org, "org_admin")
    assert login(api, admin.email).status_code == 200
    return org


def _accept(client: httpx2.Client, token: str, **extra: Any) -> Any:
    if "X-CSRF-Token" not in client.headers:
        csrf(client)
    return client.post("/api/v1/auth/invitations/accept", json={"token": token, **extra})


def _fresh(api: TestClient) -> httpx2.Client:
    """A second browser: its own cookie jar, but the same app, portal and event loop
    (a second TestClient would run on another loop than the database pool)."""
    return httpx2.Client(transport=api._transport, base_url=api.base_url)


async def _audit_actions(db: Database, org_id: uuid.UUID) -> list[tuple[str, Any]]:
    async with tenant_session(db, TenantContext(org_id)) as s:
        rows = await s.execute(
            text("SELECT action, changes FROM core.audit_event ORDER BY occurred_at, id")
        )
        return [(r.action, r.changes) for r in rows]


# --------------------------------------------------------------- creation


async def test_invitation_is_delivered_by_email_only(
    api: TestClient, app_db: Database, auth_settings: Settings, outbox: MemoryEmailSender
) -> None:
    org = await _admin_session(api, app_db, auth_settings)
    email = unique_email("new")
    body = await _invite(api, org, email.upper())
    assert body["email"] == email  # normalised
    assert body["role"] == "reviewer"
    assert "token" not in str(body).lower()

    message = outbox.messages[-1]
    assert message.to == email
    token = outbox.last_token()
    assert "/invitations/accept#token=" in message.body  # fragment: never sent to servers
    # Only the SHA-256 is stored.
    async with tenant_session(app_db, TenantContext(org.id)) as s:
        stored = (
            await s.execute(
                text("SELECT token_hash FROM core.invitation WHERE id = :id"), {"id": body["id"]}
            )
        ).scalar_one()
    assert bytes(stored) == hashlib.sha256(token.encode()).digest()
    # Audited without the e-mail address or token.
    actions = await _audit_actions(app_db, org.id)
    assert actions[-1][0] == "invitation.created"
    assert email not in str(actions[-1][1])
    assert token not in str(actions[-1][1])


async def test_cannot_invite_an_active_member(
    api: TestClient, app_db: Database, auth_settings: Settings
) -> None:
    org = await _admin_session(api, app_db, auth_settings)
    member = await add_member(app_db, auth_settings, org, "viewer")
    r = api.post(
        f"/api/v1/orgs/{org.id}/invitations", json={"email": member.email, "role": "viewer"}
    )
    assert problem(r)["status"] == 409


async def test_reinviting_replaces_the_open_invitation(
    api: TestClient, app_db: Database, auth_settings: Settings, outbox: MemoryEmailSender
) -> None:
    org = await _admin_session(api, app_db, auth_settings)
    email = unique_email("twice")
    await _invite(api, org, email)
    first = outbox.last_token()
    await _invite(api, org, email, role="operator")
    second = outbox.last_token()
    other = _fresh(api)
    assert problem(_accept(other, first, password=NEW_PASSWORD))["code"] == "invitation_invalid"
    r = _accept(other, second, password=NEW_PASSWORD)
    assert r.status_code == 200, r.text
    assert r.json()["memberships"][0]["role"] == "operator"


# ------------------------------------------------------------- acceptance


async def test_new_user_accepts_and_is_signed_in(
    api: TestClient, app_db: Database, auth_settings: Settings, outbox: MemoryEmailSender
) -> None:
    org = await _admin_session(api, app_db, auth_settings)
    email = unique_email("invitee")
    await _invite(api, org, email)
    token = outbox.last_token()

    invitee = _fresh(api)
    r = _accept(invitee, token)
    assert r.status_code == 422  # a password is required for a new account
    r = _accept(invitee, token, password="short")
    assert r.status_code == 422  # minimum length
    r = _accept(invitee, token, password=NEW_PASSWORD, display_name="Invited Person")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["user"]["email"] == email
    assert body["user"]["display_name"] == "Invited Person"
    assert [(m["organization_id"], m["role"]) for m in body["memberships"]] == [
        (str(org.id), "reviewer")
    ]
    assert "core_session" in invitee.cookies
    invitee.headers["X-CSRF-Token"] = body["csrf_token"]
    assert invitee.get(f"/api/v1/orgs/{org.id}").status_code == 200
    # The chosen password works for a normal login.
    assert login(_fresh(api), email, NEW_PASSWORD).status_code == 200
    actions = [a for a, _ in await _audit_actions(app_db, org.id)]
    assert actions[-2:] == ["invitation.created", "invitation.accepted"]


async def test_tokens_are_single_use(
    api: TestClient, app_db: Database, auth_settings: Settings, outbox: MemoryEmailSender
) -> None:
    org = await _admin_session(api, app_db, auth_settings)
    await _invite(api, org, unique_email("once"))
    token = outbox.last_token()
    assert _accept(_fresh(api), token, password=NEW_PASSWORD).status_code == 200
    r = _accept(_fresh(api), token, password="another passphrase here")
    assert r.status_code == 400
    assert problem(r)["code"] == "invitation_invalid"


@pytest.mark.parametrize(
    "token",
    ["", "not-a-token", "A" * 43, "A" * 200],
    ids=["empty", "malformed", "unknown", "long"],
)
async def test_invalid_tokens(api: TestClient, token: str) -> None:
    r = _accept(api, token, password=NEW_PASSWORD)
    assert r.status_code in (400, 422)
    if r.status_code == 400:
        assert problem(r)["code"] == "invitation_invalid"


async def test_expired_and_revoked_invitations_are_refused(
    api: TestClient, app_db: Database, auth_settings: Settings, outbox: MemoryEmailSender
) -> None:
    org = await _admin_session(api, app_db, auth_settings)
    expired = await _invite(api, org, unique_email("expired"))
    expired_token = outbox.last_token()
    revoked = await _invite(api, org, unique_email("revoked"))
    revoked_token = outbox.last_token()

    async with tenant_session(app_db, TenantContext(org.id)) as s:
        await s.execute(
            text(
                "UPDATE core.invitation SET created_at = now() - interval '9 days', "
                "expires_at = now() - interval '2 days' WHERE id = :id"
            ),
            {"id": expired["id"]},
        )
    r = api.post(f"/api/v1/orgs/{org.id}/invitations/{revoked['id']}/revoke")
    assert r.status_code == 204
    for token in (expired_token, revoked_token):
        r = _accept(_fresh(api), token, password=NEW_PASSWORD)
        assert problem(r)["code"] == "invitation_invalid"
    assert (await _audit_actions(app_db, org.id))[-1][0] == "invitation.revoked"
    # Revoking twice is a conflict, not a silent success.
    r = api.post(f"/api/v1/orgs/{org.id}/invitations/{revoked['id']}/revoke")
    assert r.status_code == 409


async def test_existing_account_must_sign_in_to_accept(
    api: TestClient, app_db: Database, auth_settings: Settings, outbox: MemoryEmailSender
) -> None:
    org = await _admin_session(api, app_db, auth_settings)
    _, existing_email = await create_user(app_db, auth_settings, label="existing")
    await _invite(api, org, existing_email)
    token = outbox.last_token()

    # The token alone must not grant an account that already has a password,
    # and must not let anyone overwrite that password.
    anonymous = _fresh(api)
    r = _accept(anonymous, token, password="attacker chosen pass")
    assert problem(r)["code"] == "invitation_requires_login"
    assert login(_fresh(api), existing_email, "attacker chosen pass").status_code == 401

    someone_else = await add_member(app_db, auth_settings, await create_org(app_db), "viewer")
    other_session = _fresh(api)
    assert login(other_session, someone_else.email).status_code == 200
    assert problem(_accept(other_session, token))["code"] == "invitation_requires_login"

    owner = _fresh(api)
    assert login(owner, existing_email).status_code == 200
    r = _accept(owner, token)
    assert r.status_code == 200, r.text
    assert str(org.id) in {m["organization_id"] for m in r.json()["memberships"]}
    assert login(_fresh(api), existing_email, PASSWORD).status_code == 200  # unchanged


async def test_acceptance_issues_a_fresh_session(
    api: TestClient, app_db: Database, auth_settings: Settings, outbox: MemoryEmailSender
) -> None:
    org = await _admin_session(api, app_db, auth_settings)
    _, email = await create_user(app_db, auth_settings, label="rotating")
    await _invite(api, org, email)
    token = outbox.last_token()
    owner = _fresh(api)
    assert login(owner, email).status_code == 200
    before = owner.cookies["core_session"]
    r = _accept(owner, token)
    assert r.status_code == 200
    assert owner.cookies["core_session"] != before


# ------------------------------------------------------------ concurrency


async def test_concurrent_acceptance_succeeds_exactly_once(
    identity: IdentityService, app_db: Database, auth_settings: Settings, outbox: MemoryEmailSender
) -> None:
    org = await create_org(app_db)
    admin = await add_member(app_db, auth_settings, org, "org_admin")
    ctx = TenantContext(org.id, admin.user_id, "org_admin")
    email = unique_email("race")
    await identity.create_invitation(
        ctx,
        email=email,
        role=Role.VIEWER,
        display_name=None,
        request_id=None,
    )
    token = outbox.last_token()
    client = ClientInfo(ip=None, user_agent=None, request_id=None)

    async def accept() -> str:
        try:
            await identity.accept_invitation(
                token=token,
                password=NEW_PASSWORD,
                display_name=None,
                current_user=None,
                client=client,
                presented_token=None,
            )
        except InvitationInvalid:
            return "invalid"
        return "ok"

    results = await asyncio.gather(accept(), accept(), accept())
    assert sorted(results) == ["invalid", "invalid", "ok"]
    async with tenant_session(app_db, TenantContext(org.id)) as s:
        active = (
            await s.execute(
                text(
                    'SELECT count(*) FROM core.membership m JOIN core."user" u '
                    "ON u.id = m.user_id WHERE u.email = :e AND m.status = 'active'"
                ),
                {"e": email},
            )
        ).scalar_one()
        accepted = (
            await s.execute(
                text("SELECT count(*) FROM core.audit_event WHERE action = 'invitation.accepted'")
            )
        ).scalar_one()
    assert (active, accepted) == (1, 1)


async def test_concurrent_acceptance_by_a_signed_in_account_succeeds_once(
    identity: IdentityService, app_db: Database, auth_settings: Settings, outbox: MemoryEmailSender
) -> None:
    """No password is set on this path, so only the row locks prevent a double acceptance."""
    org = await create_org(app_db)
    admin = await add_member(app_db, auth_settings, org, "org_admin")
    user_id, email = await create_user(app_db, auth_settings, label="signed-in")
    await identity.create_invitation(
        TenantContext(org.id, admin.user_id, "org_admin"),
        email=email,
        role=Role.REVIEWER,
        display_name=None,
        request_id=None,
    )
    token = outbox.last_token()
    me = AuthenticatedUser(
        user_id=user_id,
        email=email,
        display_name="signed-in",
        session_id=uuid.uuid7(),
        session_token="unused",
    )
    client = ClientInfo(ip=None, user_agent=None, request_id=None)

    async def accept() -> str:
        try:
            await identity.accept_invitation(
                token=token,
                password=None,
                display_name=None,
                current_user=me,
                client=client,
                presented_token=None,
            )
        except InvitationInvalid:
            return "invalid"
        return "ok"

    results = await asyncio.gather(accept(), accept(), accept())
    assert sorted(results) == ["invalid", "invalid", "ok"]
    actions = [a for a, _ in await _audit_actions(app_db, org.id)]
    assert actions.count("invitation.accepted") == 1


# --------------------------------------------- token-scoped visibility (RLS)


async def test_token_session_sees_exactly_one_invitation_and_nothing_else(
    api: TestClient, app_db: Database, auth_settings: Settings, outbox: MemoryEmailSender
) -> None:
    org = await _admin_session(api, app_db, auth_settings)
    await _invite(api, org, unique_email("scoped-a"))
    token = outbox.last_token()
    await _invite(api, org, unique_email("scoped-b"))  # another invitation, same org

    async def counts(hashed: bytes) -> tuple[int, int, int]:
        async with invitation_token_session(app_db, hashed) as s:
            # No WHERE clause: only RLS limits what is visible.
            return (
                (await s.execute(text("SELECT count(*) FROM core.invitation"))).scalar_one(),
                (await s.execute(text("SELECT count(*) FROM core.membership"))).scalar_one(),
                (await s.execute(text("SELECT count(*) FROM core.organization"))).scalar_one(),
            )

    assert await counts(token_hash(token)) == (1, 0, 0)
    assert await counts(hashlib.sha256(b"wrong").digest()) == (0, 0, 0)

    # The token policy is SELECT-only: it never allows changing the invitation.
    async with invitation_token_session(app_db, token_hash(token)) as s:
        result = await s.execute(text("UPDATE core.invitation SET revoked_at = now()"))
        assert result.rowcount == 0  # type: ignore[attr-defined]

    async def malformed() -> None:
        async with global_session(app_db) as s:
            await s.execute(text("SELECT set_config('app.invitation_token_hash', 'zz', true)"))
            await s.execute(text("SELECT count(*) FROM core.invitation"))

    with pytest.raises(DBAPIError):  # fails closed with an error, never matches rows
        await malformed()


# ----------------------------------------------------- organisation bootstrap


async def test_create_organization_cli(
    api: TestClient,
    test_database: Any,
    clean_env: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from app.admin import create_organization

    # Point the CLI at the *test* database as core_app (never the dev database).
    clean_env.setenv("APP_ENV", "test")
    clean_env.setenv("DATABASE_URL", test_database.app_url.render_as_string(hide_password=False))
    slug = f"cli-{uuid.uuid4().hex[:10]}"
    email = unique_email("founder")
    code = await asyncio.to_thread(
        create_organization.main,
        ["--name", "CLI Org", "--slug", slug, "--kind", "contractor", "--admin-email", email],
    )
    out = capsys.readouterr().out
    assert code == 0, out
    assert f"invited org_admin: {email}" in out
    token = out.split("#token=")[1].split()[0]
    assert len(token) == 43
    # The printed link works once and makes the person the organisation's admin.
    r = _accept(_fresh(api), token, password=NEW_PASSWORD)
    assert r.status_code == 200, r.text
    assert [m["role"] for m in r.json()["memberships"]] == ["org_admin"]

    # Same slug again: refused without a traceback.
    code = await asyncio.to_thread(
        create_organization.main,
        ["--name", "Dup", "--slug", slug, "--kind", "contractor", "--admin-email", email],
    )
    assert code == 1
