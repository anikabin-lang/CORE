"""Database engine and session factory (SQLAlchemy 2.x, asyncpg).

The engine is created in the application lifespan and disposed on shutdown,
never at import time. Tenant work must go through ``app.core.tenancy.tenant_session``.
"""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import Settings

# Problems that make a connection unfit for the API or worker: they would
# bypass row-level security (AUTH_AND_ACCESS_CONTROL.md §5.2).
_ROLE_SAFETY = text(
    """
    SELECT r.rolsuper,
           r.rolbypassrls,
           EXISTS (
             SELECT 1 FROM pg_catalog.pg_class c
             WHERE c.relowner = r.oid
               AND c.relnamespace = pg_catalog.to_regnamespace('core')
             UNION ALL
             SELECT 1 FROM pg_catalog.pg_proc p
             WHERE p.proowner = r.oid
               AND p.pronamespace = pg_catalog.to_regnamespace('core')
           ) AS owns_core_objects,
           -- e.g. core_job_claimer, whose policies see every organisation's jobs
           EXISTS (
             SELECT 1 FROM pg_catalog.pg_auth_members m WHERE m.member = r.oid
           ) AS has_role_memberships
    FROM pg_catalog.pg_roles r
    WHERE r.rolname = current_user
    """
)


class Database:
    """Owns one async engine (connection pool) and its session factory."""

    def __init__(
        self,
        url: URL,
        *,
        pool_size: int = 5,
        max_overflow: int = 5,
        pool_timeout_s: float = 10.0,
        connect_timeout_s: float = 5.0,
        application_name: str = "core-api",
    ) -> None:
        self.engine: AsyncEngine = create_async_engine(
            url,
            pool_size=pool_size,
            max_overflow=max_overflow,
            pool_timeout=pool_timeout_s,
            pool_pre_ping=True,
            connect_args={
                "timeout": connect_timeout_s,
                "server_settings": {"application_name": application_name},
            },
        )
        self.sessionmaker: async_sessionmaker[AsyncSession] = async_sessionmaker(
            self.engine, expire_on_commit=False, autoflush=False
        )

    @classmethod
    def from_settings(cls, settings: Settings, *, application_name: str = "core-api") -> Database:
        url = settings.database
        if url is None:
            raise ValueError("database is not configured")
        return cls(
            url,
            pool_size=settings.db_pool_size,
            max_overflow=settings.db_max_overflow,
            pool_timeout_s=settings.db_pool_timeout_s,
            connect_timeout_s=settings.db_connect_timeout_s,
            application_name=application_name,
        )

    async def ping(self) -> None:
        """Run ``SELECT 1``. Raises if the database cannot be reached."""
        async with self.engine.connect() as conn:
            await conn.execute(text("SELECT 1"))

    async def role_problems(self) -> list[str]:
        """Return why the connected role must not serve requests (empty when safe).

        The API and worker must connect as a role that is not a superuser, has
        no BYPASSRLS, owns nothing in schema ``core`` and is a member of no
        other role (i.e. ``core_app``).
        """
        async with self.engine.connect() as conn:
            row = (await conn.execute(_ROLE_SAFETY)).one()
        problems = []
        if row.rolsuper:
            problems.append("superuser")
        if row.rolbypassrls:
            problems.append("bypassrls")
        if row.owns_core_objects:
            problems.append("owns_core_objects")
        if row.has_role_memberships:
            problems.append("has_role_memberships")
        return problems

    async def dispose(self) -> None:
        await self.engine.dispose()
