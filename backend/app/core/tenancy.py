"""Tenant context and the tenant database session.

``tenant_session`` is the only way application code opens a transaction on
tenant data (AUTH_AND_ACCESS_CONTROL.md §5.3). Its first statement sets
``app.org_id`` and ``app.user_id`` with ``set_config(..., true)``, which makes
them transaction-local: PostgreSQL discards them at commit or rollback, so a
pooled connection never carries one tenant's context into the next transaction.
Row-level security policies (Task 03) read these settings and fail closed when
they are unset.

Two narrower sessions exist for work that has no tenant yet (Task 04):

* ``identity_session`` sets only ``app.user_id``: the user's own memberships
  and the organisations they actively belong to are visible, nothing else.
  It is used to resolve membership *before* any tenant context is set.
* ``invitation_token_session`` sets only ``app.invitation_token_hash``: the
  single invitation with that token hash is visible, nothing else. Accepting
  an invitation then calls ``set_tenant_context`` with the organisation read
  from that row (never from the request).

The transaction commits when the block exits normally and rolls back on an
exception. Do not call ``session.commit()`` inside the block: that would end
the transaction, and with it the tenant context.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import Database

_SET_TENANT_CONTEXT = text(
    "SELECT set_config('app.org_id', :org_id, true), set_config('app.user_id', :user_id, true)"
)


_SET_USER_CONTEXT = text("SELECT set_config('app.user_id', :user_id, true)")
_SET_INVITATION_CONTEXT = text("SELECT set_config('app.invitation_token_hash', :token_hash, true)")


@dataclass(frozen=True, slots=True)
class TenantContext:
    org_id: UUID
    user_id: UUID | None = None
    role: str | None = None  # the member's role, once membership is resolved


async def set_tenant_context(session: AsyncSession, ctx: TenantContext) -> None:
    """Set the transaction-local tenant settings inside an open transaction."""
    await session.execute(
        _SET_TENANT_CONTEXT,
        {
            "org_id": str(ctx.org_id),
            "user_id": str(ctx.user_id) if ctx.user_id is not None else "",
        },
    )


@asynccontextmanager
async def tenant_session(db: Database, ctx: TenantContext) -> AsyncIterator[AsyncSession]:
    """Yield a session inside one transaction scoped to ``ctx.org_id``."""
    async with db.sessionmaker() as session, session.begin():
        await set_tenant_context(session, ctx)
        yield session


@asynccontextmanager
async def identity_session(db: Database, user_id: UUID) -> AsyncIterator[AsyncSession]:
    """A transaction with only ``app.user_id`` set (no organisation)."""
    async with db.sessionmaker() as session, session.begin():
        await session.execute(_SET_USER_CONTEXT, {"user_id": str(user_id)})
        yield session


@asynccontextmanager
async def invitation_token_session(db: Database, token_hash: bytes) -> AsyncIterator[AsyncSession]:
    """A transaction in which only the invitation with ``token_hash`` is visible."""
    async with db.sessionmaker() as session, session.begin():
        await session.execute(_SET_INVITATION_CONTEXT, {"token_hash": token_hash.hex()})
        yield session


@asynccontextmanager
async def global_session(db: Database) -> AsyncIterator[AsyncSession]:
    """A transaction with no tenant context: only global tables (user, session,
    auth_event, auth_throttle) are usable; every tenant table returns no rows."""
    async with db.sessionmaker() as session, session.begin():
        yield session
