"""Helpers for the auth tests. All writes go through ``core_app``."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

import httpx2
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.config import Settings
from app.core.db import Database
from app.core.security import PasswordHashing
from app.core.tenancy import TenantContext, global_session, tenant_session

PASSWORD = "correct horse battery staple"

# Organisations created by the running test; the integration conftest cancels
# whatever jobs they leave behind (see ``_cancel_leftover_jobs``).
CREATED_ORGS: set[uuid.UUID] = set()


def unique_email(label: str) -> str:
    return f"{label}-{uuid.uuid4().hex[:12]}@example.test"


@dataclass(frozen=True)
class Member:
    user_id: uuid.UUID
    membership_id: uuid.UUID
    email: str
    role: str


@dataclass(frozen=True)
class Org:
    id: uuid.UUID
    slug: str


async def create_org(db: Database, label: str = "org") -> Org:
    org_id = uuid.uuid7()
    CREATED_ORGS.add(org_id)
    slug = f"{label}-{org_id.hex[-12:]}"
    async with tenant_session(db, TenantContext(org_id)) as s:
        await s.execute(
            text(
                "INSERT INTO core.organization (id, name, slug, kind) "
                "VALUES (:id, :name, :slug, 'recovery_facility')"
            ),
            {"id": org_id, "name": f"Org {label}", "slug": slug},
        )
    return Org(org_id, slug)


async def create_user(
    db: Database,
    settings: Settings,
    *,
    label: str = "user",
    password: str | None = PASSWORD,
    disabled: bool = False,
) -> tuple[uuid.UUID, str]:
    email = unique_email(label)
    password_hash = (
        await PasswordHashing.from_settings(settings).hash(password) if password else None
    )
    user_id = uuid.uuid7()
    async with global_session(db) as s:
        await s.execute(
            text(
                'INSERT INTO core."user" (id, email, display_name, password_hash, disabled_at) '
                "VALUES (:id, :email, :name, :hash, CASE WHEN :disabled THEN now() END)"
            ),
            {
                "id": user_id,
                "email": email,
                "name": label,
                "hash": password_hash,
                "disabled": disabled,
            },
        )
    return user_id, email


async def add_member(
    db: Database,
    settings: Settings,
    org: Org,
    role: str,
    *,
    status: str = "active",
    user: tuple[uuid.UUID, str] | None = None,
) -> Member:
    user_id, email = user or await create_user(db, settings, label=role)
    membership_id = uuid.uuid7()
    async with tenant_session(db, TenantContext(org.id)) as s:
        await s.execute(
            text(
                "INSERT INTO core.membership (id, organization_id, user_id, role, status) "
                "VALUES (:id, :org, :user, :role, :status)"
            ),
            {"id": membership_id, "org": org.id, "user": user_id, "role": role, "status": status},
        )
    return Member(user_id, membership_id, email, role)


def csrf(client: httpx2.Client) -> str:
    """Fetch an anonymous CSRF token (sets the cookie) and send it by default."""
    token: str = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    client.headers["X-CSRF-Token"] = token
    return token


def login(client: httpx2.Client, email: str, password: str = PASSWORD) -> httpx2.Response:
    """Sign in; on success the client sends the session-bound CSRF token from then on."""
    csrf(client)
    response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    if response.status_code == 200:
        client.headers["X-CSRF-Token"] = response.json()["csrf_token"]
    return response


def problem(response: httpx2.Response) -> dict[str, Any]:
    assert response.headers["content-type"] == "application/problem+json", response.text
    body: dict[str, Any] = response.json()
    return body


def comparable(body: dict[str, Any]) -> dict[str, Any]:
    """A problem body without per-request fields."""
    return {k: v for k, v in body.items() if k not in ("request_id", "instance")}


def set_cookie(client: TestClient, name: str, value: str) -> None:
    """Replace a cookie the way the server would have set it (TestClient's jar
    stores server cookies under ``testserver.local``)."""
    if name in {c.name for c in client.cookies.jar}:
        client.cookies.delete(name)
    client.cookies.set(name, value, domain="testserver.local", path="/")
