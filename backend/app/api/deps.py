"""Request dependencies: cookies, CSRF, the current user and tenant authorisation.

Cookies (AUTH_AND_ACCESS_CONTROL.md §4):

* session: ``HttpOnly; SameSite=Lax; Path=/``; ``Secure`` (and the ``__Host-``
  name prefix) whenever ``Settings.cookies_secure``, i.e. everywhere except
  plain-http local development and tests.
* CSRF: same attributes but readable by the page (not HttpOnly), so the SPA
  can copy it into the ``X-CSRF-Token`` header.

CSRF is enforced for every POST/PUT/PATCH/DELETE by an app-wide dependency:

1. **Double submit**: the header must equal the CSRF cookie. This covers
   requests without a session (login, invitation acceptance).
2. **Session binding**: when a request is authenticated, the header must also
   equal the token derived from that session (``csrf_token_for_session``).
   A cookie planted by a sibling site therefore cannot pass for a session.

Failures are RFC 9457 responses (403 ``csrf_failed``).
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Coroutine
from typing import Annotated, Any

from fastapi import Depends, Path, Request, Response

from app.core.config import Settings
from app.core.db import Database
from app.core.errors import AppError, NotAuthenticated
from app.core.request_context import request_id_from_scope
from app.core.security import (
    client_ip,
    clip_user_agent,
    constant_time_equals,
    csrf_token_for_session,
    is_csrf_shaped,
    new_token,
)
from app.core.tenancy import TenantContext
from app.modules.identity.permissions import Permission
from app.modules.identity.service import AuthenticatedUser, ClientInfo, IdentityService

CSRF_HEADER = "X-CSRF-Token"
UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


class CsrfFailed(AppError):
    status = 403
    code = "csrf_failed"
    title = "Forbidden"


def session_cookie_name(settings: Settings) -> str:
    return "__Host-core_session" if settings.cookies_secure else "core_session"


def csrf_cookie_name(settings: Settings) -> str:
    return "__Host-core_csrf" if settings.cookies_secure else "core_csrf"


def get_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def get_identity(request: Request) -> IdentityService:
    service: IdentityService | None = getattr(request.app.state, "identity", None)
    if service is None:
        raise ServiceUnavailable("The database is not configured.")
    return service


class ServiceUnavailable(AppError):
    status = 503
    code = "database_not_configured"
    title = "Service Unavailable"


def get_db(request: Request) -> Database:
    db: Database | None = getattr(request.app.state, "db", None)
    if db is None:
        raise ServiceUnavailable("The database is not configured.")
    return db


Db = Annotated[Database, Depends(get_db)]


def request_id(request: Request) -> str | None:
    return request_id_from_scope(request.scope)


RequestId = Annotated[str | None, Depends(request_id)]


def client_info(request: Request) -> ClientInfo:
    settings = get_settings(request)
    return ClientInfo(
        ip=client_ip(
            request.client.host if request.client else None,
            forwarded_for=request.headers.get("x-forwarded-for"),
            trusted_proxy_cidrs=settings.trusted_proxy_networks,
        ),
        user_agent=clip_user_agent(request.headers.get("user-agent")),
        request_id=request_id_from_scope(request.scope),
    )


def presented_session_token(request: Request) -> str | None:
    return request.cookies.get(session_cookie_name(get_settings(request)))


# ------------------------------------------------------------------ cookies


def set_session_cookies(response: Response, settings: Settings, session_token: str) -> str:
    csrf = csrf_token_for_session(session_token)
    response.set_cookie(
        session_cookie_name(settings),
        session_token,
        max_age=settings.session_absolute_timeout_s,
        path="/",
        secure=settings.cookies_secure,
        httponly=True,
        samesite="lax",
    )
    set_csrf_cookie(response, settings, csrf)
    return csrf


def set_csrf_cookie(response: Response, settings: Settings, value: str) -> None:
    response.set_cookie(
        csrf_cookie_name(settings),
        value,
        path="/",
        secure=settings.cookies_secure,
        httponly=False,
        samesite="lax",
    )


def clear_session_cookies(response: Response, settings: Settings) -> None:
    for name, httponly in (
        (session_cookie_name(settings), True),
        (csrf_cookie_name(settings), False),
    ):
        response.delete_cookie(
            name, path="/", secure=settings.cookies_secure, httponly=httponly, samesite="lax"
        )


def new_anonymous_csrf() -> str:
    return new_token()


# --------------------------------------------------------------------- CSRF


async def csrf_protect(request: Request) -> None:
    """App-wide: unsafe methods need ``X-CSRF-Token`` equal to the CSRF cookie."""
    if request.method not in UNSAFE_METHODS:
        return
    settings = get_settings(request)
    header = request.headers.get(CSRF_HEADER, "")
    cookie = request.cookies.get(csrf_cookie_name(settings), "")
    if not (is_csrf_shaped(header) and cookie and constant_time_equals(header, cookie)):
        raise CsrfFailed("Missing or invalid CSRF token.")


def _check_session_bound_csrf(request: Request, user: AuthenticatedUser) -> None:
    if request.method in UNSAFE_METHODS:
        header = request.headers.get(CSRF_HEADER, "")
        if not constant_time_equals(header, csrf_token_for_session(user.session_token)):
            raise CsrfFailed("Missing or invalid CSRF token.")


# ------------------------------------------------------------ authentication


async def optional_user(
    request: Request, identity: Annotated[IdentityService, Depends(get_identity)]
) -> AuthenticatedUser | None:
    user = await identity.authenticate(presented_session_token(request))
    if user is not None:
        _check_session_bound_csrf(request, user)
    return user


async def current_user(
    user: Annotated[AuthenticatedUser | None, Depends(optional_user)],
) -> AuthenticatedUser:
    if user is None:
        raise NotAuthenticated("Sign in to continue.")
    return user


CurrentUser = Annotated[AuthenticatedUser, Depends(current_user)]
OptionalUser = Annotated[AuthenticatedUser | None, Depends(optional_user)]
Identity = Annotated[IdentityService, Depends(get_identity)]


# ------------------------------------------------------------- authorisation


def require(
    permission: Permission,
) -> Callable[..., Coroutine[Any, Any, TenantContext]]:
    """Dependency: an active membership in ``{org_id}`` granting ``permission``."""

    async def dependency(
        org_id: Annotated[uuid.UUID, Path()],
        user: CurrentUser,
        identity: Identity,
    ) -> TenantContext:
        return await identity.resolve_membership(user.user_id, org_id, permission)

    return dependency
