"""Shared fixtures for the core_app database tests: two tenants with one row
in every tenant table, created through ``core_app`` in their own context."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import Database
from app.core.tenancy import TenantContext, tenant_session
from tests.integration.authkit import CREATED_ORGS

DOMAIN_TABLES = [
    "site",
    "project",
    "building",
    "pre_demolition_survey",
    "incoming_load",
    "weighbridge_record",
    "inspection",
    "media_asset",
]
TENANT_TABLES = [
    "organization",
    "membership",
    "invitation",
    "audit_event",
    "idempotency_key",
    *DOMAIN_TABLES,
]
GLOBAL_TABLES = ["user", "session", "auth_event", "auth_throttle"]
# Task 06: tenant tables that also carry core_job_claimer policies (test_jobs_db.py).
JOB_TABLES = ["job", "job_execution"]
# Task 08: tenant tables whose isolation is tested in test_inference_db.py.
INFERENCE_TABLES = ["model_run", "model_run_chunk", "model_run_input", "prediction", "human_review"]
# Task 09: tenant tables whose isolation is tested in test_inventory_db.py.
INVENTORY_TABLES = ["component_inventory_item", "component_evidence"]
INSUFFICIENT_PRIVILEGE = "42501"
FOREIGN_KEY_VIOLATION = "23503"
CHECK_VIOLATION = "23514"
INVALID_TEXT = "22P02"


def sqlstate(exc: DBAPIError) -> str | None:
    orig = exc.orig
    return getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)


@asynccontextmanager
async def plain_session(db: Database) -> AsyncIterator[AsyncSession]:
    """A transaction with **no** tenant context."""
    async with db.sessionmaker() as session, session.begin():
        yield session


@asynccontextmanager
async def user_only_session(db: Database, user_id: uuid.UUID) -> AsyncIterator[AsyncSession]:
    """Only ``app.user_id`` set (the ``/me`` case); no organisation."""
    async with db.sessionmaker() as session, session.begin():
        await session.execute(
            text("SELECT set_config('app.user_id', :u, true)"), {"u": str(user_id)}
        )
        yield session


async def expect_error(
    db: Database,
    sql: str,
    params: dict[str, Any] | None = None,
    *,
    code: str,
    ctx: TenantContext | None = None,
    setup: tuple[str, ...] = (),
) -> None:
    """Run ``setup`` then ``sql`` in one transaction; require PostgreSQL error ``code``."""

    async def run() -> None:
        session_cm = plain_session(db) if ctx is None else tenant_session(db, ctx)
        async with session_cm as s:
            for statement in setup:
                await s.execute(text(statement))
            await s.execute(text(sql), params or {})

    with pytest.raises(DBAPIError) as info:
        await run()
    assert sqlstate(info.value) == code, f"{sql!r}: expected {code}, got {sqlstate(info.value)}"


# --------------------------------------------------------------------------- data


@dataclass(frozen=True)
class Tenant:
    org: uuid.UUID
    membership: uuid.UUID  # of `member`
    member: uuid.UUID
    invitation: uuid.UUID
    audit_event: uuid.UUID
    idempotency_key: uuid.UUID
    domain: dict[str, uuid.UUID]  # table -> one row of that table


@dataclass(frozen=True)
class World:
    a: Tenant
    b: Tenant
    shared_user: uuid.UUID  # active member of both A and B
    shared_in_a: uuid.UUID  # shared_user's membership in A
    shared_in_b: uuid.UUID
    invited_user: uuid.UUID  # invited (not active) to A
    invited_in_a: uuid.UUID


def _tail(u: uuid.UUID) -> str:
    return u.hex[-12:]


async def create_user(db: Database, label: str) -> uuid.UUID:
    user_id = uuid.uuid7()
    async with plain_session(db) as s:
        await s.execute(
            text('INSERT INTO core."user" (id, email, display_name) VALUES (:id, :email, :name)'),
            {"id": user_id, "email": f"{label}-{_tail(user_id)}@example.test", "name": label},
        )
    return user_id


async def create_membership(
    s: AsyncSession, org: uuid.UUID, user: uuid.UUID, status: str = "active"
) -> uuid.UUID:
    membership_id = uuid.uuid7()
    await s.execute(
        text(
            "INSERT INTO core.membership (id, organization_id, user_id, role, status) "
            "VALUES (:id, :org, :user, 'operator', :status)"
        ),
        {"id": membership_id, "org": org, "user": user, "status": status},
    )
    return membership_id


async def create_tenant(db: Database, label: str, extra_members: list[uuid.UUID]) -> Tenant:
    org = uuid.uuid7()
    CREATED_ORGS.add(org)
    member = await create_user(db, f"{label}-member")
    async with tenant_session(db, TenantContext(org, member)) as s:
        await s.execute(
            text(
                "INSERT INTO core.organization (id, name, slug, kind) "
                "VALUES (:id, :name, :slug, 'recovery_facility')"
            ),
            {"id": org, "name": f"Test org {label}", "slug": f"test-{label}-{_tail(org)}"},
        )
        membership = await create_membership(s, org, member)
        for user in extra_members:
            await create_membership(s, org, user)
        invitation = uuid.uuid7()
        await s.execute(
            text(
                "INSERT INTO core.invitation (id, organization_id, membership_id, email, "
                "token_hash, invited_by, expires_at) VALUES (:id, :org, :m, :email, :tok, "
                ":by, now() + interval '7 days')"
            ),
            {
                "id": invitation,
                "org": org,
                "m": membership,
                "email": f"invitee-{_tail(invitation)}@example.test",
                "tok": uuid.uuid4().bytes * 2,
                "by": member,
            },
        )
        audit = uuid.uuid7()
        await s.execute(
            text(
                "INSERT INTO core.audit_event (id, organization_id, actor_user_id, action, "
                "entity_type, entity_id) VALUES (:id, :org, :actor, 'membership.created', "
                "'membership', :m)"
            ),
            {"id": audit, "org": org, "actor": member, "m": membership},
        )
        idem = uuid.uuid7()
        await s.execute(
            text(
                "INSERT INTO core.idempotency_key (id, organization_id, user_id, key, "
                "request_hash) VALUES (:id, :org, :user, :key, :hash)"
            ),
            {
                "id": idem,
                "org": org,
                "user": member,
                "key": f"k-{_tail(idem)}",
                "hash": uuid.uuid4().bytes * 2,
            },
        )
        domain = await seed_domain(s, org, member)
    return Tenant(org, membership, member, invitation, audit, idem, domain)


async def seed_domain(s: AsyncSession, org: uuid.UUID, user: uuid.UUID) -> dict[str, uuid.UUID]:
    """One row in each Task 05 table, linked through composite keys."""
    ids = {t: uuid.uuid7() for t in DOMAIN_TABLES}
    statements = [
        "INSERT INTO core.site (id, organization_id, name, kind, created_by) "
        "VALUES (:site, :org, 'Yard', 'recovery_facility', :user)",
        "INSERT INTO core.project (id, organization_id, site_id, name) "
        "VALUES (:project, :org, :site, 'Tower')",
        "INSERT INTO core.building (id, organization_id, project_id, name) "
        "VALUES (:building, :org, :project, 'Block A')",
        "INSERT INTO core.pre_demolition_survey (id, organization_id, building_id) "
        "VALUES (:pre_demolition_survey, :org, :building)",
        "INSERT INTO core.incoming_load (id, organization_id, site_id, reference) "
        "VALUES (:incoming_load, :org, :site, 'T-' || :tail)",
        "INSERT INTO core.weighbridge_record (id, organization_id, incoming_load_id, net_kg, "
        "entered_unit, measured_at) VALUES (:weighbridge_record, :org, :incoming_load, 1000, "
        "'kg', now())",
        "INSERT INTO core.inspection (id, organization_id, context, incoming_load_id) "
        "VALUES (:inspection, :org, 'incoming_load', :incoming_load)",
        "INSERT INTO core.media_asset (id, organization_id, inspection_id, kind, storage_key, "
        "content_type, byte_size, upload_expires_at) VALUES (:media_asset, :org, :inspection, "
        "'image', :key, 'image/jpeg', 10, now() + interval '1 day')",
    ]
    params: dict[str, Any] = {
        **{k: str(v) for k, v in ids.items()},
        "org": str(org),
        "user": user,
        "tail": _tail(ids["incoming_load"]),
        "key": f"orgs/{org}/media/{ids['media_asset']}/original.jpg",
    }
    for sql in statements:
        await s.execute(text(sql), params)
    return ids


@pytest.fixture
async def world(app_db: Database) -> World:
    shared = await create_user(app_db, "shared")
    a = await create_tenant(app_db, "a", [shared])
    b = await create_tenant(app_db, "b", [shared])
    invited = await create_user(app_db, "invited")
    async with tenant_session(app_db, TenantContext(a.org)) as s:
        invited_in_a = await create_membership(s, a.org, invited, status="invited")
    async with tenant_session(app_db, TenantContext(a.org)) as s:
        shared_in_a = (
            await s.execute(
                text("SELECT id FROM core.membership WHERE organization_id = :o AND user_id = :u"),
                {"o": a.org, "u": shared},
            )
        ).scalar_one()
    async with tenant_session(app_db, TenantContext(b.org)) as s:
        shared_in_b = (
            await s.execute(
                text("SELECT id FROM core.membership WHERE organization_id = :o AND user_id = :u"),
                {"o": b.org, "u": shared},
            )
        ).scalar_one()
    return World(a, b, shared, shared_in_a, shared_in_b, invited, invited_in_a)
