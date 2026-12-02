"""Tenant context and the tenant database session.

``tenant_session`` is the only way application code opens a transaction on
tenant data (AUTH_AND_ACCESS_CONTROL.md §5.3). Its first statement sets
``app.org_id`` and ``app.user_id`` with ``set_config(..., true)``, which makes
them transaction-local: PostgreSQL discards them at commit or rollback, so a
pooled connection never carries one tenant's context into the next transaction.
Row-level security policies (Task 03) read these settings and fail closed when
they are unset.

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


@dataclass(frozen=True, slots=True)
class TenantContext:
    org_id: UUID
    user_id: UUID | None = None


@asynccontextmanager
async def tenant_session(db: Database, ctx: TenantContext) -> AsyncIterator[AsyncSession]:
    """Yield a session inside one transaction scoped to ``ctx.org_id``."""
    async with db.sessionmaker() as session, session.begin():
        await session.execute(
            _SET_TENANT_CONTEXT,
            {
                "org_id": str(ctx.org_id),
                "user_id": str(ctx.user_id) if ctx.user_id is not None else "",
            },
        )
        yield session
