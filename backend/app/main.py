"""FastAPI application factory.

Run with ``uv run python -m app`` (see ``app/__main__.py``) or
``uv run uvicorn --factory app.main:create_app``.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api import health
from app.core.config import Settings, load_settings
from app.core.db import Database
from app.core.errors import register_error_handlers
from app.core.logging import configure_logging, get_logger
from app.core.request_context import RequestContextMiddleware

API_PREFIX = "/api/v1"
log = get_logger("app.main")


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the application. Settings are validated here, so bad config fails at startup."""
    settings = settings or load_settings()
    configure_logging(settings.log_level, settings.log_format)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        db = Database.from_settings(settings) if settings.database is not None else None
        app.state.db = db
        log.info(
            "app.started",
            app_env=settings.app_env,
            database=settings.database_display,
        )
        try:
            yield
        finally:
            if db is not None:
                await db.dispose()
            log.info("app.stopped")

    app = FastAPI(
        title="CORE API",
        version="0.1.0",
        openapi_url=f"{API_PREFIX}/openapi.json",
        docs_url=f"{API_PREFIX}/docs",
        redoc_url=None,
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.db = None

    app.add_middleware(RequestContextMiddleware)
    register_error_handlers(app)
    app.include_router(health.router)
    return app
