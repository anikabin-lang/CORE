"""Liveness and readiness.

``/healthz`` says only that the process is serving requests; it touches nothing
else. ``/readyz`` checks the one dependency the backend uses today, PostgreSQL:
it reports ``503`` when the database is not configured, not reachable, or
reached through a role that would bypass row-level security (a superuser, a
BYPASSRLS role or the owner of the tables). Object storage is not checked
because the backend does not use it yet.
"""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app.core.db import Database
from app.core.errors import problem_response
from app.core.logging import get_logger

router = APIRouter(tags=["health"])
log = get_logger("app.health")


@router.get("/healthz", summary="Liveness")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/readyz", summary="Readiness (database)", response_model=None)
async def readyz(request: Request) -> JSONResponse | dict[str, Any]:
    db: Database | None = request.app.state.db
    if db is None:
        return problem_response(
            request,
            status=503,
            title="Service Unavailable",
            detail="The database is not configured.",
            code="database_not_configured",
        )
    timeout = request.app.state.settings.readiness_timeout_s
    try:
        problems = await asyncio.wait_for(db.role_problems(), timeout=timeout)
    except Exception as exc:
        log.warning("readiness.database_unavailable", error_type=type(exc).__name__)
        return problem_response(
            request,
            status=503,
            title="Service Unavailable",
            detail="The database is not reachable.",
            code="database_unavailable",
        )
    if problems:
        log.error("readiness.database_role_unsafe", problems=problems)
        return problem_response(
            request,
            status=503,
            title="Service Unavailable",
            detail="The database role is not restricted by row-level security.",
            code="database_role_unsafe",
        )
    return {"status": "ready", "checks": {"database": "ok"}}
