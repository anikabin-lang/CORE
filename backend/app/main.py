"""FastAPI application factory.

Run with ``uv run python -m app`` (see ``app/__main__.py``) or
``uv run uvicorn --factory app.main:create_app``.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.gzip import GZipMiddleware

from app.api import health
from app.api.deps import csrf_protect
from app.api.v1 import (
    auth,
    dashboard,
    guided,
    inspections,
    inventory,
    loads,
    media,
    model_runs,
    organizations,
    places,
    reviews,
)
from app.core.config import Settings, load_settings
from app.core.db import Database
from app.core.email import EmailSender, email_sender_from_settings
from app.core.errors import register_error_handlers
from app.core.logging import configure_logging, get_logger
from app.core.request_context import RequestContextMiddleware
from app.core.security import PasswordHashing
from app.core.security_headers import SecurityHeadersMiddleware
from app.core.storage import ObjectStorage
from app.modules.identity.service import IdentityService

API_PREFIX = "/api/v1"
GZIP_MIN_BYTES = 1024
log = get_logger("app.main")


def create_app(settings: Settings | None = None, *, email: EmailSender | None = None) -> FastAPI:
    """Build the application. Settings are validated here, so bad config fails at startup."""
    settings = settings or load_settings()
    configure_logging(settings.log_level, settings.log_format)
    passwords = PasswordHashing.from_settings(settings)
    email_sender = email or email_sender_from_settings(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        db = Database.from_settings(settings) if settings.database is not None else None
        app.state.db = db
        # S3 clients sign locally and connect lazily: creating them needs no network.
        app.state.storage = ObjectStorage.from_settings(settings)
        app.state.identity = (
            IdentityService(db, settings, passwords, email_sender) if db is not None else None
        )
        log.info(
            "app.started",
            app_env=settings.app_env,
            database=settings.database_display,
            storage="configured" if app.state.storage is not None else "not configured",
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
        # CSRF for every unsafe method, on every route (see app.api.deps).
        dependencies=[Depends(csrf_protect)],
    )
    app.state.settings = settings
    app.state.db = None
    app.state.identity = None
    app.state.storage = None

    # Innermost, so the headers below are added to the final (possibly compressed) response.
    # Small bodies (tokens, health checks) stay uncompressed.
    app.add_middleware(GZipMiddleware, minimum_size=GZIP_MIN_BYTES)
    app.add_middleware(
        SecurityHeadersMiddleware, hsts=settings.app_env in ("staging", "production")
    )
    app.add_middleware(RequestContextMiddleware)
    register_error_handlers(app)
    app.include_router(health.router)
    app.include_router(auth.router, prefix=API_PREFIX)
    app.include_router(organizations.router, prefix=API_PREFIX)
    app.include_router(places.router, prefix=API_PREFIX)
    app.include_router(loads.router, prefix=API_PREFIX)
    app.include_router(inspections.router, prefix=API_PREFIX)
    app.include_router(media.router, prefix=API_PREFIX)
    app.include_router(model_runs.router, prefix=API_PREFIX)
    app.include_router(reviews.router, prefix=API_PREFIX)
    app.include_router(inventory.router, prefix=API_PREFIX)
    app.include_router(guided.router, prefix=API_PREFIX)
    app.include_router(dashboard.router, prefix=API_PREFIX)
    return app
