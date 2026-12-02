"""Membership checks and the permission matrix on every implemented tenant endpoint.

Through the real API as ``core_app``. Each role signs in and calls each
endpoint; a non-member, an invited member, a revoked member and a
non-existent organisation must all get the same 404.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.config import Settings
from app.core.db import Database
from app.core.tenancy import TenantContext, tenant_session
from app.modules.identity.permissions import Role
from app.modules.identity.service import IdentityService
from tests.integration.authkit import (
    Org,
    add_member,
    comparable,
    create_org,
    csrf,
    login,
    problem,
    unique_email,
)

pytestmark = pytest.mark.integration

ROLES = ["org_admin", "project_manager", "reviewer", "operator", "viewer"]

# Implemented endpoints and the roles AUTH §3 allows for each:
#   reading the organisation and its members: "View everything in the org" (all roles);
#   members and invitations: "Manage members and org settings" (org_admin only).
Call = Callable[[TestClient, Org, "Targets"], httpx2.Response]


@dataclass(frozen=True)
class Targets:
    membership_id: uuid.UUID
    invitation_id: uuid.UUID


ENDPOINTS: dict[str, tuple[Call, set[str], int]] = {
    "GET org": (lambda c, o, m: c.get(f"/api/v1/orgs/{o.id}"), set(ROLES), 200),
    "GET members": (lambda c, o, m: c.get(f"/api/v1/orgs/{o.id}/members"), set(ROLES), 200),
    "PATCH member": (
        lambda c, o, m: c.patch(
            f"/api/v1/orgs/{o.id}/members/{m.membership_id}", json={"role": "operator"}
        ),
        {"org_admin"},
        204,
    ),
    "DELETE member": (
        lambda c, o, m: c.delete(f"/api/v1/orgs/{o.id}/members/{m.membership_id}"),
        {"org_admin"},
        204,
    ),
    "GET invitations": (
        lambda c, o, m: c.get(f"/api/v1/orgs/{o.id}/invitations"),
        {"org_admin"},
        200,
    ),
    "POST invitation": (
        lambda c, o, m: c.post(
            f"/api/v1/orgs/{o.id}/invitations",
            json={"email": unique_email("invitee"), "role": "viewer"},
        ),
        {"org_admin"},
        201,
    ),
    "POST invitation revoke": (
        lambda c, o, m: c.post(f"/api/v1/orgs/{o.id}/invitations/{m.invitation_id}/revoke"),
        {"org_admin"},
        204,
    ),
}
CASES = [(role, name) for role in ROLES for name in ENDPOINTS]


@pytest.mark.parametrize(("role", "endpoint"), CASES)
async def test_role_endpoint_matrix(
    api: TestClient,
    app_db: Database,
    auth_settings: Settings,
    identity: IdentityService,
    role: str,
    endpoint: str,
) -> None:
    org = await create_org(app_db)
    caller = await add_member(app_db, auth_settings, org, role)
    await add_member(app_db, auth_settings, org, "org_admin")  # never leave org without an admin
    target = await _targets(identity, app_db, auth_settings, org)
    assert login(api, caller.email).status_code == 200

    call, allowed_roles, success = ENDPOINTS[endpoint]
    r = call(api, org, target)
    if role in allowed_roles:
        assert r.status_code == success, r.text
    else:
        assert r.status_code == 403, r.text
        assert problem(r)["code"] == "permission_denied"


@pytest.mark.parametrize("endpoint", list(ENDPOINTS))
async def test_requires_authentication(
    api: TestClient,
    app_db: Database,
    auth_settings: Settings,
    identity: IdentityService,
    endpoint: str,
) -> None:
    org = await create_org(app_db)
    target = await _targets(identity, app_db, auth_settings, org)

    csrf(api)  # so unsafe methods reach authentication rather than failing CSRF
    r = ENDPOINTS[endpoint][0](api, org, target)
    assert r.status_code == 401
    assert problem(r)["code"] == "not_authenticated"


async def test_organisation_cannot_be_selected_without_active_membership(
    api: TestClient, app_db: Database, auth_settings: Settings
) -> None:
    home = await create_org(app_db, "home")
    me = await add_member(app_db, auth_settings, home, "org_admin")
    user = (me.user_id, me.email)
    other = await create_org(app_db, "other")
    invited = await create_org(app_db, "invited")
    await add_member(app_db, auth_settings, invited, "org_admin", user=user, status="invited")
    revoked = await create_org(app_db, "revoked")
    await add_member(app_db, auth_settings, revoked, "org_admin", user=user, status="revoked")
    assert login(api, me.email).status_code == 200

    bodies = []
    for org_id in (other.id, invited.id, revoked.id, uuid.uuid7()):
        for path in ("", "/members", "/invitations"):
            r = api.get(f"/api/v1/orgs/{org_id}{path}")
            assert r.status_code == 404, (org_id, path)
            bodies.append(comparable(problem(r)))
    assert len({str(b) for b in bodies}) == 1  # nothing reveals which case it was
    assert api.get(f"/api/v1/orgs/{home.id}").status_code == 200


async def test_cannot_reach_another_orgs_member_through_own_org(
    api: TestClient, app_db: Database, auth_settings: Settings
) -> None:
    org_a, org_b = await create_org(app_db, "a"), await create_org(app_db, "b")
    admin_a = await add_member(app_db, auth_settings, org_a, "org_admin")
    b_member = await add_member(app_db, auth_settings, org_b, "viewer")
    await add_member(app_db, auth_settings, org_b, "org_admin")
    assert login(api, admin_a.email).status_code == 200

    # B's membership id under A's path: not found (RLS + organization_id filter).
    r = api.patch(
        f"/api/v1/orgs/{org_a.id}/members/{b_member.membership_id}", json={"role": "org_admin"}
    )
    assert r.status_code == 404
    assert (
        api.delete(f"/api/v1/orgs/{org_a.id}/members/{b_member.membership_id}").status_code == 404
    )
    # B's path directly: not a member of B.
    r = api.patch(
        f"/api/v1/orgs/{org_b.id}/members/{b_member.membership_id}", json={"role": "org_admin"}
    )
    assert r.status_code == 404
    async with tenant_session(app_db, TenantContext(org_b.id)) as s:
        role = (
            await s.execute(
                text("SELECT role FROM core.membership WHERE id = :id"),
                {"id": b_member.membership_id},
            )
        ).scalar_one()
    assert role == "viewer"


async def test_cannot_revoke_another_orgs_invitation(
    api: TestClient, app_db: Database, auth_settings: Settings, identity: IdentityService
) -> None:
    org_a, org_b = await create_org(app_db, "a"), await create_org(app_db, "b")
    admin_a = await add_member(app_db, auth_settings, org_a, "org_admin")
    b = await _targets(identity, app_db, auth_settings, org_b)
    assert login(api, admin_a.email).status_code == 200

    for org_id in (org_a.id, org_b.id):
        r = api.post(f"/api/v1/orgs/{org_id}/invitations/{b.invitation_id}/revoke")
        assert r.status_code == 404
    async with tenant_session(app_db, TenantContext(org_b.id)) as s:
        revoked_at = (
            await s.execute(
                text("SELECT revoked_at FROM core.invitation WHERE id = :id"),
                {"id": b.invitation_id},
            )
        ).scalar_one()
    assert revoked_at is None


async def test_permission_changes_apply_on_the_next_request(
    api: TestClient, app_db: Database, auth_settings: Settings
) -> None:
    """Sessions carry no privileges: a demotion or revocation is effective immediately."""
    org = await create_org(app_db)
    await add_member(app_db, auth_settings, org, "org_admin")
    member = await add_member(app_db, auth_settings, org, "org_admin")
    assert login(api, member.email).status_code == 200
    assert api.get(f"/api/v1/orgs/{org.id}/invitations").status_code == 200

    async with tenant_session(app_db, TenantContext(org.id)) as s:
        await s.execute(
            text("UPDATE core.membership SET role = 'viewer' WHERE id = :id"),
            {"id": member.membership_id},
        )
    assert api.get(f"/api/v1/orgs/{org.id}/invitations").status_code == 403
    async with tenant_session(app_db, TenantContext(org.id)) as s:
        await s.execute(
            text("UPDATE core.membership SET status = 'revoked' WHERE id = :id"),
            {"id": member.membership_id},
        )
    assert api.get(f"/api/v1/orgs/{org.id}").status_code == 404


async def test_last_org_admin_cannot_be_demoted_or_revoked(
    api: TestClient, app_db: Database, auth_settings: Settings
) -> None:
    org = await create_org(app_db)
    admin = await add_member(app_db, auth_settings, org, "org_admin")
    assert login(api, admin.email).status_code == 200
    path = f"/api/v1/orgs/{org.id}/members/{admin.membership_id}"
    assert problem(api.patch(path, json={"role": "viewer"}))["status"] == 409
    assert problem(api.delete(path))["status"] == 409

    await add_member(app_db, auth_settings, org, "org_admin")
    assert api.patch(path, json={"role": "viewer"}).status_code == 204


async def test_membership_changes_are_audited(
    api: TestClient, app_db: Database, auth_settings: Settings
) -> None:
    org = await create_org(app_db)
    admin = await add_member(app_db, auth_settings, org, "org_admin")
    target = await add_member(app_db, auth_settings, org, "viewer")
    assert login(api, admin.email).status_code == 200
    base = f"/api/v1/orgs/{org.id}/members/{target.membership_id}"
    assert api.patch(base, json={"role": "reviewer"}).status_code == 204
    assert api.delete(base).status_code == 204

    events = await _audit(app_db, org.id)
    assert [(e["action"], e["actor_user_id"]) for e in events] == [
        ("membership.role_changed", admin.user_id),
        ("membership.revoked", admin.user_id),
    ]
    assert events[0]["changes"] == {"role_from": "viewer", "role_to": "reviewer"}
    assert all(e["request_id"] for e in events)


async def _targets(
    identity: IdentityService, db: Database, settings: Settings, org: Org
) -> Targets:
    """A viewer membership and an open invitation to act on."""
    member = await add_member(db, settings, org, "viewer")
    inviter = await add_member(db, settings, org, "org_admin")
    invitation = await identity.create_invitation(
        TenantContext(org.id, inviter.user_id, Role.ORG_ADMIN),
        email=unique_email("open"),
        role=Role.VIEWER,
        display_name=None,
        request_id=None,
    )
    return Targets(member.membership_id, invitation.id)


async def _audit(db: Database, org_id: uuid.UUID) -> list[dict[str, Any]]:
    async with tenant_session(db, TenantContext(org_id)) as s:
        rows = (
            await s.execute(
                text(
                    "SELECT action, actor_user_id, entity_id, changes, request_id "
                    "FROM core.audit_event ORDER BY occurred_at, id"
                )
            )
        ).mappings()
        return [dict(r) for r in rows]
