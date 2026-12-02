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

    async def dispose(self) -> None:
        await self.engine.dispose()
