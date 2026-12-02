"""Domain errors and RFC 9457 Problem Details responses.

Every error response is ``application/problem+json`` with ``type``, ``title``,
``status``, optional ``detail``, ``instance`` (the request path) and the
``request_id`` extension. Validation errors add ``errors: [{field, message}]``
(API_CONTRACTS.md §1). Unexpected exceptions return a generic 500 and are
logged server-side; their messages and stack traces never reach the client.
"""

from __future__ import annotations

from http import HTTPStatus
from typing import Any, ClassVar

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.logging import get_logger
from app.core.request_context import REQUEST_ID_HEADER, request_id_from_scope

PROBLEM_JSON = "application/problem+json"
_LOCATIONS = frozenset({"body", "query", "path", "header", "cookie"})

log = get_logger("app.errors")


class AppError(Exception):
    """Base class for errors that map to a specific Problem Details response."""

    status: ClassVar[int] = 500
    code: ClassVar[str] = "internal_error"
    title: ClassVar[str] = "Internal Server Error"

    def __init__(
        self,
        detail: str | None = None,
        *,
        errors: list[dict[str, str]] | None = None,
        headers: dict[str, str] | None = None,
    ):
        super().__init__(detail or self.title)
        self.detail = detail
        self.errors = errors
        self.headers = headers


class NotAuthenticated(AppError):
    status = 401
    code = "not_authenticated"
    title = "Unauthorized"


class NotFound(AppError):
    status = 404
    code = "not_found"
    title = "Not Found"


class PermissionDenied(AppError):
    status = 403
    code = "permission_denied"
    title = "Forbidden"


class Conflict(AppError):
    status = 409
    code = "conflict"
    title = "Conflict"


class ValidationFailed(AppError):
    status = 422
    code = "validation_failed"
    title = "Unprocessable Content"


def problem_response(
    request: Request,
    *,
    status: int,
    title: str | None = None,
    detail: str | None = None,
    code: str | None = None,
    errors: list[dict[str, str]] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    body: dict[str, Any] = {
        "type": f"urn:core:problem:{code}" if code else "about:blank",
        "title": title or HTTPStatus(status).phrase,
        "status": status,
    }
    if detail:
        body["detail"] = detail
    body["instance"] = request.url.path
    request_id = request_id_from_scope(request.scope)
    if request_id:
        body["request_id"] = request_id
    if code:
        body["code"] = code
    if errors:
        body["errors"] = errors

    response_headers = dict(headers or {})
    if request_id:
        response_headers[REQUEST_ID_HEADER] = request_id
    return JSONResponse(body, status_code=status, media_type=PROBLEM_JSON, headers=response_headers)


def _field_name(loc: tuple[int | str, ...]) -> str:
    parts = list(loc)
    if parts and parts[0] in _LOCATIONS and len(parts) > 1:
        parts = parts[1:]
    return ".".join(str(p) for p in parts)


async def _app_error_handler(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, AppError)
    return problem_response(
        request,
        status=exc.status,
        title=exc.title,
        detail=exc.detail,
        code=exc.code,
        errors=exc.errors,
        headers=exc.headers,
    )


async def _validation_error_handler(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    # Report field and message only; never echo submitted values back.
    errors = [
        {"field": _field_name(tuple(err.get("loc", ()))), "message": str(err.get("msg", ""))}
        for err in exc.errors()
    ]
    return problem_response(
        request,
        status=422,
        title="Unprocessable Content",
        detail="The request is not valid.",
        code="validation_failed",
        errors=errors,
    )


async def _http_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)
    phrase = HTTPStatus(exc.status_code).phrase
    detail = exc.detail if isinstance(exc.detail, str) and exc.detail != phrase else None
    return problem_response(
        request,
        status=exc.status_code,
        title=phrase,
        detail=detail,
        headers=dict(exc.headers) if exc.headers else None,
    )


async def _unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    log.error(
        "request.unhandled_exception",
        request_id=request_id_from_scope(request.scope),
        method=request.method,
        path=request.url.path,
        exc_info=exc,
    )
    return problem_response(
        request,
        status=500,
        title="Internal Server Error",
        detail="An unexpected error occurred. Quote the request_id when reporting it.",
        code="internal_error",
    )


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, _app_error_handler)
    app.add_exception_handler(RequestValidationError, _validation_error_handler)
    app.add_exception_handler(StarletteHTTPException, _http_exception_handler)
    app.add_exception_handler(Exception, _unhandled_exception_handler)
