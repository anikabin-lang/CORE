"""Liveness and readiness.

``/healthz`` says only that the process is serving requests; it touches nothing
else. ``/readyz`` checks the one dependency the backend uses today, PostgreSQL,
and reports ``503`` when it is not configured or not reachable. Object storage
is not checked because the backend does not use it yet.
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
        await asyncio.wait_for(db.ping(), timeout=timeout)
    except Exception as exc:
        log.warning("readiness.database_unavailable", error_type=type(exc).__name__)
        return problem_response(
            request,
            status=503,
            title="Service Unavailable",
            detail="The database is not reachable.",
            code="database_unavailable",
        )
    return {"status": "ready", "checks": {"database": "ok"}}
